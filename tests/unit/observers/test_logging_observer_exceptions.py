"""Tests for how the logging observer writes exceptions."""

import logging

import pytest

from buckaroo.observers import BuckarooLoggingObserver, LogConfig, LogDestination, LogLevel

SECRET = "S3cr3tValue"


def _log(caplog, exception, mask=True, level=LogLevel.DEBUG):
    observer = BuckarooLoggingObserver(
        LogConfig(level=level, destination=LogDestination.STDOUT, mask_sensitive_data=mask)
    )
    with caplog.at_level(level.value, logger="buckaroo_sdk"):
        observer.log_exception(exception)
    return caplog.records[-1].getMessage()


def _raised(text, cause=None, context=None, suppress=False):
    """An exception that was really raised, so that it has a stack trace."""
    try:
        try:
            if context is not None:
                raise context
        finally:
            if suppress:
                raise ValueError(text) from None
            if cause is not None:
                raise ValueError(text) from cause
            raise ValueError(text)
    except ValueError as error:
        return error


@pytest.mark.parametrize("level", [LogLevel.INFO, LogLevel.DEBUG])
def test_sensitive_text_is_masked(caplog, level):
    message = _log(caplog, _raised(f"login failed, password={SECRET}"), level=level)

    assert SECRET not in message
    assert "Type: ValueError" in message
    assert "Message: ***POTENTIALLY_SENSITIVE***" in message


@pytest.mark.parametrize("link", ["cause", "context"])
def test_sensitive_text_of_an_earlier_exception_is_masked(caplog, link):
    earlier = KeyError(f"iban {SECRET}")

    message = _log(caplog, _raised("order failed", **{link: earlier}))

    assert SECRET not in message
    assert "ValueError: order failed" in message
    assert "Caused by:" in message
    assert "KeyError: ***POTENTIALLY_SENSITIVE***" in message


def test_sensitive_source_line_is_masked_and_its_location_is_not(caplog):
    try:
        raise ValueError({"password": "S3cr3tValue"}.keys())
    except ValueError as error:
        message = _log(caplog, error)

    assert SECRET not in message
    assert "test_logging_observer_exceptions.py" in message
    assert "in test_sensitive_source_line_is_masked_and_its_location_is_not" in message


def test_ordinary_exception_stays_readable(caplog):
    message = _log(caplog, _raised("order 12 was not found", cause=KeyError("order")))

    assert "Message: order 12 was not found" in message
    assert "ValueError: order 12 was not found" in message
    assert "KeyError: 'order'" in message
    assert "raise ValueError(text) from cause" in message
    assert "in _raised" in message


def test_suppressed_exception_is_left_out(caplog):
    message = _log(caplog, _raised("order failed", context=KeyError("first"), suppress=True))

    assert "Caused by:" not in message


def test_exceptions_that_refer_to_each_other_are_logged_once(caplog):
    first, second = ValueError("first"), ValueError("second")
    first.__cause__, second.__cause__ = second, first

    message = _log(caplog, first)

    assert message.count("ValueError: first") == 1
    assert message.count("ValueError: second") == 1


def test_stack_trace_is_of_the_logged_exception(caplog):
    # Logged after the except block, when Python has no current exception any more.
    assert "in _raised" in _log(caplog, _raised("order failed"))


def test_text_is_written_as_is_when_masking_is_off(caplog):
    message = _log(caplog, _raised(f"password={SECRET}"), mask=False)

    assert logging.getLevelName(caplog.records[-1].levelno) == "ERROR"
    assert message.count(SECRET) == 2
