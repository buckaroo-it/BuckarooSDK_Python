"""A POST that may have reached the gateway is never sent again.

These tests run both transports against a real local HTTP server, so they
cover the retry behaviour of ``requests``/``urllib3`` and of ``curl`` itself
instead of a mock of it.
"""

import json
import shutil
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from buckaroo.app import Buckaroo, BuckarooConfig
from buckaroo.config.buckaroo_config import BuckarooConfig as TransportConfig
from buckaroo.http.client import BuckarooApiError, BuckarooHttpClient, BuckarooTimeoutError
from tests.support.helpers import Helpers

TRANSPORTS = [
    "requests",
    pytest.param(
        "curl",
        marks=pytest.mark.skipif(shutil.which("curl") is None, reason="curl is not installed"),
    ),
]


class _Gateway:
    """Local stand-in for the gateway that records every request it receives."""

    def __init__(self):
        self.requests = []
        self.statuses = []  # per-request HTTP status, 200 once exhausted
        self.delay = 0.0
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length).decode("utf-8") if length else ""
                position = len(gateway.requests)
                gateway.requests.append(
                    {
                        "method": self.command,
                        "path": self.path,
                        "body": body,
                        "authorization": self.headers.get("Authorization"),
                    }
                )
                if gateway.delay:
                    time.sleep(gateway.delay)
                status = gateway.statuses[position] if position < len(gateway.statuses) else 200
                payload = json.dumps(Helpers.success_response()).encode("utf-8")
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                except OSError:
                    pass  # the client gave up waiting

            do_GET = _handle
            do_POST = _handle

            def log_message(self, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def gateway():
    server = _Gateway()
    yield server
    server.close()


def _app(endpoint, transport, **overrides):
    app = Buckaroo(
        BuckarooConfig(
            store_key="test_store_key",
            secret_key="test_secret_key",
            mode="test",
            enable_logging=False,
        )
    )
    settings = dict(custom_endpoint=endpoint, retry_attempts=3, retry_delay=0, timeout=5)
    settings.update(overrides)
    app.client.http_client = BuckarooHttpClient(
        "test_store_key", "test_secret_key", TransportConfig(**settings), transport
    )
    assert app.client.http_client.http_strategy.get_name() == transport
    return app


def _refund(app):
    return app.payments.create_payment(
        "ideal",
        Helpers.standard_payload(invoice="INV-REFUND", original_transaction_key="ABC123"),
    ).refund()


@pytest.mark.parametrize("transport", TRANSPORTS)
@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_refund_is_sent_once_when_the_gateway_answers_with_an_error(gateway, transport, status):
    gateway.statuses = [status]  # the next request would get a 200

    with pytest.raises(BuckarooApiError) as exc_info:
        _refund(_app(gateway.url, transport))

    assert exc_info.value.status_code == status
    assert [r["method"] for r in gateway.requests] == ["POST"]


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_refund_is_sent_once_when_the_gateway_does_not_answer_in_time(gateway, transport):
    gateway.delay = 2.5

    with pytest.raises(BuckarooTimeoutError):
        _refund(_app(gateway.url, transport, timeout=1))

    time.sleep(0.2)
    assert [r["method"] for r in gateway.requests] == ["POST"]


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_post_is_retried_when_no_connection_could_be_made(transport, monkeypatch):
    # Reserve a port, then free it: connecting to it is refused, nothing is sent.
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    endpoint = "http://127.0.0.1:%d" % probe.getsockname()[1]
    probe.close()
    app = _app(endpoint, transport)

    attempts = []
    if transport == "curl":
        import subprocess

        real_run = subprocess.run

        def counting_run(*args, **kwargs):
            attempts.append(1)
            return real_run(*args, **kwargs)

        monkeypatch.setattr(subprocess, "run", counting_run)
    else:
        from urllib3.connection import HTTPConnection

        real_connect = HTTPConnection.connect

        def counting_connect(self):
            attempts.append(1)
            return real_connect(self)

        monkeypatch.setattr(HTTPConnection, "connect", counting_connect)

    with pytest.raises(BuckarooApiError) as exc_info:
        _refund(app)

    assert not isinstance(exc_info.value, BuckarooTimeoutError)
    assert len(attempts) > 1


def test_get_is_still_retried_after_an_error_answer(gateway):
    gateway.statuses = [503]

    response = _app(gateway.url, "requests").client.http_client.get("/json/Transaction/Status/K")

    assert response.status_code == 200
    assert [r["method"] for r in gateway.requests] == ["GET", "GET"]


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_get_is_still_retried_after_a_timeout(gateway, transport):
    gateway.delay = 2.5

    with pytest.raises(BuckarooTimeoutError):
        _app(gateway.url, transport, timeout=1, retry_attempts=2).client.http_client.get(
            "/json/Transaction/Status/K"
        )

    time.sleep(0.2)
    assert len(gateway.requests) > 1
    assert {r["method"] for r in gateway.requests} == {"GET"}
