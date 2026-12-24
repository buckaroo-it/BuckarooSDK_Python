"""
cURL-based HTTP Strategy for Buckaroo SDK.

This module provides an HTTP strategy implementation using system curl command.
"""

import subprocess
import shutil
from typing import Dict, Optional, List
from .http_strategy import HttpStrategy, HttpResponse


class CurlStrategy(HttpStrategy):
    """
    HTTP strategy implementation using system curl command.

    This strategy provides HTTP functionality without external Python dependencies,
    using the curl command available on most systems.
    """

    # curl exit codes: proxy or host not resolved, connection not established,
    # TLS handshake failed, certificate rejected, refused by a SOCKS proxy.
    _CONNECT_FAILURE_EXIT_CODES = (5, 6, 7, 35, 60, 97)
    # curl exit codes: curl itself, the URL, a certificate file or the TLS
    # settings cannot be used. curl stops before it connects.
    _UNUSABLE_EXIT_CODES = (2, 3, 4, 53, 54, 58, 59, 66, 77)
    # curl exit codes with a complete answer: success, and an HTTP error status.
    _ANSWERED_EXIT_CODES = (0, 22)
    # curl exit code for --max-time reached.
    _TIMEOUT_EXIT_CODE = 28

    def __init__(self):
        super().__init__()

    def configure(self, **kwargs) -> None:
        self._apply_defaults(**kwargs)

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
        Make an HTTP request using curl command.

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
        # Build curl command
        cmd = self._build_curl_command(
            method=method,
            url=url,
            timeout=timeout or self._timeout,
            verify_ssl=verify_ssl,
        )

        # Keep credentials and payloads off the process command line.
        config_lines = []
        all_headers = {**self._default_headers, **(headers or {})}
        self.check_headers(all_headers)
        for key, value in all_headers.items():
            config_lines.append(f"header = {self._quote_config_value(f'{key}: {value}')}")
        if data and method.upper() in ["POST", "PUT", "PATCH"]:
            config_lines.append(f"data-raw = {self._quote_config_value(data)}")
        config_input = "\n".join(config_lines) + "\n"

        # Execute curl with retry logic. A request that may have reached the
        # gateway is only sent again when it is a GET: a POST creates a
        # transaction and its HMAC nonce must be unique per request.
        if self._retry_attempts <= 0:
            raise Exception("Request failed after all retry attempts")
        effective_timeout = timeout or self._timeout
        replay_safe = method.upper() == "GET"
        for attempt in range(self._retry_attempts):
            last_attempt = attempt == self._retry_attempts - 1
            try:
                result = subprocess.run(
                    cmd,
                    input=config_input,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",  # an answer can stop halfway a character
                    timeout=effective_timeout,
                    check=False,  # Don't raise on non-zero exit codes
                )
            except subprocess.TimeoutExpired:
                error = TimeoutError(f"Request timeout after {effective_timeout} seconds")
            except subprocess.SubprocessError as e:
                error = Exception(f"Curl command failed: {str(e)}")
            except Exception as e:
                error = Exception(f"Request failed: {str(e)}")
            else:
                # Output means that a server answered, for example with a
                # redirect to a host that could not be reached.
                if not result.stdout and self._is_unusable(result):
                    raise Exception(f"Request failed: {result.stderr.strip()}")
                if not result.stdout and self._is_connect_failure(result):
                    # No connection was made, so nothing was sent: safe to
                    # retry for every method.
                    if last_attempt:
                        raise Exception("Connection error - check your internet connection")
                    continue
                if result.returncode in self._ANSWERED_EXIT_CODES:
                    return self._parse_curl_output(result)
                if result.returncode == self._TIMEOUT_EXIT_CODE:
                    error = TimeoutError(f"Request timeout after {effective_timeout} seconds")
                else:
                    error = self._incomplete_answer_error(result.stderr.strip())

            if last_attempt or not replay_safe:
                raise error

    def _is_unusable(self, result: subprocess.CompletedProcess) -> bool:
        """True when curl stopped before it tried to connect."""
        # Exit code 1 is an unknown protocol in the URL, or an answer that is not HTTP.
        return result.returncode in self._UNUSABLE_EXIT_CODES or (
            result.returncode == 1 and "HTTP/0.9" not in result.stderr
        )

    def _is_connect_failure(self, result: subprocess.CompletedProcess) -> bool:
        """True when there was no connection to the gateway to send the request over."""
        # Exit code 56 is a lost connection, but also a proxy that refuses the tunnel.
        return result.returncode in self._CONNECT_FAILURE_EXIT_CODES or (
            result.returncode == 56 and "CONNECT" in result.stderr
        )

    def _build_curl_command(
        self,
        method: str,
        url: str,
        timeout: int = 30,
        verify_ssl: bool = True,
    ) -> List[str]:
        """
        Build the curl command arguments.

        Args:
            method: HTTP method
            url: Request URL
            timeout: Request timeout
            verify_ssl: Whether to verify SSL

        Returns:
            List[str]: Curl command arguments
        """
        cmd = [
            "curl",
            "--config",
            "-",
            "-X",
            method.upper(),
            "--location",  # Follow redirects
            "--silent",  # Silent mode
            "--show-error",  # Show errors
            "--fail-with-body",  # Include response body on HTTP errors
            "--max-time",
            str(timeout),
            "--include",  # Include headers in output
            "--suppress-connect-headers",  # But not those of a proxy
        ]

        # SSL verification
        if not verify_ssl:
            cmd.extend(["--insecure"])

        # Add URL last
        cmd.append(url)

        return cmd

    @staticmethod
    def _quote_config_value(value: str) -> str:
        """Quote a literal curl config value without allowing new options."""
        if "\0" in value:
            raise ValueError("curl input cannot contain NUL characters")
        for original, escaped in (
            ("\\", "\\\\"),
            ('"', '\\"'),
            ("\n", "\\n"),
            ("\r", "\\r"),
            ("\t", "\\t"),
            ("\v", "\\v"),
        ):
            value = value.replace(original, escaped)
        return f'"{value}"'

    def _parse_curl_output(self, result: subprocess.CompletedProcess) -> HttpResponse:
        """
        Parse curl output into HttpResponse object.

        Args:
            result: Completed curl process result

        Returns:
            HttpResponse: Parsed response
        """
        output = result.stdout

        if not output:
            # Handle empty response
            return HttpResponse(
                status_code=result.returncode, headers={}, text="", success=result.returncode == 0
            )

        # Split headers and body
        # curl --include puts headers before the body, separated by \r\n\r\n
        if "\r\n\r\n" in output:
            header_section, body = output.split("\r\n\r\n", 1)
        elif "\n\n" in output:
            header_section, body = output.split("\n\n", 1)
        else:
            # No clear separation, treat all as body
            header_section = ""
            body = output

        # Parse status code and headers
        status_code = 0
        headers = {}

        if header_section:
            lines = header_section.split("\n")
            # First line contains status
            status_line = lines[0].strip()
            if "HTTP/" in status_line:
                try:
                    status_code = int(status_line.split()[1])
                except (IndexError, ValueError):
                    status_code = result.returncode if result.returncode != 0 else 500

            # Parse headers
            for line in lines[1:]:
                line = line.strip()
                if ":" in line:
                    key, value = line.split(":", 1)
                    headers[key.strip()] = value.strip()
        else:
            # No headers section, use return code
            status_code = result.returncode if result.returncode != 0 else 200

        # If curl failed but we have output, it might be an error message
        if result.returncode != 0 and not body.strip():
            body = result.stderr or f"Curl failed with exit code {result.returncode}"

        return HttpResponse(
            status_code=status_code, headers=headers, text=body, success=200 <= status_code < 300
        )

    def is_available(self) -> bool:
        """
        Check if curl command is available on the system.

        Returns:
            bool: True if curl is available
        """
        return shutil.which("curl") is not None

    def get_name(self) -> str:
        """
        Get the name of this strategy.

        Returns:
            str: Strategy name
        """
        return "curl"
