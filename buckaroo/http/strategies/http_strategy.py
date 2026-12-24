"""
HTTP Strategy Interface for Buckaroo SDK.

This module defines the abstract base class for HTTP client strategies.
"""

import json as _json
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from dataclasses import dataclass


@dataclass
class HttpResponse:
    """
    Response object returned by HTTP strategies.

    This provides a consistent interface across different HTTP implementations.
    """

    status_code: int
    headers: Dict[str, str]
    text: str
    success: bool

    def json(self) -> Dict[str, Any]:
        """Parse response text as JSON."""
        try:
            return _json.loads(self.text) if self.text else {}
        except _json.JSONDecodeError:
            return {"raw_content": self.text}


class HttpStrategy(ABC):
    """
    Abstract base class for HTTP client strategies.

    Stores common configuration fields and provides a default :meth:`configure`
    implementation.  Subclasses that need extra setup should call
    ``super().configure(**kwargs)`` before their own logic.
    """

    def __init__(self) -> None:
        self._timeout: int = 30
        self._verify_ssl: bool = True
        self._retry_attempts: int = 3
        self._retry_delay: float = 1.0
        self._default_headers: Dict[str, str] = {}

    def _apply_defaults(self, **kwargs) -> None:
        """Apply configuration kwargs, resetting to defaults for omitted keys."""
        self._timeout = kwargs.get("timeout", 30)
        self._verify_ssl = kwargs.get("verify_ssl", True)
        self._retry_attempts = kwargs.get("retry_attempts", 3)
        self._retry_delay = kwargs.get("retry_delay", 1.0)
        self._default_headers = kwargs.get("default_headers", {})

    @staticmethod
    def check_headers(headers: Dict[str, str]) -> None:
        """Raise ``ValueError`` when a header name or value contains a line break."""
        for name, value in headers.items():
            if any(char in f"{name}{value}" for char in "\r\n"):
                raise ValueError(f"HTTP header {name!r} cannot contain a line break")

    @abstractmethod
    def configure(self, **kwargs) -> None:
        """Configure this strategy. Subclasses must implement this."""

    @abstractmethod
    def request(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        data: Optional[str] = None,
        timeout: Optional[int] = None,
        verify_ssl: bool = True,
    ) -> HttpResponse:
        """Make an HTTP request and return an :class:`HttpResponse`."""

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this strategy can be used on the current system."""

    @abstractmethod
    def get_name(self) -> str:
        """Return a short identifier for this strategy (e.g. ``'requests'``)."""

    @staticmethod
    def _incomplete_answer_error(detail: str = "") -> TimeoutError:
        """Error for a request that was sent but got no complete answer.

        A ``TimeoutError`` like any other missing answer, so that callers can
        tell it apart from a request that was never sent.
        """
        message = "No complete answer received, the request may have been processed"
        return TimeoutError(f"{message}: {detail}" if detail else message)
