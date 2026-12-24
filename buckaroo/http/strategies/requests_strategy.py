"""
Requests-based HTTP Strategy for Buckaroo SDK.

This module provides an HTTP strategy implementation using the requests library.
"""

import traceback
from typing import Dict, Optional
from .http_strategy import HttpStrategy, HttpResponse

try:
    import requests
    from requests.adapters import HTTPAdapter

    try:
        from urllib3.util.retry import Retry
    except ImportError:
        from requests.packages.urllib3.util.retry import Retry
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

    # Create dummy classes for type hints when requests is not available
    class HTTPAdapter:
        pass

    class Retry:
        pass


# A request is only sent again when the gateway can safely receive it twice.
# A POST creates a transaction (payment, refund, capture, payout) and its HMAC
# nonce must be unique per request, so a POST that reached the gateway is
# never replayed. Connection failures, where nothing was sent, are still
# retried for every method.
RETRYABLE_METHODS = ["GET"]


class _FallbackRetry(Retry):
    """Plain retry count for urllib3 versions that lack the usual settings.

    Older versions also retry a POST after an error that says nothing about what
    was sent. Here that is only done when no connection was made.
    """

    def increment(self, method=None, url=None, response=None, error=None, *args, **kwargs):
        if error is not None and (method or "").upper() not in RETRYABLE_METHODS:
            # A failure at the proxy holds the actual error as its last argument.
            cause = error.args[-1] if type(error).__name__ == "ProxyError" else error
            # Refused connections and failed host lookups derive from this class.
            if not any(c.__name__ == "ConnectTimeoutError" for c in type(cause).__mro__):
                raise error
        return super().increment(method, url, response, error, *args, **kwargs)


