"""The outcome of a builder call is read from the Buckaroo status, not from HTTP."""

import pytest

from tests.support.helpers import Helpers
from tests.support.mock_request import BuckarooMockRequest


def _status_response(code):
    body = Helpers.success_response()
    body["Status"]["Code"] = {"Code": code, "Description": f"Status {code}"}
    body["Status"]["SubCode"] = {"Code": "X001", "Description": f"Detail {code}"}
    return body


@pytest.mark.parametrize("code, paid", [(190, True), (490, False), (690, False), (890, False)])
def test_pay_reports_the_outcome_of_the_payment(buckaroo, mock_strategy, code, paid):
    body = _status_response(code)
    mock_strategy.queue(BuckarooMockRequest.json("POST", "*/json/transaction", body))

    response = buckaroo.payments.create_payment(
        "ideal", Helpers.standard_payload(invoice=f"INV-{code}")
    ).pay()

    assert response.success is True  # the HTTP call returned 200 in every case
    assert response.is_successful() is paid
    assert response.transaction_key == body["Key"]
    assert response.buckaroo_status_code == code
    assert response.buckaroo_status_message == f"Detail {code}"


def test_pay_with_redirect_fills_redirect_url(buckaroo, mock_strategy):
    body = Helpers.pending_redirect_response("ideal")
    mock_strategy.queue(BuckarooMockRequest.json("POST", "*/json/transaction", body))

    response = buckaroo.payments.create_payment(
        "ideal", Helpers.standard_payload(invoice="INV-REDIRECT")
    ).pay()

    assert response.is_successful() is False
    assert response.is_pending() is True
    assert response.buckaroo_status_code == 791
    assert response.transaction_key == body["Key"]
    assert response.redirect_url == body["RequiredAction"]["RedirectURL"]


def test_refund_reports_success(buckaroo, mock_strategy):
    body = Helpers.refund_response("ideal")
    mock_strategy.queue(BuckarooMockRequest.json("POST", "*/json/transaction", body))

    response = buckaroo.payments.create_payment(
        "ideal", Helpers.standard_payload(invoice="INV-REFUND", original_transaction_key="ABC123")
    ).refund()

    assert response.is_successful() is True
    assert response.transaction_key == body["Key"]
