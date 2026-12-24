"""Tests for :class:`buckaroo.services.reply.http_post.HttpPost`."""

from __future__ import annotations

import warnings
from hashlib import sha1

import pytest

from buckaroo.services.reply.http_post import HttpPost


SECRET = "secretkey"
STORE = "storekey"


def _sign(params: dict, secret: str = SECRET) -> str:
    """Reference SHA-1 signature per Buckaroo's documented algorithm."""
    items = [(k, v) for k, v in params.items() if k.lower() != "brq_signature"]
    filtered = [
        (k, v) for k, v in items if any(k.lower().startswith(p) for p in ("add_", "brq_", "cust_"))
    ]
    sorted_items = sorted(filtered, key=lambda pair: pair[0].lower())
    sign_string = "".join(f"{k}={v if v is not None else ''}" for k, v in sorted_items)
    sign_string += secret
    return sha1(sign_string.encode("utf-8")).hexdigest()


class TestComputeSignature:
    def test_sorts_keys_case_insensitively(self):
        h = HttpPost(SECRET, store_key=STORE)
        params = {"brq_b": "2", "BRQ_a": "1"}
        assert (
            h.compute_signature(params)
            == sha1(f"BRQ_a=1brq_b=2{SECRET}".encode("utf-8")).hexdigest()
        )

    def test_excludes_brq_signature_field(self):
        h = HttpPost(SECRET, store_key=STORE)
        params = {"brq_x": "1", "brq_signature": "deadbeef"}
        expected = sha1(f"brq_x=1{SECRET}".encode("utf-8")).hexdigest()
        assert h.compute_signature(params) == expected

    def test_filters_to_brq_add_cust_prefixes_only(self):
        h = HttpPost(SECRET, store_key=STORE)
        params = {"brq_a": "1", "add_b": "2", "cust_c": "3", "other_d": "4"}
        expected = sha1(f"add_b=2brq_a=1cust_c=3{SECRET}".encode("utf-8")).hexdigest()
        assert h.compute_signature(params) == expected

    @pytest.mark.parametrize("value", ["hello+world", "hello world", "100%25", "50% off"])
    def test_signs_values_as_given(self, value):
        h = HttpPost(SECRET, store_key=STORE)
        params = {"brq_x": value}
        expected = sha1(f"brq_x={value}{SECRET}".encode("utf-8")).hexdigest()
        assert h.compute_signature(params) == expected

    def test_handles_empty_value(self):
        h = HttpPost(SECRET, store_key=STORE)
        params = {"brq_x": ""}
        expected = sha1(f"brq_x={SECRET}".encode("utf-8")).hexdigest()
        assert h.compute_signature(params) == expected


class TestValidate:
    def test_returns_true_for_valid_signature(self):
        h = HttpPost(SECRET, store_key=STORE)
        params = {"brq_amount": "10.00", "brq_invoicenumber": "INV-1", "brq_websitekey": STORE}
        params["brq_signature"] = _sign(params)
        assert h.validate(params) is True

    def test_returns_false_for_invalid_signature(self):
        h = HttpPost(SECRET, store_key=STORE)
        params = {"brq_amount": "10.00", "brq_websitekey": STORE, "brq_signature": "not-a-real-sig"}
        assert h.validate(params) is False

    def test_returns_false_when_signature_missing(self):
        h = HttpPost(SECRET, store_key=STORE)
        assert h.validate({"brq_amount": "10.00", "brq_websitekey": STORE}) is False

    def test_returns_false_when_signature_empty(self):
        h = HttpPost(SECRET, store_key=STORE)
        params = {"brq_amount": "10.00", "brq_websitekey": STORE, "brq_signature": ""}
        assert h.validate(params) is False

    def test_signature_field_lookup_is_case_insensitive(self):
        h = HttpPost(SECRET, store_key=STORE)
        params = {"brq_amount": "10.00", "brq_websitekey": STORE}
        params["BRQ_SIGNATURE"] = _sign(params)
        assert h.validate(params) is True

    def test_uses_constant_time_compare(self):
        h = HttpPost(SECRET, store_key=STORE)
        params = {"brq_amount": "10.00", "brq_websitekey": STORE}
        valid = _sign(params)
        params["brq_signature"] = "0" * len(valid)
        assert h.validate(params) is False

    def test_returns_false_for_other_store(self):
        params = {"brq_amount": "10.00", "brq_websitekey": "other-store"}
        params["brq_signature"] = _sign(params)
        assert HttpPost(SECRET, store_key=STORE).validate(params) is False

    def test_returns_false_without_store_key(self):
        params = {"brq_amount": "10.00"}
        params["brq_signature"] = _sign(params)
        assert HttpPost(SECRET, store_key=STORE).validate(params) is False


class TestValuesAsReceived:
    @pytest.mark.parametrize("value", ["a+b", "50%25", "%41", "50% off", "a b", "caf\u00e9"])
    def test_accepts_signed_value(self, value):
        params = {"brq_description": value, "brq_websitekey": STORE}
        params["brq_signature"] = _sign(params)
        assert HttpPost(SECRET, store_key=STORE).validate(params) is True

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("brq_transactions", "AB%431"),
            ("brq_invoicenumber", "INV%2D1"),
            ("brq_description", "two+words"),
            ("brq_websitekey", "store%6Bey"),
        ],
    )
    def test_rejects_value_encoded_again(self, field, value):
        params = {
            "brq_description": "two words",
            "brq_invoicenumber": "INV-1",
            "brq_transactions": "ABC1",
            "brq_websitekey": STORE,
        }
        params["brq_signature"] = _sign(params)
        h = HttpPost(SECRET, store_key=STORE)
        assert h.validate(params) is True
        assert h.validate({**params, field: value}) is False

    def test_rejects_non_ascii_store_key(self):
        params = {"brq_amount": "10.00", "brq_websitekey": "st\u00f6re"}
        params["brq_signature"] = _sign(params)
        assert HttpPost(SECRET, store_key=STORE).validate(params) is False


