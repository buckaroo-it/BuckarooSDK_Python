"""Outcome of gift card payments that pay a part, the remainder or the full amount."""

import json

import pytest

from buckaroo.http.client import BuckarooResponse
from buckaroo.http.strategies import HttpResponse
from buckaroo.models.payment_response import PaymentResponse
from tests.support.helpers import Helpers
from tests.support.mock_request import BuckarooMockRequest

PAY_REMAINDER = {
    "RedirectURL": "https://testcheckout.buckaroo.nl/html/redirect.ashx?r=ABC",
    "RequestedInformation": None,
    "PayRemainderDetails": {
        "RemainderAmount": 9.0,
        "Currency": "EUR",
        "GroupTransaction": "GROUP1",
    },
    "Name": "PayRemainder",
    "TypeDeprecated": 0,
}


def _body(sub_code, action=None, code=190, amount=1.0):
    """Answer in the shape the Buckaroo test environment returns."""
    body = Helpers.success_response()
    body["Status"] = {
        "Code": {"Code": code, "Description": "Status"},
        "SubCode": sub_code and {"Code": sub_code, "Description": "Detail"},
        "DateTime": "2026-12-23T19:29:25",
    }
    body["RequiredAction"] = action
    body["AmountDebit"] = amount
    return body


# (body, paid in full, partially paid)
CASES = {
    "part paid": (_body("S003", PAY_REMAINDER), False, True),
    "part paid, status request": (_body("S003"), False, True),
    "part paid, action name only": (_body(None, {"Name": "PayRemainder"}), False, True),
    "part paid, details only": (
        _body("S001", {"PayRemainderDetails": {"RemainderAmount": 9.0}}),
        False,
        True,
    ),
    "remainder paid": (_body("S004", amount=9.0), True, False),
    "fully paid": (_body("S001", amount=10.0), True, False),
    "group transaction": (_body(None, amount=10.0), True, False),
    "redirect on a paid answer": (_body("S001", {"Name": "Redirect"}), True, False),
    "not paid": (_body("S003", PAY_REMAINDER, code=790), False, False),
}


@pytest.fixture(params=CASES.values(), ids=CASES.keys())
def case(request):
    return request.param


def test_payment_response_outcome(buckaroo, mock_strategy, case):
    body, paid, partial = case
    mock_strategy.queue(BuckarooMockRequest.json("POST", "*/json/transaction", body))

    response = buckaroo.payments.create_payment(
        "ideal", Helpers.standard_payload(invoice="INV-PART")
    ).pay()

    assert response.is_successful() is paid
    assert response.is_successful_payment is paid
    assert response.is_partially_paid() is partial


def test_http_response_outcome(case):
    body, paid, partial = case
    response = BuckarooResponse(HttpResponse(200, {}, json.dumps(body), True))

    assert response.is_successful_payment() is paid
    assert response.is_partially_paid() is partial


def test_push_message_recognises_a_partial_payment(case):
    body, _, partial = case

    assert PaymentResponse({"data": body}).is_partially_paid() is partial


def test_partial_payment_exposes_what_is_still_open():
    response = PaymentResponse(
        {"status_code": 200, "success": True, "data": _body("S003", PAY_REMAINDER)}
    )

    assert response.amount_debit == 1.0
    assert response.requires_action() is True
    assert response.get_redirect_url() == PAY_REMAINDER["RedirectURL"]
    assert response.required_action.pay_remainder_details["RemainderAmount"] == 9.0


@pytest.mark.parametrize("data", [None, [], "text", {}, {"Status": 190}, {"Status": {}}])
def test_answer_without_a_usable_status_is_neither_paid_nor_partial(data):
    response = BuckarooResponse(HttpResponse(200, {}, json.dumps(data), True))

    assert response.is_successful_payment() is False
    assert response.is_partially_paid() is False


def test_failed_http_call_is_not_a_partial_payment():
    body = _body("S003", PAY_REMAINDER)

    assert (
        BuckarooResponse(HttpResponse(500, {}, json.dumps(body), False)).is_partially_paid()
        is False
    )
    assert (
        PaymentResponse({"status_code": 500, "success": False, "data": body}).is_partially_paid()
        is False
    )
