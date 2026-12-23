"""PayPal provider: the real PayPalProvider code runs against a mocked PayPal REST API (respx)."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from app.integrations import set_provider_override
from app.integrations.paypal_provider import PayPalProvider

BASE = "https://api-m.sandbox.paypal.com"
HEADERS = {
    "PAYPAL-AUTH-ALGO": "SHA256withRSA", "PAYPAL-CERT-URL": "https://api-m.sandbox.paypal.com/cert",
    "PAYPAL-TRANSMISSION-ID": "tx-1", "PAYPAL-TRANSMISSION-SIG": "sig", "PAYPAL-TRANSMISSION-TIME": "2026-12-23T10:00:00Z",
}


@pytest.fixture()
def paypal():
    with respx.mock(base_url=BASE, assert_all_called=False) as mock:
        mock.post("/v1/oauth2/token").respond(200, json={"access_token": "A21-test", "expires_in": 32000})
        provider = PayPalProvider("client-id", "client-secret", "WH-123", BASE, http=httpx.Client())
        set_provider_override("paypal", provider)
        yield mock


def _order_created(mock, order_id="5O190127TN364715T"):
    def handler(request):
        body = json.loads(request.content)
        assert request.headers["PayPal-Request-Id"].startswith("order-")
        assert body["intent"] == "CAPTURE"
        unit = body["purchase_units"][0]
        handler.payment_id = unit["custom_id"]
        handler.value = unit["amount"]["value"]
        return httpx.Response(201, json={"id": order_id, "status": "PAYER_ACTION_REQUIRED", "links": [
            {"rel": "self", "href": f"{BASE}/v2/checkout/orders/{order_id}"},
            {"rel": "payer-action", "href": f"https://www.sandbox.paypal.com/checkoutnow?token={order_id}"}]})

    mock.post("/v2/checkout/orders").mock(side_effect=handler)
    return handler


def _capture_response(order_id, payment_id, value, status="COMPLETED", capture_id="3C679366HH908993F", currency="USD"):
    return {"id": order_id, "status": "COMPLETED", "purchase_units": [{"reference_id": payment_id, "payments": {
        "captures": [{"id": capture_id, "status": status, "custom_id": payment_id,
                      "amount": {"currency_code": currency, "value": value}}]}}]}


def test_paypal_order_capture_and_refund(world, paypal):
    pid = world.issue_interview_policy()["id"]
    created = _order_created(paypal)
    r = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "paypal"})
    assert r.status_code == 201, r.text
    payment = r.json()
    assert created.value == "3650.00" and created.payment_id == payment["id"]
    assert payment["checkout_url"].startswith("https://www.sandbox.paypal.com/checkoutnow")

    capture = paypal.post("/v2/checkout/orders/5O190127TN364715T/capture").respond(
        201, json=_capture_response("5O190127TN364715T", payment["id"], "3650.00"))
    r = world.client.post(f"/api/portal/payments/{payment['id']}/confirm", headers=world.maya)
    assert r.json()["status"] == "succeeded" and r.json()["provider_payment_id"] == "3C679366HH908993F"
    assert capture.calls.last.request.headers["PayPal-Request-Id"] == f"capture-{payment['id']}"
    # Confirming again does not capture or credit twice.
    world.client.post(f"/api/portal/payments/{payment['id']}/confirm", headers=world.maya)
    assert capture.call_count == 1
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 0

    refund_route = paypal.post("/v2/payments/captures/3C679366HH908993F/refund").respond(
        201, json={"id": "1JU08902781691411", "status": "COMPLETED", "amount": {"value": "2650.00", "currency_code": "USD"}})
    v = world.broker_policy(pid)["lock_version"]
    r = world.post(f"/api/broker/policies/{pid}/cancellation", world.broker, {
        "cancellation_date": "2026-04-11", "reason": "Business closed", "expected_version": v, "issue_refund": True})
    assert r.status_code == 201, r.text
    refund = r.json()["refunds_issued"][0]
    assert refund["provider"] == "paypal" and refund["status"] == "succeeded" and refund["amount_cents"] == 265_000
    sent = json.loads(refund_route.calls.last.request.content)
    assert sent["amount"] == {"currency_code": "USD", "value": "2650.00"} and sent["custom_id"] == refund["id"]
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 0


def test_paypal_capture_amount_mismatch_rejected(world, paypal):
    pid = world.issue_interview_policy()["id"]
    _order_created(paypal)
    payment = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "paypal"}).json()
    paypal.post("/v2/checkout/orders/5O190127TN364715T/capture").respond(
        201, json=_capture_response("5O190127TN364715T", payment["id"], "1.00"))
    r = world.client.post(f"/api/portal/payments/{payment['id']}/confirm", headers=world.maya)
    assert r.status_code == 422 and r.json()["error"]["code"] == "payment_mismatch"
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 365_000


def test_paypal_declined_and_not_yet_approved(world, paypal):
    pid = world.issue_interview_policy()["id"]
    _order_created(paypal)
    payment = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "paypal"}).json()
    route = paypal.post("/v2/checkout/orders/5O190127TN364715T/capture")
    route.respond(422, json={"name": "UNPROCESSABLE_ENTITY", "details": [{"issue": "ORDER_NOT_APPROVED"}]})
    assert world.client.post(f"/api/portal/payments/{payment['id']}/confirm", headers=world.maya).json()["status"] == "pending"
    route.respond(422, json={"name": "UNPROCESSABLE_ENTITY", "details": [{"issue": "INSTRUMENT_DECLINED"}]})
    r = world.client.post(f"/api/portal/payments/{payment['id']}/confirm", headers=world.maya).json()
    assert r["status"] == "failed" and "INSTRUMENT_DECLINED" in r["failure_reason"]
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 365_000


def _webhook(world, event, verified=True, paypal=None):
    paypal.post("/v1/notifications/verify-webhook-signature").respond(
        200, json={"verification_status": "SUCCESS" if verified else "FAILURE"})
    return world.client.post("/api/webhooks/paypal", content=json.dumps(event).encode(),
                             headers={**HEADERS, "Content-Type": "application/json"})


def test_paypal_webhook_verification_and_dedup(world, paypal):
    pid = world.issue_interview_policy()["id"]
    _order_created(paypal)
    payment = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "paypal"}).json()
    event = {"id": "WH-EVT-1", "event_type": "PAYMENT.CAPTURE.COMPLETED", "resource": {
        "id": "3C679366HH908993F", "status": "COMPLETED", "custom_id": payment["id"],
        "amount": {"currency_code": "USD", "value": "3650.00"},
        "supplementary_data": {"related_ids": {"order_id": "5O190127TN364715T"}}}}
    assert _webhook(world, event, verified=False, paypal=paypal).status_code == 400
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 365_000
    r = _webhook(world, event, paypal=paypal)
    assert r.status_code == 200 and r.json()["status"] == "processed"
    assert _webhook(world, event, paypal=paypal).json()["status"] == "duplicate"
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 0
    # Missing transmission headers -> rejected before calling PayPal.
    r = world.client.post("/api/webhooks/paypal", content=json.dumps(event).encode())
    assert r.status_code == 400


def test_paypal_order_approved_webhook_captures_server_side(world, paypal):
    """Customer approved on PayPal but closed the browser: the webhook triggers the capture."""
    pid = world.issue_interview_policy()["id"]
    _order_created(paypal)
    payment = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "paypal"}).json()
    paypal.post("/v2/checkout/orders/5O190127TN364715T/capture").respond(
        201, json=_capture_response("5O190127TN364715T", payment["id"], "3650.00"))
    event = {"id": "WH-EVT-2", "event_type": "CHECKOUT.ORDER.APPROVED", "resource": {"id": "5O190127TN364715T"}}
    r = _webhook(world, event, paypal=paypal)
    assert r.json()["outcome"] == "succeeded", r.text
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 0


def test_paypal_unavailable_does_not_take_money_or_leave_slot_locked(world, paypal):
    pid = world.issue_interview_policy()["id"]
    paypal.post("/v2/checkout/orders").respond(503)
    r = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "paypal"})
    assert r.status_code == 502
    # The failed attempt does not block a new payment.
    payments = world.get("/api/portal/payments", world.maya).json()["payments"]
    assert payments[0]["status"] == "failed"
    assert world.pay_simulated(pid)["status"] == "succeeded"


def test_broker_can_check_pending_payment_status_with_provider(world, paypal):
    """A customer approved in PayPal but never came back (closed the tab). Without a webhook the
    payment would stay pending; the broker's "Check status" asks PayPal and settles it server-side."""
    pid = world.issue_interview_policy()["id"]
    _order_created(paypal)
    payment = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "paypal"}).json()
    route = paypal.post("/v2/checkout/orders/5O190127TN364715T/capture")

    # Not approved yet: stays pending, balance unchanged.
    route.respond(422, json={"name": "UNPROCESSABLE_ENTITY", "details": [{"issue": "ORDER_NOT_APPROVED"}]})
    r = world.client.post(f"/api/broker/payments/{payment['id']}/refresh", headers=world.broker)
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 365_000

    # Approved: the broker's check captures it once; repeating does nothing.
    route.respond(201, json=_capture_response("5O190127TN364715T", payment["id"], "3650.00"))
    r = world.client.post(f"/api/broker/payments/{payment['id']}/refresh", headers=world.broker)
    assert r.json()["status"] == "succeeded"
    world.client.post(f"/api/broker/payments/{payment['id']}/refresh", headers=world.broker)
    assert route.call_count == 2  # one "not approved" + one successful capture
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 0
    # The customer sees the same status.
    got = world.client.get(f"/api/portal/payments/{payment['id']}", headers=world.maya).json()
    assert got["status"] == "succeeded"
    # A policyholder cannot use the broker endpoint.
    assert world.client.post(f"/api/broker/payments/{payment['id']}/refresh", headers=world.maya).status_code == 403
