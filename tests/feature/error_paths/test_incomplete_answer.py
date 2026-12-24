"""A request that was received but not fully answered is reported as such.

Both transports run against a real local server that stops answering halfway.
"""

import shutil
import socket
import struct
import threading

import pytest

from buckaroo.config.buckaroo_config import BuckarooConfig
from buckaroo.http.client import BuckarooApiError, BuckarooHttpClient, BuckarooTimeoutError

TRANSPORTS = [
    "requests",
    pytest.param(
        "curl",
        marks=pytest.mark.skipif(shutil.which("curl") is None, reason="curl is not installed"),
    ),
]

HEAD = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
ANSWERS = {
    "closed": b"",
    "reset": None,
    "partial body": HEAD + b'Content-Length: 500\r\n\r\n{"Key":"ABC"}',
    "partial character": HEAD + b'Content-Length: 500\r\n\r\n{"Name":"Ren\xc3',
    "partial chunk": HEAD + b'Transfer-Encoding: chunked\r\n\r\nd\r\n{"Key":"ABC"}\r\n',
}


class _Server:
    """Reads each request completely, sends ``answer`` and closes the connection."""

    def __init__(self, answer, hold=False):
        self.methods = []
        self.answer = answer
        self.hold = hold
        self.released = threading.Event()
        self._socket = socket.create_server(("127.0.0.1", 0))
        self.url = "http://127.0.0.1:%d" % self._socket.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                connection, _ = self._socket.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(connection,), daemon=True).start()

    def _handle(self, connection):
        with connection, connection.makefile("rb") as stream:
            if stream.peek(1)[:1] == b"\x16":  # a TLS handshake, not an HTTP request
                connection.sendall(self.answer)
                return
            self.methods.append(stream.readline().split(b" ")[0].decode("latin-1"))
            length = 0
            for line in iter(stream.readline, b"\r\n"):
                if line.lower().startswith(b"content-length:"):
                    length = int(line.split(b":")[1])
            stream.read(length)
            if self.answer is None:
                linger = struct.pack("ii", 1, 0)
                connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
                return
            connection.sendall(self.answer)
            if self.hold:
                self.released.wait(10)

    def close(self):
        self.released.set()
        self._socket.close()


@pytest.fixture
def serve():
    servers = []

    def start(answer, **kwargs):
        servers.append(_Server(answer, **kwargs))
        return servers[-1]

    yield start
    for server in servers:
        server.close()


def _client(server, transport, timeout=5):
    config = BuckarooConfig(
        custom_endpoint=server.url, retry_attempts=3, retry_delay=0, timeout=timeout
    )
    return BuckarooHttpClient("store", "secret", config, transport)


@pytest.mark.parametrize("transport", TRANSPORTS)
@pytest.mark.parametrize("answer", ANSWERS.values(), ids=ANSWERS)
def test_post_without_a_complete_answer_is_sent_once_and_reported(serve, transport, answer):
    server = serve(answer)

    with pytest.raises(BuckarooTimeoutError, match="may have been processed"):
        _client(server, transport).post("/json/Transaction", {"Invoice": "INV-1"})

    assert server.methods == ["POST"]


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_post_that_times_out_halfway_the_answer_is_sent_once_and_reported(serve, transport):
    server = serve(ANSWERS["partial body"], hold=True)

    with pytest.raises(BuckarooTimeoutError, match="timeout"):
        _client(server, transport, timeout=1).post("/json/Transaction", {"Invoice": "INV-1"})

    assert server.methods == ["POST"]


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_post_is_not_sent_again_when_a_redirect_cannot_be_followed(serve, transport):
    probe = socket.create_server(("127.0.0.1", 0))
    target = "http://127.0.0.1:%d/" % probe.getsockname()[1]
    probe.close()
    server = serve(
        b"HTTP/1.1 302 Found\r\nContent-Length: 0\r\nLocation: " + target.encode() + b"\r\n\r\n"
    )

    with pytest.raises(BuckarooTimeoutError, match="may have been processed"):
        _client(server, transport).post("/json/Transaction", {"Invoice": "INV-1"})

    assert server.methods == ["POST"]


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_failed_tls_handshake_is_not_reported_as_sent(serve, transport):
    server = serve(b"HTTP/1.1 400 Bad Request\r\n\r\n")
    server.url = server.url.replace("http://", "https://")

    with pytest.raises(BuckarooApiError, match="Connection error") as excinfo:
        _client(server, transport).post("/json/Transaction", {"Invoice": "INV-1"})

    assert not isinstance(excinfo.value, BuckarooTimeoutError)


@pytest.mark.parametrize("transport", TRANSPORTS)
@pytest.mark.parametrize(
    "answer",
    [b"HTTP/1.1 403 Forbidden\r\n\r\n", b"HTTP/1.1 200 Connection established\r\n\r\n"],
    ids=["tunnel refused", "tunnel closed"],
)
def test_failure_at_the_proxy_is_not_reported_as_sent(serve, transport, answer, monkeypatch):
    proxy = serve(answer)
    for name in ("NO_PROXY", "no_proxy", "HTTPS_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("https_proxy", proxy.url)
    client = _client(proxy, transport)
    client.config = BuckarooConfig(custom_endpoint="https://gateway.invalid", timeout=5)

    with pytest.raises(BuckarooApiError, match="Connection error") as excinfo:
        client.post("/json/Transaction", {"Invoice": "INV-1"})

    assert not isinstance(excinfo.value, BuckarooTimeoutError)
    assert set(proxy.methods) == {"CONNECT"}


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_earlier_failure_does_not_hide_that_a_request_was_sent(serve, transport):
    not_tls = serve(b"HTTP/1.1 400 Bad Request\r\n\r\n")
    not_tls.url = not_tls.url.replace("http://", "https://")
    server = serve(b"")

    try:
        _client(not_tls, transport).post("/json/Transaction", {"Invoice": "INV-1"})
    except BuckarooApiError:
        with pytest.raises(BuckarooTimeoutError, match="may have been processed"):
            _client(server, transport).post("/json/Transaction", {"Invoice": "INV-1"})

    assert server.methods == ["POST"]


@pytest.mark.parametrize("transport", TRANSPORTS)
@pytest.mark.parametrize("target", ["/again", "nope://elsewhere/"])
def test_redirect_that_cannot_be_followed_is_reported_as_sent(serve, transport, target):
    location = b"Location: " + target.encode() + b"\r\n\r\n"
    server = serve(b"HTTP/1.1 307 Redirect\r\nContent-Length: 0\r\n" + location)

    with pytest.raises(BuckarooTimeoutError, match="may have been processed"):
        _client(server, transport).post("/json/Transaction", {"Invoice": "INV-1"})
