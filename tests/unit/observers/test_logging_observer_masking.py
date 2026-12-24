"""Sensitive names, tuples and setting names in the logging observer."""

import json

import pytest

from buckaroo.observers.logging_observer import (
    BuckarooLoggingObserver,
    LogConfig,
    LogDestination,
)

SECRET = "987654"
MASKED = "***MASKED***"

SENSITIVE_NAMES = [
    "PIN",
    "pin",
    "IntersolvePIN",
    "FashionChequePIN",
    "card_pin",
    "pin_code",
    "PinCode",
    "xpincode",
    "PINValue",
    "client_secret",
    "clientSecret",
    "expiry_date",
    "encrypted_card_data",
    "x-session-id",
    "X-Buckaroo-Store-Key",
    "pinNumber",
    "cardPinValue",
    "pin2",
    "TCSValidationCode",
    "validation_code",
    "security_code",
    "voucher_code",
    "payment_data",
    "storeKey",
    "accountNumber",
    "EncryptedSecurityCode",
    "SecurityCode",
    "SessionId",
    "session_id",
    "VoucherCode",
    "PaymentData",
    "secretKey",
]
ORDINARY_NAMES = [
    "shippingMethod",
    "ShippingCustomer",
    "Mapping",
    "pinnedItem",
    "spinRate",
    "CountryCode",
    "ServiceCode",
]


def _observer(mask=True):
    return BuckarooLoggingObserver(
        LogConfig(destination=LogDestination.STDOUT, mask_sensitive_data=mask)
    )


def _payment_body(name):
    return {
        "Services": {
            "ServiceList": [{"Name": "x", "Parameters": [{"Name": name, "Value": SECRET}]}]
        }
    }


@pytest.mark.parametrize("name", SENSITIVE_NAMES)
def test_sensitive_name_is_masked_in_request_response_and_context(caplog, name):
    observer = _observer()
    with caplog.at_level("INFO", logger="buckaroo_sdk"):
        observer.log_request("POST", "https://x", {name: SECRET}, _payment_body(name))
        observer.log_request("POST", "https://x", body=json.dumps({name: SECRET}))
        observer.log_response(200, {name: SECRET}, _payment_body(name))
        observer.log_info("message", **{name: SECRET})
        observer.log_payment_operation("pay", "giftcards", details=({name: SECRET},))

    assert len(caplog.records) == 5
    for record in caplog.records:
        assert SECRET not in record.getMessage()
        assert MASKED in record.getMessage()


@pytest.mark.parametrize("name", ORDINARY_NAMES)
def test_ordinary_name_is_not_masked(name):
    assert _observer()._mask_sensitive_data({name: "value"}) == {name: "value"}
    assert _observer()._mask_sensitive_data(_payment_body(name)) == _payment_body(name)


@pytest.mark.parametrize(
    "text",
    [
        "PIN: 1234",
        "PIN 1234",
        "PIN code: 1234",
        "intersolvepin=1234",
        "IntersolvePIN=1234",
        '{"PIN": "1234"}',
        '{"Name": "IntersolvePIN", "Value": "1234"}',
        '{"Name": "IntersolvePIN", "GroupType": "", "GroupID": "", "Value": "1234"}',
        "Parameter(name='IntersolvePIN', value='1234')",
        '{"cardPinValue": "1234"}',
        "PINValue=1234",
        "securitycode=1234",
    ],
)
def test_text_with_pin_is_redacted(text):
    assert _observer()._mask_sensitive_data(text) == "***POTENTIALLY_SENSITIVE***"


@pytest.mark.parametrize(
    "text",
    ["Shipping 5 boxes", "Hairpin 5 pieces", "PayWithSecurityCode", "Pay by PIN at the counter"],
)
def test_ordinary_text_is_kept(text):
    assert _observer()._mask_sensitive_data(text) == text


def test_tuple_is_masked_like_a_list():
    items = [{"password": SECRET}, {"amount": 10}, "ok", ({"PIN": SECRET},)]
    expected = [{"password": MASKED}, {"amount": 10}, "ok", [{"PIN": MASKED}]]

    assert _observer()._mask_sensitive_data(items) == expected
    assert _observer()._mask_sensitive_data(tuple(items)) == expected


@pytest.mark.parametrize("name", ["secret_key", "BUCKAROO_SECRET_KEY", "secretKey", "password"])
def test_config_change_masks_values_of_a_sensitive_setting(caplog, name):
    with caplog.at_level("INFO", logger="buckaroo_sdk"):
        _observer().log_config_change(name, "old-value", "new-value")

    message = caplog.records[0].getMessage()
    assert f"Parameter: {name}" in message
    assert f"Old Value: {MASKED}" in message
    assert f"New Value: {MASKED}" in message


def test_config_change_keeps_values_when_ordinary_or_masking_is_off(caplog):
    with caplog.at_level("INFO", logger="buckaroo_sdk"):
        _observer().log_config_change("timeout", 10, 30)
        _observer(mask=False).log_config_change("secret_key", "old-value", "new-value")

    assert "Old Value: 10\nNew Value: 30" in caplog.records[0].getMessage()
    assert "Old Value: old-value\nNew Value: new-value" in caplog.records[1].getMessage()


@pytest.mark.parametrize("container", [list, tuple])
def test_value_that_cannot_be_masked_is_left_out(caplog, container):
    value = container([{1: "x", "token": SECRET}])
    with caplog.at_level("INFO", logger="buckaroo_sdk"):
        _observer().log_payment_operation("pay", "ideal", details=value)
        _observer().log_config_change("setting", value, "new")

    assert SECRET not in caplog.text
    assert "***BODY_OMITTED***" in caplog.records[0].getMessage()
    assert "Old Value: ***VALUE_OMITTED***\nNew Value: new" in caplog.records[1].getMessage()


class _Settings:
    def __repr__(self):
        return f"Settings(password={SECRET})"


@pytest.mark.parametrize("value", [_Settings(), [_Settings()], {"nested": (_Settings(),)}])
def test_config_change_does_not_print_an_object_with_sensitive_data(caplog, value):
    with caplog.at_level("INFO", logger="buckaroo_sdk"):
        _observer().log_config_change("setting", value, None)

    assert SECRET not in caplog.text
    assert "New Value: None" in caplog.text
