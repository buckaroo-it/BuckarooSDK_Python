"""Tests for :class:`buckaroo.services.reply.json_reply.Json`.

Given a known-good ``Authorization`` header in the format Buckaroo sends,
:class:`Json` must accept it.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from buckaroo.config.buckaroo_config import BuckarooConfig
from buckaroo.http.client import BuckarooHttpClient
from buckaroo.services.reply.json_reply import Json


STORE = "storekey123"
SECRET = "secretkey"


NONCE = "6c0524fea44e4ac2aa96defc79184223"
TIMESTAMP = "1700000000"


def _build_valid_header(method: str, url: str, body: str = "") -> str:
    """Build the Authorization header in the format of a Buckaroo push message."""
    return _build_header_with(NONCE, TIMESTAMP, url, method, body)


def _build_header_with(
    nonce: str, timestamp: str, url: str, method: str = "POST", body: str = ""
) -> str:
    """Sign a request with the SDK's own HMAC generator, a chosen nonce and timestamp."""
    client = BuckarooHttpClient(STORE, SECRET, BuckarooConfig())
    with patch("buckaroo.http.client.uuid.uuid4", return_value=nonce):
        return client._generate_hmac_signature(method, url, body, timestamp)["Authorization"]


class TestValidate:
    def test_accepts_valid_header_for_empty_body(self):
        url = "https://checkout.buckaroo.nl/json/Transaction/Push"
        header = _build_valid_header("POST", url, "")
        assert Json(STORE, SECRET).validate(header, url, "POST", "") is True

    def test_accepts_valid_header_for_json_body(self):
        url = "https://checkout.buckaroo.nl/json/Transaction/Push"
        body = '{"Transaction":{"Status":{"Code":190}}}'
        header = _build_valid_header("POST", url, body)
        assert Json(STORE, SECRET).validate(header, url, "POST", body) is True

    def test_accepts_body_as_bytes(self):
        url = "https://checkout.buckaroo.nl/json/Transaction/Push"
        body = '{"k":"v"}'
        header = _build_valid_header("POST", url, body)
        assert Json(STORE, SECRET).validate(header, url, "POST", body.encode("utf-8")) is True

    def test_rejects_tampered_body(self):
        url = "https://checkout.buckaroo.nl/json/Transaction/Push"
        body = '{"Transaction":{"Status":{"Code":190}}}'
        header = _build_valid_header("POST", url, body)
        tampered = '{"Transaction":{"Status":{"Code":690}}}'
        assert Json(STORE, SECRET).validate(header, url, "POST", tampered) is False

    def test_rejects_tampered_uri(self):
        url = "https://checkout.buckaroo.nl/json/Transaction/Push"
        header = _build_valid_header("POST", url, "")
        assert (
            Json(STORE, SECRET).validate(
                header, "https://checkout.buckaroo.nl/json/Other", "POST", ""
            )
            is False
        )

    def test_rejects_tampered_method(self):
        url = "https://checkout.buckaroo.nl/json/Transaction/Push"
        header = _build_valid_header("POST", url, "")
        assert Json(STORE, SECRET).validate(header, url, "GET", "") is False

    def test_rejects_wrong_secret_key(self):
        url = "https://checkout.buckaroo.nl/json/Transaction/Push"
        header = _build_valid_header("POST", url, "")
        assert Json(STORE, "different_secret").validate(header, url, "POST", "") is False

    def test_rejects_malformed_header_too_few_parts(self):
        assert Json(STORE, SECRET).validate("hmac storekey:hash:nonce", "/x", "POST", "") is False

    def test_rejects_malformed_header_too_many_parts(self):
        assert (
            Json(STORE, SECRET).validate("hmac storekey:hash:nonce:time:extra", "/x", "POST", "")
            is False
        )

    def test_rejects_empty_header(self):
        assert Json(STORE, SECRET).validate("", "/x", "POST", "") is False

    def test_rejects_none_header(self):
        assert Json(STORE, SECRET).validate(None, "/x", "POST", "") is False

    def test_accepts_ten_digit_timestamp(self):
        url = "https://shop.example/push"
        header = _build_header_with(NONCE, "1700000000", url)
        assert Json(STORE, SECRET).validate(header, url, "POST", "") is True

    @pytest.mark.parametrize(
        "timestamp",
        [
            "",
            "170000000",
            "17000000001",
            "1700000000n",
            "1700000000\n",
            " 1700000000",
            "+170000000",
            "170000000.",
            "\u0661700000000",
        ],
    )
    def test_rejects_other_timestamp_formats(self, timestamp):
        url = "https://shop.example/push"
        header = _build_header_with(NONCE, timestamp, url)
        assert Json(STORE, SECRET).validate(header, url, "POST", "") is False

    def test_rejects_characters_moved_between_nonce_and_timestamp(self):
        url = "https://shop.example/push"
        header = _build_header_with(NONCE, TIMESTAMP, url)
        prefix = header.rsplit(":", 2)[0]
        validator = Json(STORE, SECRET)
        moved_right = f"{prefix}:{NONCE[1:]}:{TIMESTAMP}{NONCE[0]}"
        moved_left = f"{prefix}:{TIMESTAMP[-1]}{NONCE}:{TIMESTAMP[:-1]}"
        assert validator.validate(moved_right, url, "POST", "") is False
        assert validator.validate(moved_left, url, "POST", "") is False

    @pytest.mark.parametrize("nonce", [NONCE, NONCE.upper(), "0" * 32])
    def test_accepts_nonce_of_32_hexadecimal_characters(self, nonce):
        url = "https://shop.example/push"
        header = _build_header_with(nonce, TIMESTAMP, url, body="{}")
        assert Json(STORE, SECRET).validate(header, url, "POST", "{}") is True

    @pytest.mark.parametrize(
        "nonce", ["", "nonce123", NONCE[:-1], f"{NONCE}0", f"{NONCE[:-1]}g", f"{NONCE}\n"]
    )
    def test_rejects_other_nonce_formats(self, nonce):
        url = "https://shop.example/push"
        header = _build_header_with(nonce, TIMESTAMP, url, body="{}")
        assert Json(STORE, SECRET).validate(header, url, "POST", "{}") is False


class TestConstruction:
    def test_rejects_empty_store_key(self):
        with pytest.raises(ValueError):
            Json("", SECRET)

    def test_rejects_empty_secret_key(self):
        with pytest.raises(ValueError):
            Json(STORE, "")

    def test_strips_keys(self):
        j = Json("  store  ", "  sec  ")
        assert j.store_key == "store"
        assert j.secret_key == "sec"
