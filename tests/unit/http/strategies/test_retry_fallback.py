"""Tests for the retry count that is used with older urllib3 versions."""

import pytest
from urllib3.exceptions import (
    ConnectTimeoutError,
    NewConnectionError,
    ProtocolError,
    ProxyError,
    ReadTimeoutError,
    SSLError,
)

from buckaroo.http.strategies.requests_strategy import _FallbackRetry


@pytest.mark.parametrize(
    "error",
    [
        SSLError("bad record"),
        ProtocolError("Connection aborted."),
        ReadTimeoutError(None, "/", "Read timed out."),
        ProxyError("proxy", ConnectionResetError(104, "reset")),
    ],
    ids=["tls", "closed", "read-timeout", "proxy"],
)
def test_fallback_does_not_send_a_post_again(error):
    retry = _FallbackRetry(3)

    with pytest.raises(type(error)):
        retry.increment("POST", "/", error=error)


@pytest.mark.parametrize(
    "error",
    [
        NewConnectionError(None, "refused"),
        ConnectTimeoutError("slow"),
        ProxyError("proxy", NewConnectionError(None, "refused")),
    ],
    ids=["refused", "connect-timeout", "proxy-refused"],
)
def test_fallback_retries_a_post_that_could_not_connect(error):
    retry = _FallbackRetry(3).increment("POST", "/", error=error)

    assert isinstance(retry, _FallbackRetry)
    assert retry.total == 2


def test_fallback_retries_a_get():
    retry = _FallbackRetry(3).increment("GET", "/", error=SSLError("bad record"))

    assert retry.total == 2
