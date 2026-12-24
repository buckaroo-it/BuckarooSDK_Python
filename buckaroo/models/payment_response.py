"""
Payment Response Model for Buckaroo SDK.

This module provides response objects for payment transactions.
"""

from typing import Any, Dict, Iterator, List, Optional
from dataclasses import dataclass
from .payment_request import Parameter


# Named constants for Buckaroo transaction status codes
class BuckarooStatusCode:
    """Named constants for Buckaroo transaction status codes."""

    # Success
    SUCCESS = 190

    # Sub code of a 190 that paid only a part of the requested amount
    PARTIAL_PAYMENT_SUB_CODE = "S003"

    # Pending
    PENDING_INPUT = 790
    PENDING_PROCESSING = 791
    AWAITING_CONSUMER = 792
    ON_HOLD = 793

    # Failed
    PAYMENT_FAILED = 490
    VALIDATION_FAILED = 491
    TECHNICAL_ERROR = 492
    REJECTED = 690
    CANCELLED_BY_MERCHANT = 691
    CANCELLED_BY_CONSUMER = 692

    # Cancelled
    CANCELLED = 890
    CANCELLED_BY_CONSUMER_LATE = 891

    PENDING_CODES = {PENDING_INPUT, PENDING_PROCESSING, AWAITING_CONSUMER, ON_HOLD}
    FAILED_CODES = {PAYMENT_FAILED, VALIDATION_FAILED, TECHNICAL_ERROR, REJECTED}
    CANCELLED_CODES = {
        CANCELLED,
        CANCELLED_BY_CONSUMER_LATE,
        CANCELLED_BY_MERCHANT,
        CANCELLED_BY_CONSUMER,
    }


def is_partial_payment(data: Any) -> bool:
    """Return True when a transaction answer describes a partial payment.

    Buckaroo reports each part with status 190. The answer to the payment itself
    has sub code S003 and asks for a ``PayRemainder`` action; a later status
    request for the same transaction returns only the sub code.

    Args:
        data: Response body of a transaction or status request.
    """
    if not isinstance(data, dict):
        return False

    status = data.get("Status")
    sub_code = status.get("SubCode") if isinstance(status, dict) else None
    if isinstance(sub_code, dict):
        sub_code = sub_code.get("Code")
    if sub_code == BuckarooStatusCode.PARTIAL_PAYMENT_SUB_CODE:
        return True

    action = data.get("RequiredAction")
    return isinstance(action, dict) and (
        action.get("Name") == "PayRemainder" or bool(action.get("PayRemainderDetails"))
    )


@dataclass
class StatusCode:
    """Represents a Buckaroo status code."""

    code: int
    description: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StatusCode":
        """Create StatusCode from dictionary."""
        if data is None:
            data = {}
        if isinstance(data, int):
            return cls(code=data, description="")
        if isinstance(data, dict):
            return cls(code=data.get("Code", 0), description=data.get("Description", ""))
        return cls(code=0, description="")


@dataclass
class Status:
    """Represents the status of a payment transaction."""

    code: StatusCode
    sub_code: StatusCode
    datetime: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Status":
        """Create Status from dictionary."""
        if data is None:
            data = {}

        # Handle SubCode being None
        sub_code_data = data.get("SubCode")
        if sub_code_data is None:
            sub_code_data = {}

        return cls(
            code=StatusCode.from_dict(data.get("Code", {})),
            sub_code=StatusCode.from_dict(sub_code_data),
            datetime=data.get("DateTime", ""),
        )


@dataclass
class RequiredAction:
    """Represents a required action for the payment."""

    redirect_url: Optional[str]
    requested_information: Optional[Any]
    pay_remainder_details: Optional[Any]
    name: str
    type_deprecated: int

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RequiredAction":
        """Create RequiredAction from dictionary."""
        if data is None:
            data = {}
        return cls(
            redirect_url=data.get("RedirectURL"),
            requested_information=data.get("RequestedInformation"),
            pay_remainder_details=data.get("PayRemainderDetails"),
            name=data.get("Name", ""),
            type_deprecated=data.get("TypeDeprecated", 0),
        )


