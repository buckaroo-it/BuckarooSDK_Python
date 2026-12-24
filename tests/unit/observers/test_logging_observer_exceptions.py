"""Tests for how the logging observer writes exceptions."""

import logging
import sys
import time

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
    assert "Message: login failed, password= ***MASKED***" in message


@pytest.mark.parametrize("link", ["cause", "context"])
def test_sensitive_text_of_an_earlier_exception_is_masked(caplog, link):
    earlier = KeyError(f"iban {SECRET}")

    message = _log(caplog, _raised("order failed", **{link: earlier}))

    assert SECRET not in message
    assert "ValueError: order failed" in message
    assert "Caused by:" in message
    assert "***MASKED***" in message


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


@pytest.mark.parametrize(
    "text",
    [
        "Required parameter 'customeriban' is missing for SepaDirectDebit Pay action",
        "Parameter 'foo' is not allowed for Multibanco Pay action",
        "Parameter 'encryptedCardData' must be of type str, got int",
        "Hosted Fields token request failed (status 401): invalid_client",
        "Hosted Fields token response was empty",
        "Authentication failed - check your store key and secret key",
        "Authorization key is required for captures (provide as parameter or in payload)",
        "The company name: Example B.V. is too long",
        "Buckaroo API returned status 500",
        "Transaction 4E8BD922192746C3918BF4077CXXXXXX was not found",
        "Request timeout after 30 seconds",
    ],
)
def test_text_without_a_sensitive_value_stays_readable(caplog, text):
    message = _log(caplog, _raised(text))

    assert message.count(text) == 2
    assert "***" not in message


@pytest.mark.parametrize(
    "text, secret",
    [
        ("password=two words!", "words"),
        ("password: 'a, b'; order 12", "b'"),
        ('{"password": "abc", "order": 1}', "abc"),
        ("{'cvc': 123}", "123"),
        ("data['cvc'] = 123", "123"),
        ("password:\n  abcdef", "abcdef"),
        ("secret key: abcdef", "abcdef"),
        ("https://example.com/?token=abcdef&x=1", "abcdef"),
        ("Authorization: hmac store:sign:nonce:time", "sign"),
        ("sent hmac store:sign:nonce:time", "sign"),
        ("cvc 123 refused", "123"),
        ("password is 'abcdef'", "abcdef"),
        ("card pin 1234 refused", "1234"),
        ("{'Name': 'CustomerIBAN', 'Value': 'abcdef'}", "abcdef"),
        ('{"value": "abcdef", "name": "CustomerIBAN"}', "abcdef"),
        ("account NL91 ABNA 0417 1643 00 is blocked", "0417"),
        ("account nl91abna0417164300 is blocked", "0417"),
        ("card 4111 1111 1111 1111 refused", "1111"),
        ("card 4111111111111111.", "4111"),
        ("proxy http://user:abcdef@proxy.example.com refused", "abcdef"),
    ],
)
def test_sensitive_value_in_a_text_is_masked(caplog, text, secret):
    message = _log(caplog, ValueError(text))

    assert secret not in message
    assert "***MASKED***" in message


def test_text_around_a_value_stays_readable(caplog):
    message = _log(caplog, ValueError("cvc 123 refused for order A-7"))

    assert "cvc ***MASKED*** refused for order A-7" in message


def test_exception_without_a_readable_text_is_logged(caplog):
    class Unreadable(Exception):
        def __str__(self):
            raise RuntimeError("no text")

    message = _log(caplog, _raised("order failed", cause=Unreadable()))

    assert "ValueError: order failed" in message
    assert "Unreadable: <no readable text>" in message
    assert "Message: <no readable text>" in _log(caplog, Unreadable())


@pytest.mark.skipif(sys.version_info < (3, 11), reason="needs Python 3.11")
def test_notes_and_grouped_exceptions_are_included(caplog):
    inner = ValueError("first order failed")
    inner.add_note(f"password={SECRET}")
    group = ExceptionGroup("two orders failed", [inner, KeyError("second")])  # noqa: F821
    group.add_note("run 7")

    message = _log(caplog, group)

    assert SECRET not in message
    for text in ("two orders failed", "run 7", "first order failed", "KeyError: 'second'"):
        assert text in message


def test_long_text_is_masked_quickly(caplog):
    started = time.monotonic()

    _log(caplog, ValueError("pin" * 50000 + " 4" * 50000))

    assert time.monotonic() - started < 5
