"""The culture value is sent as one request header, or the request is refused."""

import shutil
import subprocess
from unittest.mock import patch

import pytest
import requests

from buckaroo.config.buckaroo_config import BuckarooConfig
from buckaroo.builders.payments.ideal_builder import IdealBuilder
from buckaroo.http.client import BuckarooApiError, BuckarooHttpClient
from buckaroo.http.strategies.curl_strategy import CurlStrategy
from buckaroo.http.strategies.requests_strategy import RequestsStrategy
from tests.support.helpers import Helpers
from tests.support.recording_mock import wire_recording_http
from tests.support.mock_request import BuckarooMockRequest

LINE_BREAKS = [
    "nl-NL\nX-Other: 1",
    "nl-NL\r\nX-Other: 1",
    "nl-NL\rX-Other: 1",
    "nl-NL\n",
    "\nnl-NL",
]


class _Client:
    def __init__(self, strategy):
        self.http_client = BuckarooHttpClient(
            "store", "secret", BuckarooConfig(), http_strategy=strategy
        )


def _pay(client, culture):
    payload = Helpers.standard_payload(invoice="INV-CULTURE", culture=culture)
    return IdealBuilder(client).from_dict(payload).pay()


@pytest.mark.parametrize(
    "strategy",
    [
        pytest.param(
            "curl",
            marks=pytest.mark.skipif(shutil.which("curl") is None, reason="curl is not installed"),
        ),
        "requests",
    ],
)
@pytest.mark.parametrize("culture", LINE_BREAKS)
def test_culture_with_line_break_is_refused_before_sending(strategy, culture):
    with patch.object(subprocess, "run") as run, patch.object(
        requests.Session, "request"
    ) as request:
        with pytest.raises(BuckarooApiError, match="'Culture' cannot contain a line break"):
            _pay(_Client(strategy), culture)

    run.assert_not_called()
    request.assert_not_called()


@pytest.mark.parametrize("culture", ["nl-NL", "en-US", "de", "zh-Hans-CN"])
def test_valid_culture_is_sent_as_header(culture):
    mock, client = wire_recording_http()
    mock.queue(BuckarooMockRequest.json("POST", "*/json/transaction", Helpers.success_response()))

    _pay(client, culture)

    assert mock.calls[0]["headers"]["Culture"] == culture


@pytest.mark.parametrize("strategy_class", [CurlStrategy, RequestsStrategy])
@pytest.mark.parametrize("source", ["default", "call"])
@pytest.mark.parametrize("header", [{"X-Test": "a\nb"}, {"X-Test\nX-Other": "a"}])
def test_strategy_refuses_line_break_in_any_header(strategy_class, source, header):
    strategy = strategy_class()
    strategy.configure(default_headers=header if source == "default" else {})

    with patch.object(subprocess, "run") as run, patch.object(
        requests.Session, "request"
    ) as request:
        with pytest.raises(ValueError, match="cannot contain a line break"):
            strategy.request(
                "POST", "https://example.invalid", headers=header if source == "call" else {}
            )

    run.assert_not_called()
    request.assert_not_called()