class RequestsStrategy(HttpStrategy):
    """
    HTTP strategy implementation using the requests library.

    This strategy provides robust HTTP functionality with retry logic,
    session management, and connection pooling. Only ``GET`` requests are
    retried after a timeout or a 429/5xx answer; see ``RETRYABLE_METHODS``.
    """

    def __init__(self):
        super().__init__()
        self.session = None
        self._retry_attempts = 3
        self._retry_delay = 1.0

    def configure(self, **kwargs) -> None:
        """
        Configure the requests session with retry logic and adapters.

        Args:
            **kwargs: Configuration parameters
                - retry_attempts: Number of retry attempts
                - retry_delay: Delay between retries
                - default_headers: Default headers to set
        """
        if not REQUESTS_AVAILABLE:
            raise ImportError(
                "The 'requests' library is required for RequestsStrategy. "
                "Please install it with: pip install requests"
            )

        self._apply_defaults(**kwargs)
        self._retry_attempts = kwargs.get("retry_attempts", 3)
        self._retry_delay = kwargs.get("retry_delay", 1.0)

        # Create session
        self.session = requests.Session()

        # Configure retry strategy if available
        try:
            retry_strategy = Retry(
                total=self._retry_attempts,
                backoff_factor=self._retry_delay,
                status_forcelist=[429, 500, 502, 503, 504],
                allowed_methods=RETRYABLE_METHODS,
                # Errors that are neither a failed connection nor a read
                # error (TLS failures) say nothing about what was sent.
                other=0,
            )

            adapter = HTTPAdapter(max_retries=retry_strategy)
            self.session.mount("http://", adapter)
            self.session.mount("https://", adapter)
        except (NameError, TypeError):
            # Fallback if Retry does not know these settings. A POST that may
            # have reached the gateway is not sent again here either.
            adapter = HTTPAdapter(max_retries=_FallbackRetry(self._retry_attempts))
            self.session.mount("http://", adapter)
            self.session.mount("https://", adapter)

        # Set default headers
        default_headers = kwargs.get("default_headers", {})
        if default_headers:
            self.session.headers.update(default_headers)

    def request(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        data: Optional[str] = None,
        timeout: Optional[int] = None,
        verify_ssl: bool = True,
    ) -> HttpResponse:
        """
        Make an HTTP request using requests library.

        Args:
            method: HTTP method (GET, POST, etc.)
            url: Request URL
            headers: Request headers
            data: Request body data
            timeout: Request timeout in seconds
            verify_ssl: Whether to verify SSL certificates

        Returns:
            HttpResponse: Response object

        Raises:
            ValueError: If a header contains a line break. Nothing is sent.
            TimeoutError: If the request was sent and no response arrived in
                time, or only a part of it. The gateway may have processed it.
            Exception: If the request fails
        """
        if not self.session:
            self.configure()

        self.check_headers({**self._default_headers, **(headers or {})})

        request_kwargs = {
            "method": method,
            "url": url,
            "headers": headers or {},
            "timeout": timeout or 30,
            "verify": verify_ssl,
        }

        if data:
            request_kwargs["data"] = data

        # Filled as soon as the headers of an answer arrive, also of a redirect.
        # From then on, a failure can no longer mean that nothing was sent.
        answers = []
        request_kwargs["hooks"] = {"response": lambda answer, **_: answers.append(answer)}

        try:
            response = self.session.request(**request_kwargs)

            # Older urllib3 versions do not raise when an answer stops early.
            missing = getattr(response.raw, "length_remaining", None)
            if isinstance(missing, int) and missing > 0:
                raise self._incomplete_answer_error()

            return HttpResponse(
                status_code=response.status_code,
                headers=dict(response.headers),
                text=response.text,
                success=200 <= response.status_code < 300,
            )

        except requests.exceptions.ConnectTimeout:
            if answers:
                raise self._incomplete_answer_error()
            # No connection was made, so nothing was sent.
            raise Exception("Connection error - check your internet connection")
        except requests.exceptions.Timeout:
            raise self._timeout_error(timeout)
        except requests.exceptions.ConnectionError as e:
            cause = self._connection_error_cause(e)
            if type(cause).__name__ == "ReadTimeoutError":
                raise self._timeout_error(timeout)
            if not answers and self._is_never_sent(cause):
                raise Exception("Connection error - check your internet connection")
            raise self._incomplete_answer_error()
        except (
            requests.exceptions.ChunkedEncodingError,
            requests.exceptions.ContentDecodingError,
        ):
            raise self._incomplete_answer_error()
        except requests.exceptions.RequestException as e:
            if answers:
                raise self._incomplete_answer_error()
            raise Exception(f"Request failed: {str(e)}")

    @staticmethod
    def _timeout_error(timeout: Optional[int]) -> TimeoutError:
        if timeout is not None:
            return TimeoutError(f"Request timeout after {timeout} seconds")
        return TimeoutError("Request timeout")

    @staticmethod
    def _connection_error_cause(error: Exception) -> Optional[Exception]:
        """The urllib3 error behind a requests ``ConnectionError``.

        When retries ran out it is the ``reason`` of a ``MaxRetryError``. A
        failure at the proxy holds the actual error in ``original_error``.
        """
        cause = error.args[0] if error.args else None
        cause = getattr(cause, "reason", None) or cause
        if type(cause).__name__ == "ProxyError":
            cause = getattr(cause, "original_error", None) or cause
        return cause

    @staticmethod
    def _is_never_sent(cause: Optional[Exception]) -> bool:
        """True only when the error proves that no request reached the gateway.

        That is when no connection was made, or when the TLS handshake or the
        tunnel through a proxy failed: urllib3 finishes both, in the functions
        named below, before it sends the request. Any other error can also
        occur after the request was sent.
        """
        # Refused connections and failed host lookups derive from this class.
        if any(c.__name__ == "ConnectTimeoutError" for c in type(cause).__mro__):
            return True
        pending, seen = [cause], set()
        while pending:
            error = pending.pop()
            if not isinstance(error, BaseException) or id(error) in seen:
                continue
            seen.add(id(error))
            for frame, _ in traceback.walk_tb(error.__traceback__):
                if frame.f_code.co_name in ("_validate_conn", "_prepare_proxy"):
                    return True
            # Not __context__: that can be an earlier request, when the caller sends
            # this one while it handles the failure of that one.
            pending += error.args
        return False

    def is_available(self) -> bool:
        """
        Check if requests library is available.

        Returns:
            bool: True if requests is available
        """
        return REQUESTS_AVAILABLE

    def get_name(self) -> str:
        """
        Get the name of this strategy.

        Returns:
            str: Strategy name
        """
        return "requests"
