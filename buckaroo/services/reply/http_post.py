"""Form-encoded push verifier (SHA-1 over ``brq_signature``).

Mirrors PHP ``Handlers/Reply/HttpPost.php``. Buckaroo signs form-style push
notifications with a SHA-1 digest over the sorted ``brq_*`` / ``add_*`` /
``cust_*`` parameters concatenated with the merchant secret key, delivered
in the ``brq_signature`` field of the form body.

Pass the values as the web framework delivers them, URL-decoded exactly once.
The signature is computed over the values as given.

Use a valid reply as a signal that something changed, and request the status of
the transaction from Buckaroo before acting on it.
"""

from __future__ import annotations

import hmac
import re
import warnings
from hashlib import sha1
from typing import List, Mapping, Optional, Tuple

_SIGNED_KEY = re.compile(r"(brq|add|cust)_(?!\w*(brq|add|cust)_)\w+", re.IGNORECASE | re.ASCII)
_FIELD_ASSIGNMENT = re.compile(r"(brq|add|cust)_\w+=", re.IGNORECASE | re.ASCII)

# The payment link of Pay Per Email and PayLink: a URL whose only parameter is the transaction key.
_PAY_LINK_KEY = re.compile(r"brq_service_[a-z0-9]+_paylink", re.IGNORECASE | re.ASCII)
_PAY_LINK_VALUE = re.compile(
    r"https://[a-z0-9.-]+(:[0-9]+)?/[^\s?#=]*\?brq_paydirect_trx=[a-f0-9]{32}",
    re.IGNORECASE | re.ASCII,
)


class HttpPost:
    """Verify SHA-1 signatures on form-style Buckaroo pushes.

    Pass ``store_key`` to check that a reply belongs to your website. Leaving it
    out is deprecated: it will be required in the next major version.
    """

    SIGNATURE_FIELD = "brq_signature"
    INCLUDE_PREFIXES = ("add_", "brq_", "cust_")

    def __init__(self, secret_key: str, store_key: Optional[str] = None) -> None:
        if secret_key is None or not secret_key.strip():
            raise ValueError("Secret key must be provided")
        if store_key is not None and not store_key.strip():
            raise ValueError("Store key must be provided")
        if store_key is None:
            # FutureWarning: Python hides a DeprecationWarning in most applications.
            warnings.warn(
                "HttpPost without store_key does not check the website key of a reply. "
                "Pass store_key; it will be required in the next major version.",
                FutureWarning,
                stacklevel=2,
            )
        self.secret_key = secret_key.strip()
        self.store_key = store_key.strip() if store_key is not None else None

    def validate(self, params: Mapping[str, object]) -> bool:
        """Return True if ``params['brq_signature']`` matches the computed signature."""
        if len({k.lower() for k in params}) != len(params):
            return False

        provided = next(
            (v for k, v in params.items() if k.lower() == self.SIGNATURE_FIELD),
            None,
        )
        if not provided or not isinstance(provided, str):
            return False

        if self.store_key is not None:
            store_key = next((v for k, v in params.items() if k.lower() == "brq_websitekey"), None)
            if not isinstance(store_key, str) or not hmac.compare_digest(
                store_key.encode("utf-8"), self.store_key.encode("utf-8")
            ):
                return False

        fields = self._signed_fields(params)
        if any(not isinstance(v, (str, int, float)) and v is not None for _, v in fields):
            return False
        if not hmac.compare_digest(provided, self._sign(fields)):
            return False

        return all(self._is_valid_field(k, self._value(v)) for k, v in fields)

    def compute_signature(self, params: Mapping[str, object]) -> str:
        """Compute the expected SHA-1 signature for a form-style push."""
        return self._sign(self._signed_fields(params))

    def _signed_fields(self, params: Mapping[str, object]) -> List[Tuple[str, object]]:
        filtered = [
            (k, v)
            for k, v in params.items()
            if k.lower() != self.SIGNATURE_FIELD
            and any(k.lower().startswith(p) for p in self.INCLUDE_PREFIXES)
        ]
        return sorted(filtered, key=lambda pair: pair[0].lower())

    def _sign(self, fields: List[Tuple[str, object]]) -> str:
        sign_string = "".join(f"{k}={self._value(v)}" for k, v in fields)
        sign_string += self.secret_key
        return sha1(sign_string.encode("utf-8")).hexdigest()

    @staticmethod
    def _is_valid_field(key: str, value: str) -> bool:
        if not _SIGNED_KEY.fullmatch(key):
            return False
        if not _FIELD_ASSIGNMENT.search(value):
            return True
        return bool(_PAY_LINK_KEY.fullmatch(key) and _PAY_LINK_VALUE.fullmatch(value))

    @staticmethod
    def _value(value: object) -> str:
        return "" if value is None else f"{value}"