class TestConstruction:
    @pytest.mark.parametrize("secret_key", ["", "   ", None])
    def test_rejects_empty_secret_key(self, secret_key):
        with pytest.raises(ValueError):
            HttpPost(secret_key)

    @pytest.mark.parametrize("store_key", ["", "   "])
    def test_rejects_empty_store_key(self, store_key):
        with pytest.raises(ValueError):
            HttpPost(SECRET, store_key=store_key)

    def test_strips_keys(self):
        h = HttpPost("  sec  ", store_key="  store  ")
        assert h.secret_key == "sec"
        assert h.store_key == "store"

    @pytest.mark.parametrize("kwargs", [{}, {"store_key": None}])
    def test_warns_without_store_key(self, kwargs):
        with pytest.warns(FutureWarning, match="Pass store_key") as caught:
            HttpPost(SECRET, **kwargs)
        assert len(caught) == 1
        assert caught[0].filename == __file__

    def test_does_not_warn_with_store_key(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            HttpPost(SECRET, store_key=STORE)

    @pytest.mark.filterwarnings("ignore:HttpPost without store_key:FutureWarning")
    def test_store_key_is_optional(self):
        h = HttpPost(SECRET)
        assert h.store_key is None
        params = {"brq_amount": "10.00"}
        params["brq_signature"] = _sign(params)
        assert h.validate(params) is True


def _validate(params: dict) -> bool:
    params = {**params, "brq_websitekey": STORE}
    params["brq_signature"] = _sign(params)
    return HttpPost(SECRET, store_key=STORE).validate(params)


class TestSignedFieldRules:
    def test_rejects_value_with_field_assignment(self):
        assert _validate({"add_note": "xbrq_amount=100.00", "brq_amount": "0.01"}) is False

    def test_rejects_encoded_field_assignment_in_value(self):
        params = {
            "add_note": "xbrq_statuscode%3D190",
            "brq_statuscode": "690",
            "brq_websitekey": STORE,
        }
        params["brq_signature"] = _sign(
            {"add_note": "xbrq_statuscode=190", "brq_statuscode": "690", "brq_websitekey": STORE}
        )
        assert HttpPost(SECRET, store_key=STORE).validate(params) is False

    def test_rejects_keys_differing_only_in_case(self):
        assert (
            _validate({"add_note": "x", "BRQ_STATUSCODE": "190", "brq_statuscode": "690"}) is False
        )

    @pytest.mark.parametrize(
        "key",
        [
            "add_note=x",
            "brq_tbrq_statuscode",
            "brq_xadd_note",
            "add_xcust_name",
            "brq_",
            "brq_amount\n",
            "brq_n\u00e4me",
        ],
    )
    def test_rejects_malformed_signed_key(self, key):
        assert _validate({key: "190", "brq_amount": "10.00"}) is False

    @pytest.mark.filterwarnings("ignore:HttpPost without store_key:FutureWarning")
    def test_rules_apply_without_store_key(self):
        params = {"add_note": "xbrq_amount=100.00", "brq_amount": "0.01"}
        params["brq_signature"] = _sign(params)
        assert HttpPost(SECRET).validate(params) is False

    def test_rejects_non_string_value(self):
        assert _validate({"brq_amount": ["10.00"], "brq_statuscode": "190"}) is False

    def test_accepts_ordinary_values(self):
        params = {
            "ADD_order_source": "web",
            "add_note": "size=large; colour=blue",
            "brq_amount": "10.00",
            "brq_customer_name": "brq_ Customer & Co",
            "brq_payer_hash": "dGVzdA==",
            "brq_statuscode": "190",
            "brq_statusmessage": "",
            "CUST_CustomerBillingCompany": "Example add_ventures",
        }
        assert _validate(params) is True


class TestPayLink:
    KEY = "brq_SERVICE_payperemail_PayLink"
    TRX = "49751721149C447D8F22DE9499DAB0AB"
    LINK = f"https://testcheckout.buckaroo.nl/html/?brq_paydirect_trx={TRX}"

    @pytest.mark.parametrize(
        "key", [KEY, "BRQ_SERVICE_PAYPEREMAIL_PAYLINK", "brq_service_x_paylink"]
    )
    def test_accepts_pay_link(self, key):
        assert _validate({key: self.LINK, "brq_statuscode": "190"}) is True

    def test_rejects_changed_pay_link(self):
        params = {self.KEY: self.LINK, "brq_websitekey": STORE}
        params["brq_signature"] = _sign(params)
        params[self.KEY] = self.LINK.replace(self.TRX, "0" * 32)
        assert HttpPost(SECRET, store_key=STORE).validate(params) is False

    @pytest.mark.parametrize("key", ["add_note", "brq_description", "brq_service_ideal_link"])
    def test_rejects_pay_link_in_other_field(self, key):
        assert _validate({key: self.LINK, "brq_statuscode": "190"}) is False

    @pytest.mark.parametrize(
        "value",
        [
            f"{LINK}brq_statuscode=190",
            f"{LINK}&brq_statuscode=190",
            f"{LINK}\n",
            f"x{LINK}",
            LINK.replace("https", "http"),
            LINK[:-1],
            LINK.replace("/html/", "/brq_amount=1/"),
            LINK.replace("brq_paydirect_trx", "brq_statuscode"),
        ],
    )
    def test_rejects_other_value_in_pay_link_field(self, value):
        assert _validate({self.KEY: value, "brq_statuscode": "690"}) is False
