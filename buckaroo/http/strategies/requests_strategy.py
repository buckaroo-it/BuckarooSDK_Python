"""
Requests-based HTTP Strategy for Buckaroo SDK.

This module provides an HTTP strategy implementation using the requests library.
"""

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
            TimeoutError: If the request was sent and no response arrived in
                time. The gateway may have processed it.
            Exception: If the request fails
        """
        if not self.session:
            self.configure()

        request_kwargs = {
            "method": method,
            "url": url,
            "headers": headers or {},
            "timeout": timeout or 30,
            "verify": verify_ssl,
        }

        if data:
            request_kwargs["data"] = data

        try:
            response = self.session.request(**request_kwargs)

            return HttpResponse(
                status_code=response.status_code,
                headers=dict(response.headers),
                text=response.text,
                success=200 <= response.status_code < 300,
            )

        except requests.exceptions.ConnectTimeout:
            # No connection was made, so nothing was sent.
            raise Exception("Connection error - check your internet connection")
        except requests.exceptions.Timeout:
            raise self._timeout_error(timeout)
        except requests.exceptions.ConnectionError as e:
            if self._is_read_timeout(e):
                raise self._timeout_error(timeout)
            raise Exception("Connection error - check your internet connection")
        except requests.exceptions.RequestException as e:
            raise Exception(f"Request failed: {str(e)}")

    @staticmethod
    def _timeout_error(timeout: Optional[int]) -> TimeoutError:
        if timeout is not None:
            return TimeoutError(f"Request timeout after {timeout} seconds")
        return TimeoutError("Request timeout")

    @staticmethod
    def _is_read_timeout(error: Exception) -> bool:
        """True when retries ran out on a response that never arrived.

        requests reports that as a ``ConnectionError`` wrapping urllib3's
        ``MaxRetryError``, whose ``reason`` is the read timeout.
        """
        wrapped = error.args[0] if error.args else None
        return type(getattr(wrapped, "reason", None)).__name__ == "ReadTimeoutError"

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
