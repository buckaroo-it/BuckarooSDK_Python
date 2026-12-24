"""
Logging observer for Buckaroo SDK.

This module provides comprehensive logging capabilities for HTTP requests,
responses, exceptions, and general SDK operations. It supports both file
and stdout logging with configurable log levels and formats.
"""

import logging
import json
import os
import re
import sys
import textwrap
import traceback
from typing import Optional, Dict, Any
from enum import Enum
from dataclasses import dataclass


_MASKED = "***MASKED***"

# Values that are recognised without a name in front of them.
_SENSITIVE_VALUES = (
    re.compile(r"\b[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]){11,30}\b", re.IGNORECASE),  # IBAN
    re.compile(r"(?<![\w.])\d(?:[ -]?\d){12,18}(?![\w.]\d|\w)"),  # card number
    re.compile(r"(?<=://)[^/\s@]+(?=@)"),  # user and password in a URL
    re.compile(r"\b(?:bearer|basic|hmac)\s+(?=\S*[\d=:])\S+", re.IGNORECASE),
)


class LogLevel(Enum):
    """Log levels for the observer."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LogDestination(Enum):
    """Log output destinations."""

    STDOUT = "stdout"
    FILE = "file"
    BOTH = "both"


@dataclass
class LogConfig:
    """Configuration for logging observer."""

    level: LogLevel = LogLevel.INFO
    destination: LogDestination = LogDestination.BOTH
    log_file: str = "buckaroo_sdk.log"
    max_file_size: int = 10 * 1024 * 1024  # 10MB
    backup_count: int = 5
    include_request_body: bool = True
    include_response_body: bool = True
    mask_sensitive_data: bool = True
    log_format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    date_format: str = "%Y-%m-%d %H:%M:%S"


class BuckarooLoggingObserver:
    """
    Comprehensive logging observer for Buckaroo SDK operations.

    This class provides detailed logging for HTTP requests, responses,
    exceptions, and other SDK operations with support for multiple
    output destinations and configurable formatting.
    """

    def __init__(self, config: Optional[LogConfig] = None):
        """
        Initialize the logging observer.

        Args:
            config: Optional logging configuration. Uses defaults if not provided.
        """
        self.config = config or LogConfig()
        self.logger = self._setup_logger()
        self._sensitive_fields = {
            "secret_key",
            "password",
            "token",
            "authorization",
            "cvv",
            "cvc",
            "cardnumber",
            "card_number",
            "iban",
            "account_number",
            "store_key",
            "x-buckaroo-store-key",
            "bic",
            "pan",
            "expirydate",
            "encryptedcarddata",
        }

    def _setup_logger(self) -> logging.Logger:
        """Set up the logger with configured handlers and formatters."""
        logger = logging.getLogger("buckaroo_sdk")
        logger.setLevel(getattr(logging, self.config.level.value))

        # Clear existing handlers to avoid duplicates
        logger.handlers.clear()

        formatter = logging.Formatter(fmt=self.config.log_format, datefmt=self.config.date_format)

        # Setup stdout handler
        if self.config.destination in [LogDestination.STDOUT, LogDestination.BOTH]:
            stdout_handler = logging.StreamHandler(sys.stdout)
            stdout_handler.setFormatter(formatter)
            logger.addHandler(stdout_handler)

        # Setup file handler
        if self.config.destination in [LogDestination.FILE, LogDestination.BOTH]:
            from logging.handlers import RotatingFileHandler

            file_handler = RotatingFileHandler(
                filename=self.config.log_file,
                maxBytes=self.config.max_file_size,
                backupCount=self.config.backup_count,
            )
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)

        return logger

    def _is_sensitive_parameter_pair(self, data: dict) -> bool:
        """Check if a dict is a Buckaroo Name/Value pair where Name is sensitive."""
        name_val = data.get("Name", "")
        if isinstance(name_val, str) and name_val:
            return any(s in name_val.lower() for s in self._sensitive_fields)
        return False

    def _mask_sensitive_data(self, data: Any) -> Any:
        """
        Recursively mask sensitive data in dictionaries and strings.

        Args:
            data: Data to mask (dict, list, str, or other)

        Returns:
            Data with sensitive fields masked
        """
        if not self.config.mask_sensitive_data:
            return data

        if isinstance(data, dict):
            masked = {}
            for key, value in data.items():
                key_lower = key.lower()
                if any(sensitive in key_lower for sensitive in self._sensitive_fields):
                    masked[key] = "***MASKED***"
                elif key == "Value" and self._is_sensitive_parameter_pair(data):
                    masked[key] = "***MASKED***"
                else:
                    masked[key] = self._mask_sensitive_data(value)
            return masked
        elif isinstance(data, list):
            return [self._mask_sensitive_data(item) for item in data]
        elif isinstance(data, str):
            # Basic masking for potential sensitive data in strings
            if any(sensitive in data.lower() for sensitive in self._sensitive_fields):
                return "***POTENTIALLY_SENSITIVE***"
            return data
        else:
            return data

    def _format_json(self, data: Any) -> str:
        """Format data as pretty JSON string."""
        try:
            if isinstance(data, str):
                # Try to parse if it's a JSON string
                try:
                    data = json.loads(data)
                except json.JSONDecodeError:
                    return "***BODY_OMITTED***" if self.config.mask_sensitive_data else data

            masked_data = self._mask_sensitive_data(data)
            if self.config.mask_sensitive_data:
                return json.dumps(masked_data, indent=2)
            return json.dumps(masked_data, indent=2, default=str)
        except Exception:
            return "***BODY_OMITTED***" if self.config.mask_sensitive_data else str(data)

    def log_request(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[Any] = None,
        **kwargs,
    ):
        """
        Log HTTP request details.

        Args:
            method: HTTP method (GET, POST, etc.)
            url: Request URL
            headers: Request headers
            body: Request body
            **kwargs: Additional context data
        """
        request_id = kwargs.get("request_id", self._generate_request_id())

        log_message = [f"HTTP REQUEST [{request_id}]", f"Method: {method}", f"URL: {url}"]

        if headers:
            masked_headers = self._mask_sensitive_data(headers)
            log_message.append(f"Headers: {self._format_json(masked_headers)}")

        if body and self.config.include_request_body:
            log_message.append(f"Body: {self._format_json(body)}")

        if kwargs:
            log_message.append(f"Context: {self._format_json(kwargs)}")

        self.logger.info("\n".join(log_message))

    def log_response(
        self,
        status_code: int,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[Any] = None,
        duration_ms: Optional[float] = None,
        **kwargs,
    ):
        """
        Log HTTP response details.

        Args:
            status_code: HTTP status code
            headers: Response headers
            body: Response body
            duration_ms: Request duration in milliseconds
            **kwargs: Additional context data
        """
        request_id = kwargs.get("request_id", "unknown")

        log_message = [f"HTTP RESPONSE [{request_id}]", f"Status: {status_code}"]

        if duration_ms is not None:
            log_message.append(f"Duration: {duration_ms:.2f}ms")

        if headers:
            masked_headers = self._mask_sensitive_data(headers)
            log_message.append(f"Headers: {self._format_json(masked_headers)}")

        if body and self.config.include_response_body:
            log_message.append(f"Body: {self._format_json(body)}")

        if kwargs:
            log_message.append(f"Context: {self._format_json(kwargs)}")

        # Log as info for success, warning for client errors, error for server errors
        if 200 <= status_code < 300:
            self.logger.info("\n".join(log_message))
        elif 400 <= status_code < 500:
            self.logger.warning("\n".join(log_message))
        else:
            self.logger.error("\n".join(log_message))

    def _mask_values_in_text(self, text: str) -> str:
        """Mask the sensitive values in a text and keep the rest of it readable.

        A name without a value, as in "parameter 'iban' is missing", is not sensitive.
        """
        if not self.config.mask_sensitive_data:
            return text

        # "card_number" also matches "card number" and "card-number". The other words
        # are ordinary ones that contain a short name: company, Multibanco, Arabic.
        ordinary = {
            "pan": r"(?<!com)(?<!ja)(?<!ex)pan",
            "iban": r"(?<!mult)iban",
            "bic": r"(?<!ara)bic",
        }
        names = "|".join(
            ordinary.get(field) or re.sub("[_-]", r"[\\s_-]?", field)
            for field in sorted(self._sensitive_fields, key=len, reverse=True)
        )
        name = rf"(?:{names}|pin\b|pin[\s_-]?(?:code|number))[\w-]{{0,40}}[\"'\]]*"

        # {"Name": "IBAN", "Value": ...}, in any order: nothing from there on is safe.
        pair = re.search(
            rf"\bname[\"']?\s*[:=]\s*[\"']?[^\"',;]{{0,40}}(?:{names}|pin\b)", text, re.IGNORECASE
        )
        if pair:
            value = re.search(r"\bvalue[\"']?\s*[:=]", text, re.IGNORECASE)
            end = min(pair.end(), value.end()) if value else pair.end()
            text = f"{text[:end]} {_MASKED}"

        # "password=...": a value can contain any character, so mask all that follows.
        text = re.sub(
            rf"({name}(?:\s+(?:value|is|was))?\s*(?:=>|[:=]))\s*\S.*",
            rf"\1 {_MASKED}",
            text,
            count=1,
            flags=re.IGNORECASE | re.DOTALL,
        )
        # "cvc 123", "password is 'abc'"
        text = re.sub(
            rf"({name}(?:\s+(?:value|is|was))*\s+)(\"[^\"]+\"|'[^']+'|[^\s()]*\d[^\s()]*)",
            rf"\1{_MASKED}",
            text,
            flags=re.IGNORECASE,
        )
        for pattern in _SENSITIVE_VALUES:
            text = pattern.sub(_MASKED, text)
        return text

    def _exception_text(self, exception: BaseException) -> str:
        """The masked text of an exception, also when it cannot be converted to text."""
        try:
            text = str(exception)
        except Exception:
            return "<no readable text>"
        return self._mask_values_in_text(text)

    def _format_stack_trace(self, exception: BaseException, seen: Optional[set] = None) -> str:
        """Format the stack trace of an exception and of the exceptions that led to it.

        Sensitive values in the texts and source lines are masked. The file, line
        number and function of each step always stay readable.
        """
        parts = []
        seen = set() if seen is None else seen
        current: Optional[BaseException] = exception
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            steps = [
                (step.filename, step.lineno, step.name, self._mask_values_in_text(step.line or ""))
                for step in traceback.extract_tb(current.__traceback__)
            ]
            lines = [
                "Traceback (most recent call last):\n"
                + "".join(traceback.StackSummary.from_list(steps).format())
                + f"{type(current).__name__}: {self._exception_text(current)}"
            ]
            notes = getattr(current, "__notes__", None)
            if isinstance(notes, (list, tuple)):
                lines += [self._mask_values_in_text(n) for n in notes if isinstance(n, str)]
            # The exceptions of an ExceptionGroup, which Python 3.9 does not have.
            if any(c.__name__ == "BaseExceptionGroup" for c in type(current).__mro__):
                for number, grouped in enumerate(current.exceptions, 1):
                    trace = self._format_stack_trace(grouped, seen)
                    if trace:
                        lines.append(textwrap.indent(f"Exception {number}:\n{trace}", "  "))
            parts.append("\n".join(lines))
            if current.__cause__ is not None or current.__suppress_context__:
                current = current.__cause__
            else:
                current = current.__context__
        return "\n\nCaused by:\n".join(parts)

    def log_exception(
        self, exception: Exception, context: Optional[Dict[str, Any]] = None, **kwargs
    ):
        """
        Log exception details with context.

        Args:
            exception: The exception to log
            context: Additional context information
            **kwargs: Additional context data
        """
        request_id = kwargs.get("request_id", "unknown")

        log_message = [
            f"EXCEPTION [{request_id}]",
            f"Type: {type(exception).__name__}",
            f"Message: {self._exception_text(exception)}",
        ]

        if context:
            log_message.append(f"Context: {self._format_json(context)}")

        if kwargs:
            log_message.append(f"Additional Info: {self._format_json(kwargs)}")

        # Include stack trace for debug level
        if self.logger.isEnabledFor(logging.DEBUG):
            log_message.append(f"Stack Trace:\n{self._format_stack_trace(exception)}")

        self.logger.error("\n".join(log_message))

    def log_payment_operation(
        self,
        operation: str,
        payment_method: str,
        amount: Optional[float] = None,
        currency: Optional[str] = None,
        **kwargs,
    ):
        """
        Log payment-specific operations.

        Args:
            operation: Operation type (create, execute, validate, etc.)
            payment_method: Payment method (ideal, creditcard, etc.)
            amount: Payment amount
            currency: Payment currency
            **kwargs: Additional payment data
        """
        request_id = kwargs.get("request_id", self._generate_request_id())

        log_message = [
            f"PAYMENT OPERATION [{request_id}]",
            f"Operation: {operation}",
            f"Method: {payment_method}",
        ]

        if amount is not None:
            log_message.append(f"Amount: {amount}")

        if currency:
            log_message.append(f"Currency: {currency}")

        if kwargs:
            masked_kwargs = self._mask_sensitive_data(kwargs)
            log_message.append(f"Details: {self._format_json(masked_kwargs)}")

        self.logger.info("\n".join(log_message))

    def log_config_change(self, config_name: str, old_value: Any, new_value: Any, **kwargs):
        """
        Log configuration changes.

        Args:
            config_name: Name of the configuration parameter
            old_value: Previous value
            new_value: New value
            **kwargs: Additional context
        """
        log_message = [
            "CONFIG CHANGE",
            f"Parameter: {config_name}",
            f"Old Value: {self._mask_sensitive_data(old_value)}",
            f"New Value: {self._mask_sensitive_data(new_value)}",
        ]

        if kwargs:
            log_message.append(f"Context: {self._format_json(kwargs)}")

        self.logger.info("\n".join(log_message))

    def log_info(self, message: str, **kwargs):
        """Log general information message."""
        self._log_with_context("INFO", message, **kwargs)

    def log_debug(self, message: str, **kwargs):
        """Log debug message."""
        self._log_with_context("DEBUG", message, **kwargs)

    def log_warning(self, message: str, **kwargs):
        """Log warning message."""
        self._log_with_context("WARNING", message, **kwargs)

    def log_error(self, message: str, **kwargs):
        """Log error message."""
        self._log_with_context("ERROR", message, **kwargs)

    def _log_with_context(self, level: str, message: str, **kwargs):
        """Log message with context at specified level."""
        request_id = kwargs.get("request_id", "")
        prefix = f"[{request_id}] " if request_id else ""

        full_message = f"{prefix}{message}"

        if kwargs:
            full_message += f"\nContext: {self._format_json(kwargs)}"

        getattr(self.logger, level.lower())(full_message)

    def _generate_request_id(self) -> str:
        """Generate a unique request ID."""
        from uuid import uuid4

        return str(uuid4())[:8]

    def create_child_observer(self, context: Dict[str, Any]) -> "ContextualLoggingObserver":
        """
        Create a child observer with additional context.

        Args:
            context: Context to be included in all log messages

        Returns:
            A contextual logging observer
        """
        return ContextualLoggingObserver(self, context)


class ContextualLoggingObserver:
    """
    A wrapper around BuckarooLoggingObserver that includes context in all log messages.
    """

    def __init__(self, parent: BuckarooLoggingObserver, context: Dict[str, Any]):
        """
        Initialize contextual observer.

        Args:
            parent: Parent logging observer
            context: Context to include in all messages
        """
        self.parent = parent
        self.context = context

    def log_request(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[Any] = None,
        **kwargs,
    ):
        """Log request with context."""
        merged_kwargs = {**self.context, **kwargs}
        self.parent.log_request(method, url, headers, body, **merged_kwargs)

    def log_response(
        self,
        status_code: int,
        headers: Optional[Dict[str, str]] = None,
        body: Optional[Any] = None,
        duration_ms: Optional[float] = None,
        **kwargs,
    ):
        """Log response with context."""
        merged_kwargs = {**self.context, **kwargs}
        self.parent.log_response(status_code, headers, body, duration_ms, **merged_kwargs)

    def log_exception(
        self, exception: Exception, context: Optional[Dict[str, Any]] = None, **kwargs
    ):
        """Log exception with context."""
        merged_context = {**self.context}
        if context:
            merged_context.update(context)
        merged_kwargs = {**kwargs}
        self.parent.log_exception(exception, merged_context, **merged_kwargs)

    def log_payment_operation(
        self,
        operation: str,
        payment_method: str,
        amount: Optional[float] = None,
        currency: Optional[str] = None,
        **kwargs,
    ):
        """Log payment operation with context."""
        merged_kwargs = {**self.context, **kwargs}
        self.parent.log_payment_operation(
            operation, payment_method, amount, currency, **merged_kwargs
        )

    def log_info(self, message: str, **kwargs):
        """Log info with context."""
        merged_kwargs = {**self.context, **kwargs}
        self.parent.log_info(message, **merged_kwargs)

    def log_debug(self, message: str, **kwargs):
        """Log debug with context."""
        merged_kwargs = {**self.context, **kwargs}
        self.parent.log_debug(message, **merged_kwargs)

    def log_warning(self, message: str, **kwargs):
        """Log warning with context."""
        merged_kwargs = {**self.context, **kwargs}
        self.parent.log_warning(message, **merged_kwargs)

    def log_error(self, message: str, **kwargs):
        """Log error with context."""
        merged_kwargs = {**self.context, **kwargs}
        self.parent.log_error(message, **merged_kwargs)


def create_logger(
    level: LogLevel = LogLevel.INFO,
    destination: LogDestination = LogDestination.BOTH,
    log_file: str = "buckaroo.log",
    **kwargs,
) -> BuckarooLoggingObserver:
    """
    Convenience function to create a logging observer.

    Args:
        level: Log level
        destination: Where to send logs
        log_file: Log file name (if file logging enabled)
        **kwargs: Additional configuration options

    Returns:
        Configured logging observer
    """
    config = LogConfig(level=level, destination=destination, log_file=log_file, **kwargs)
    return BuckarooLoggingObserver(config)


def create_logger_from_env() -> BuckarooLoggingObserver:
    """
    Create logger from environment variables.

    Environment variables:
        BUCKAROO_LOG_LEVEL: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        BUCKAROO_LOG_DESTINATION: Destination (stdout, file, both)
        BUCKAROO_LOG_FILE: Log file path
        BUCKAROO_LOG_MASK_SENSITIVE: Whether to mask sensitive data (true/false)

    Returns:
        Configured logging observer
    """
    level_str = os.getenv("BUCKAROO_LOG_LEVEL", "INFO").upper()
    level = LogLevel(level_str) if level_str in [lv.value for lv in LogLevel] else LogLevel.INFO

    dest_str = os.getenv("BUCKAROO_LOG_DESTINATION", "both").lower()
    destination = (
        LogDestination(dest_str)
        if dest_str in [d.value for d in LogDestination]
        else LogDestination.BOTH
    )

    log_file = os.getenv("BUCKAROO_LOG_FILE", "buckaroo_sdk.log")
    mask_sensitive = os.getenv("BUCKAROO_LOG_MASK_SENSITIVE", "true").lower() == "true"

    config = LogConfig(
        level=level, destination=destination, log_file=log_file, mask_sensitive_data=mask_sensitive
    )

    return BuckarooLoggingObserver(config)