# Backward-compatible alias: ServiceParameter was the old name for Parameter in responses
ServiceParameter = Parameter


@dataclass
class Service:
    """Represents a payment service."""

    name: str
    action: Optional[str]
    parameters: List[Parameter]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Service":
        """Create Service from dictionary."""
        if data is None:
            data = {}

        parameters = []
        if "Parameters" in data and data["Parameters"]:
            parameters = [Parameter.from_dict(param) for param in data["Parameters"]]

        return cls(name=data.get("Name", ""), action=data.get("Action"), parameters=parameters)


class PaymentResponse:
    """
    Represents a response from the Buckaroo payment API.

    This class provides convenient access to all payment response data
    and includes helper methods for common operations.

    ``success`` is HTTP-level only: it is true for every 2xx answer, including
    failed, rejected and cancelled payments. Use :meth:`is_successful` (paid in
    full) together with :meth:`is_partially_paid`, :meth:`is_pending`,
    :meth:`is_failed` and :meth:`is_cancelled` to read the outcome of the
    transaction.
    """

    def __init__(self, response_data: Dict[str, Any]):
        """
        Initialize PaymentResponse from response dictionary.

        Args:
            response_data: Raw response data from BuckarooResponse.to_dict()
        """
        if response_data is None:
            response_data = {}
        self._raw_data = response_data
        self._parse_response()

    def _parse_response(self):
        """Parse the response data into structured objects."""
        data = self._raw_data.get("data", {})

        # Basic response info. ``success`` only says the HTTP call returned
        # 2xx; it is not the outcome of the payment (see is_successful()).
        self.status_code = self._raw_data.get("status_code", 0)
        self.success = self._raw_data.get("success", False)
        self.headers = self._raw_data.get("headers", {})

        # Payment identifiers
        self.key = data.get("Key")
        self.payment_key = data.get("PaymentKey")

        # Status information
        self.status = Status.from_dict(data.get("Status", {})) if "Status" in data else None

        # Required action (for redirects, etc.)
        required_action_data = data.get("RequiredAction")
        self.required_action = (
            RequiredAction.from_dict(required_action_data)
            if required_action_data is not None
            else None
        )

        # Services
        self.services = []
        if "Services" in data and data["Services"]:
            self.services = [Service.from_dict(service) for service in data["Services"]]

        # Payment details
        self.invoice = data.get("Invoice")
        self.service_code = data.get("ServiceCode")
        self.is_test = data.get("IsTest", False)
        self.currency = data.get("Currency")
        self.amount_debit = data.get("AmountDebit")
        self.amount_credit = data.get("AmountCredit")  # For refunds
        self.transaction_type = data.get("TransactionType")
        self.mutation_type = data.get("MutationType")

        # Additional fields
        self.custom_parameters = data.get("CustomParameters")
        self.additional_parameters = data.get("AdditionalParameters")
        self.request_errors = data.get("RequestErrors")
        self.related_transactions = data.get("RelatedTransactions")
        self.consumer_message = data.get("ConsumerMessage")
        self.message = data.get("Message")
        self.order = data.get("Order")
        self.issuing_country = data.get("IssuingCountry")
        self.start_recurrent = data.get("StartRecurrent", False)
        self.recurring = data.get("Recurring", False)
        self.customer_name = data.get("CustomerName")
        self.payer_hash = data.get("PayerHash")

        # Convenience properties, read from the response itself. A value the
        # caller supplied in the envelope takes precedence.
        self.transaction_key = self._raw_value("transaction_key", self.key)
        self.buckaroo_status_code = self._raw_value(
            "buckaroo_status_code", self._parsed_status_code()
        )
        self.buckaroo_status_message = self._raw_value(
            "buckaroo_status_message", self._parsed_status_message()
        )
        self.redirect_url = self._raw_value(
            "redirect_url",
            self.required_action.redirect_url if self.required_action else None,
        )
        self.is_successful_payment = bool(
            self._raw_value(
                "is_successful_payment",
                self._is_paid() and not is_partial_payment(data),
            )
        )

    def _is_paid(self) -> bool:
        """Return True for HTTP 2xx with status 190, for a full or a partial payment."""
        return self.success is True and self.buckaroo_status_code == BuckarooStatusCode.SUCCESS

    def _raw_value(self, name: str, parsed: Any) -> Any:
        """Return the envelope value for ``name``, or ``parsed`` when it has none."""
        value = self._raw_data.get(name)
        return parsed if value is None else value

    def _parsed_status_code(self) -> Optional[int]:
        """Return ``Status.Code.Code`` when it is an integer, else ``None``."""
        if self.status is None:
            return None
        code = self.status.code.code
        return code if type(code) is int and code else None

    def _parsed_status_message(self) -> Optional[str]:
        """Return the sub-code description, falling back to the code description."""
        if self.status is None:
            return None
        return self.status.sub_code.description or self.status.code.description or None

    def is_pending(self) -> bool:
        """Check if the payment is pending."""
        if self.status and self.status.code:
            return self.status.code.code in BuckarooStatusCode.PENDING_CODES
        return False

    def is_successful(self) -> bool:
        """Check if the payment was successful.

        True only for an HTTP 2xx response with Buckaroo status 190 that is not a
        partial payment (see :meth:`is_partially_paid`). Pending (79x), failed
        (49x, 690) and cancelled (69x, 89x) payments return False.
        """
        return self.is_successful_payment

    def is_partially_paid(self) -> bool:
        """Check if this transaction paid only a part of the requested amount.

        This happens for example with a gift card whose balance is too low.
        ``amount_debit`` is the part that was paid. In the answer to the payment,
        ``required_action.pay_remainder_details`` holds the open amount and the key
        of the group transaction.

        It describes this transaction, not the order: it stays True after the
        remainder is paid. The status of the group transaction covers the order.

        Also works for a push message, which has no HTTP status:
        ``PaymentResponse({"data": push["Transaction"]})``.
        """
        return (
            self._raw_data.get("success") is not False
            and self.buckaroo_status_code == BuckarooStatusCode.SUCCESS
            and is_partial_payment(self._raw_data.get("data"))
        )

    def is_cancelled(self) -> bool:
        """Check if the payment was cancelled."""
        if self.status and self.status.code:
            return self.status.code.code in BuckarooStatusCode.CANCELLED_CODES
        return False

    def is_failed(self) -> bool:
        """Check if the payment failed."""
        if self.status and self.status.code:
            return self.status.code.code in BuckarooStatusCode.FAILED_CODES
        return False

    def requires_action(self) -> bool:
        """Check if the payment requires additional action (like redirect)."""
        return self.required_action is not None

    def get_redirect_url(self) -> Optional[str]:
        """Get the redirect URL from the required action, if any."""
        if self.required_action is not None:
            return self.required_action.redirect_url
        return self.redirect_url

    def get_transaction_id(self) -> Optional[str]:
        """Get the transaction ID from service parameters."""
        for service in self.services:
            for param in service.parameters:
                if param.name.lower() == "transactionid":
                    return param.value
        return None

    def get_service_parameter(self, parameter_name: str) -> Optional[Any]:
        """
        Get a specific service parameter value.

        Args:
            parameter_name: Name of the parameter to retrieve

        Returns:
            Parameter value if found, None otherwise
        """
        for service in self.services:
            for param in service.parameters:
                if param.name.lower() == parameter_name.lower():
                    return param.value
        return None

    _ERROR_TYPES = (
        "ChannelErrors",
        "ServiceErrors",
        "ActionErrors",
        "ParameterErrors",
        "CustomParameterErrors",
    )

    @staticmethod
    def _normalize_error_bucket(bucket: Any) -> List[Dict[str, Any]]:
        """Coerce a ``RequestErrors`` bucket into a list of dict entries.

        Real-world Buckaroo responses occasionally collapse a single-error
        bucket into a bare dict, or supply unexpected scalars. Coerce both
        shapes here so callers can iterate without type checks.
        """
        if isinstance(bucket, list):
            return [entry for entry in bucket if isinstance(entry, dict)]
        if isinstance(bucket, dict):
            return [bucket]
        return []

    def _iter_error_entries(self) -> Iterator[Dict[str, Any]]:
        """Yield error-entry dicts across every bucket in priority order."""
        errors = self.request_errors
        if not isinstance(errors, dict):
            return
        for bucket_name in self._ERROR_TYPES:
            for entry in self._normalize_error_bucket(errors.get(bucket_name)):
                yield entry

    def has_error(self) -> bool:
        """Return True when ``RequestErrors`` carries any usable entry."""
        return next(self._iter_error_entries(), None) is not None

    def get_first_error(self) -> Dict[str, Any]:
        """Return the first error entry from ``RequestErrors``, or ``{}``."""
        return next(self._iter_error_entries(), {})

    def has_consumer_message(self) -> bool:
        """Return True when the response carries a non-empty ConsumerMessage."""
        message = self.consumer_message or {}
        if isinstance(message, dict):
            return bool(message.get("HtmlText"))
        return False

    def get_consumer_message(self) -> str:
        """Return the consumer-facing HTML message, or ``''``."""
        message = self.consumer_message or {}
        if isinstance(message, dict):
            return message.get("HtmlText") or ""
        return ""

    def has_message(self) -> bool:
        """Return True when the top-level ``Message`` field is set."""
        return bool(self.message)

    def get_message(self) -> str:
        """Return the top-level ``Message`` field, or ``''``."""
        return self.message or ""

    def has_sub_code_message(self) -> bool:
        """Return True when ``Status.SubCode.Description`` is set."""
        return bool(self.status and self.status.sub_code and self.status.sub_code.description)

    def get_sub_code_message(self) -> str:
        """Return the ``Status.SubCode.Description``, or ``''``."""
        if self.has_sub_code_message():
            return self.status.sub_code.description
        return ""

    def has_some_error(self) -> bool:
        """Return True when any error/message channel carries text."""
        return bool(self.get_some_error())

    def get_some_error(self) -> str:
        """Return the most-specific error message from the response.

        Walks the response in priority order, mirroring PHP SDK's
        ``TransactionResponse::getSomeError``:

        1. The first entry from ``RequestErrors[*]`` (ChannelErrors,
           ServiceErrors, ActionErrors, ParameterErrors,
           CustomParameterErrors) → ``ErrorMessage``.
        2. ``ConsumerMessage.HtmlText`` (consumer-facing copy).
        3. Top-level ``Message`` (gateway-level message).
        4. ``Status.SubCode.Description`` (e.g. Riverty 491 reason).

        Returns ``''`` when none of those carry text.
        """
        for entry in self._iter_error_entries():
            message = entry.get("ErrorMessage")
            if message:
                return message
        if self.has_consumer_message():
            return self.get_consumer_message()
        if self.has_message():
            return self.get_message()
        if self.has_sub_code_message():
            return self.get_sub_code_message()
        return ""

    def to_dict(self) -> Dict[str, Any]:
        """Convert the response back to a dictionary."""
        return self._raw_data

    def __str__(self) -> str:
        """String representation of the payment response."""
        status_desc = (
            f"{self.status.code.code} - {self.status.code.description}"
            if self.status
            else "Unknown"
        )
        return f"PaymentResponse(key={self.key}, status={status_desc}, amount={self.amount_debit} {self.currency})"

    def __repr__(self) -> str:
        """Detailed string representation."""
        return (
            f"PaymentResponse(key={self.key}, payment_key={self.payment_key}, "
            f"status_code={self.status_code}, success={self.success}, "
            f"is_test={self.is_test}, currency={self.currency}, "
            f"amount={self.amount_debit})"
        )
