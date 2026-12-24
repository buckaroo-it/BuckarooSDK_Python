"""BUCKAROO_LOG_MASK_SENSITIVE turns masking off only with a clear "off" value."""

import pytest

from buckaroo.app import BuckarooConfig
from buckaroo.observers import create_logger_from_env


def _from_app():
    return BuckarooConfig.from_env().mask_sensitive_data


def _from_logger():
    return create_logger_from_env().config.mask_sensitive_data


@pytest.fixture(params=[_from_app, _from_logger], ids=["app", "logger"])
def read_setting(request, monkeypatch):
    monkeypatch.setenv("BUCKAROO_LOG_DESTINATION", "stdout")
    return request.param


@pytest.mark.parametrize("value", ["false", "False", "FALSE", " false ", "0", "no", "No", "off"])
def test_off_value_turns_masking_off(read_setting, monkeypatch, value):
    monkeypatch.setenv("BUCKAROO_LOG_MASK_SENSITIVE", value)

    assert read_setting() is False


@pytest.mark.parametrize("value", ["true", "TRUE", "true ", "1", "yes", "on", "", " ", "flase"])
def test_any_other_value_keeps_masking_on(read_setting, monkeypatch, value):
    monkeypatch.setenv("BUCKAROO_LOG_MASK_SENSITIVE", value)

    assert read_setting() is True


def test_masking_is_on_without_the_setting(read_setting, monkeypatch):
    monkeypatch.delenv("BUCKAROO_LOG_MASK_SENSITIVE", raising=False)

    assert read_setting() is True
