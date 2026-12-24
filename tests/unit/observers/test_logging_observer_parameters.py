"""Tests for how the logging observer writes parameters with a name and a value."""

import json

import pytest

from buckaroo.observers import BuckarooLoggingObserver, LogConfig, LogDestination

KEYS = [("Name", "Value"), ("name", "value"), ("NAME", "VALUE"), ("name", "Value")]


def _logged_body(capsys, body):
    BuckarooLoggingObserver(LogConfig(destination=LogDestination.STDOUT)).log_request(
        "POST", "https://example.com", body=body
    )
    return capsys.readouterr().out


@pytest.mark.parametrize("name_key, value_key", KEYS)
@pytest.mark.parametrize("as_text", [False, True], ids=["dict", "json"])
def test_value_of_a_sensitive_parameter_is_masked(capsys, name_key, value_key, as_text):
    parameter = {name_key: "CustomerIBAN", value_key: "NL00TEST0123456789"}
    body = {"Services": {"ServiceList": [{"Parameters": [parameter]}]}}

    out = _logged_body(capsys, json.dumps(body) if as_text else body)

    assert "NL00TEST0123456789" not in out
    assert "***MASKED***" in out
    assert "CustomerIBAN" in out or "***POTENTIALLY_SENSITIVE***" in out


def test_order_of_the_keys_makes_no_difference(capsys):
    out = _logged_body(capsys, [{"value": "NL00TEST0123456789", "name": "IBAN"}])

    assert "NL00TEST0123456789" not in out


@pytest.mark.parametrize("name_key, value_key", KEYS)
def test_other_parameters_stay_readable(capsys, name_key, value_key):
    out = _logged_body(capsys, [{name_key: "Issuer", value_key: "ABNANL2A"}])

    assert "Issuer" in out
    assert "ABNANL2A" in out


def test_value_without_a_name_stays_readable(capsys):
    assert "ABNANL2A" in _logged_body(capsys, [{"value": "ABNANL2A"}])
