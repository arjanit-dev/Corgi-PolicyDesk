"""Payment state machine via Stripe webhooks (real signature verification, faked network)."""

from __future__ import annotations

import threading
import uuid

from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.models import LedgerEntry, Payment, WebhookEvent
from tests.conftest import post_stripe_webhook, stripe_event


def _start_stripe_payment(world, pid, amount=None):
    body = {"policy_id": pid, "provider": "stripe"}
    if amount:
        body["amount_cents"] = amount
    r = world.post("/api/portal/payments", world.maya, body)
    assert r.status_code == 201, r.text
    return r.json()


def _balance(world, pid):
    return world.broker_policy(pid)["financials"]["balance_cents"]


def _payment_entries(pid):
    with SessionLocal() as s:
        return s.execute(select(func.count()).select_from(LedgerEntry).where(
            LedgerEntry.policy_id == uuid.UUID(pid), LedgerEntry.entry_type == "payment")).scalar_one()


def test_successful_payment_via_signed_webhook(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = _start_stripe_payment(world, pid)
    assert payment["status"] == "pending" and payment["checkout_url"].startswith("https://checkout.stripe.test/")
    # Pending payment does not reduce the balance.
    assert _balance(world, pid) == 365_000

    session = fake_stripe.complete(payment["provider_order_id"])
    r = post_stripe_webhook(world.client, stripe_event("checkout.session.completed", session))
    assert r.status_code == 200 and r.json()["status"] == "processed", r.text
    assert _balance(world, pid) == 0
    p = world.get(f"/api/portal/payments/{payment['id']}", world.maya).json()
    assert p["status"] == "succeeded" and p["provider_payment_id"].startswith("pi_test_")


def test_duplicate_webhook_delivery_is_processed_once(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = _start_stripe_payment(world, pid)
    event = stripe_event("checkout.session.completed", fake_stripe.complete(payment["provider_order_id"]))
    first = post_stripe_webhook(world.client, event)
    second = post_stripe_webhook(world.client, event)
    assert first.json()["status"] == "processed"
    assert second.json()["status"] == "duplicate"
    # A *different* event for the same payment (e.g. async_payment_succeeded) is also harmless.
    third = post_stripe_webhook(world.client, stripe_event("checkout.session.async_payment_succeeded",
                                                           fake_stripe.sessions[payment["provider_order_id"]]))
    assert third.json()["outcome"] == "duplicate"
    assert _payment_entries(pid) == 1
    assert _balance(world, pid) == 0
    with SessionLocal() as s:
        assert s.execute(select(func.count()).select_from(WebhookEvent)).scalar_one() == 2


def test_concurrent_duplicate_webhooks(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = _start_stripe_payment(world, pid)
    event = stripe_event("checkout.session.completed", fake_stripe.complete(payment["provider_order_id"]))
    results = []

    def deliver():
        results.append(post_stripe_webhook(world.client, event).json()["status"])

    threads = [threading.Thread(target=deliver) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("processed") == 1, results
    assert _payment_entries(pid) == 1


def test_invalid_webhook_signature_is_rejected(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = _start_stripe_payment(world, pid)
    event = stripe_event("checkout.session.completed", fake_stripe.complete(payment["provider_order_id"]))
    r = post_stripe_webhook(world.client, event, secret="whsec_attacker")
    assert r.status_code == 400
    r = world.client.post("/api/webhooks/stripe", content=b"{}", headers={"Content-Type": "application/json"})
    assert r.status_code == 400
    assert _balance(world, pid) == 365_000
    with SessionLocal() as s:
        assert s.execute(select(func.count()).select_from(WebhookEvent)).scalar_one() == 0


def test_out_of_order_events_cannot_undo_success(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = _start_stripe_payment(world, pid)
    session = fake_stripe.complete(payment["provider_order_id"])
    assert post_stripe_webhook(world.client, stripe_event("checkout.session.completed", session)).status_code == 200
    # Late "expired" / "async failed" events arrive afterwards.
    expired = {**session, "status": "expired"}
    r1 = post_stripe_webhook(world.client, stripe_event("checkout.session.expired", expired))
    r2 = post_stripe_webhook(world.client, stripe_event("checkout.session.async_payment_failed", session))
    assert r1.json()["outcome"] == "ignored_stale" and r2.json()["outcome"] == "ignored_stale"
    p = world.get(f"/api/portal/payments/{payment['id']}", world.maya).json()
    assert p["status"] == "succeeded"
    assert _balance(world, pid) == 0


def test_success_after_expiry_is_still_recorded(world, fake_stripe):
    """Money that really moved is always recorded, even if an expiry was processed first."""
    pid = world.issue_interview_policy()["id"]
    payment = _start_stripe_payment(world, pid)
    session = fake_stripe.sessions[payment["provider_order_id"]]
    post_stripe_webhook(world.client, stripe_event("checkout.session.expired", {**session, "status": "expired"}))
    assert world.get(f"/api/portal/payments/{payment['id']}", world.maya).json()["status"] == "canceled"
    post_stripe_webhook(world.client, stripe_event("checkout.session.completed", fake_stripe.complete(session["id"])))
    assert world.get(f"/api/portal/payments/{payment['id']}", world.maya).json()["status"] == "succeeded"
    assert _balance(world, pid) == 0


def test_failed_payment_does_not_change_balance(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = _start_stripe_payment(world, pid)
    pi = {"id": "pi_test_declined", "object": "payment_intent", "amount": 365_000, "currency": "usd",
          "metadata": {"payment_id": payment["id"]}, "last_payment_error": {"message": "Your card was declined."}}
    r = post_stripe_webhook(world.client, stripe_event("payment_intent.payment_failed", pi))
    assert r.json()["outcome"] == "pending"  # checkout still open; customer may retry
    # Customer gives up and returns via cancel_url -> session expired -> payment failed.
    r = world.client.post(f"/api/portal/payments/{payment['id']}/cancel", headers=world.maya)
    assert r.json()["status"] == "failed" and "declined" in r.json()["failure_reason"]
    assert _balance(world, pid) == 365_000
    # A new payment can now be started.
    assert _start_stripe_payment(world, pid)["status"] == "pending"


def test_amount_or_currency_mismatch_is_not_credited(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = _start_stripe_payment(world, pid)
    session = fake_stripe.complete(payment["provider_order_id"])
    r = post_stripe_webhook(world.client, stripe_event("checkout.session.completed", {**session, "amount_total": 100}))
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    r = post_stripe_webhook(world.client, stripe_event("checkout.session.completed", {**session, "currency": "eur"}))
    assert r.json()["status"] == "rejected"
    assert _balance(world, pid) == 365_000
    p = world.get(f"/api/portal/payments/{payment['id']}", world.maya).json()
    assert p["status"] == "pending" and "Manual review" in p["failure_reason"]


def test_webhook_for_another_payment_reference_is_rejected(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = _start_stripe_payment(world, pid)
    session = fake_stripe.complete(payment["provider_order_id"])
    forged = {**session, "metadata": {"payment_id": str(uuid.uuid4())}, "client_reference_id": None}
    r = post_stripe_webhook(world.client, stripe_event("checkout.session.completed", forged))
    assert r.json()["status"] == "rejected"  # session id belongs to our payment, reference does not
    assert _balance(world, pid) == 365_000


def test_redirect_alone_never_marks_paid(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = _start_stripe_payment(world, pid)
    # Customer lands on the success URL but Stripe says the session is still unpaid.
    r = world.client.post(f"/api/portal/payments/{payment['id']}/confirm", headers=world.maya)
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert _balance(world, pid) == 365_000
    # Once Stripe reports it paid, the server-side confirmation records it.
    fake_stripe.complete(payment["provider_order_id"])
    r = world.client.post(f"/api/portal/payments/{payment['id']}/confirm", headers=world.maya)
    assert r.json()["status"] == "succeeded"
    assert _balance(world, pid) == 0


def test_partial_payment_and_amount_limits(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    for bad in (365_001, 10):  # above balance; below Stripe minimum
        r = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "stripe", "amount_cents": bad})
        assert r.status_code == 422, bad
    payment = _start_stripe_payment(world, pid, amount=100_000)
    post_stripe_webhook(world.client, stripe_event("checkout.session.completed",
                                                   fake_stripe.complete(payment["provider_order_id"])))
    assert _balance(world, pid) == 265_000


def test_one_payment_in_flight_per_policy_and_idempotency(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    key = uuid.uuid4().hex
    first = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "stripe"}, key=key)
    again = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "stripe"}, key=key)
    assert first.json()["id"] == again.json()["id"]  # same key -> same payment
    other = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "simulated"})
    assert other.status_code == 409 and other.json()["error"]["code"] == "payment_in_progress"


def test_concurrent_payment_requests_create_one_payment(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    codes = []

    def attempt():
        r = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "stripe"})
        codes.append(r.status_code)

    threads = [threading.Thread(target=attempt) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert codes.count(201) == 1, codes
    assert codes.count(409) == 5, codes
    with SessionLocal() as s:
        assert s.execute(select(func.count()).select_from(Payment)).scalar_one() == 1


def test_overpayment_becomes_credit(world, fake_stripe):
    """Customer starts paying $14, broker then reverses the correction: the payment still
    settles in full and leaves a refundable credit."""
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid)
    cyber = world.coverage(world.add_cyber(pid), "cyber_liability")
    world.pay_simulated(pid)
    v = world.broker_policy(pid)["lock_version"]
    world.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections", world.broker,
               {"effective_date": "2026-09-16", "reason": "earlier start", "expected_version": v,
                "acknowledged_no_known_losses": True})
    payment = _start_stripe_payment(world, pid)  # $14 checkout opened
    v = world.broker_policy(pid)["lock_version"]
    world.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections", world.broker,
               {"effective_date": "2026-09-23", "reason": "back to original", "expected_version": v})
    post_stripe_webhook(world.client, stripe_event("checkout.session.completed",
                                                   fake_stripe.complete(payment["provider_order_id"])))
    fin = world.broker_policy(pid)["financials"]
    assert fin["balance_cents"] == -1_400 and fin["credit_cents"] == 1_400
    # Refund goes back through Stripe for the Stripe payment.
    r = world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"reason": "overpayment"})
    assert r.status_code == 201
    assert r.json()[0]["provider"] == "stripe" and r.json()[0]["status"] == "succeeded"
    assert fake_stripe.refunds[0]["pi"].startswith("pi_test_")
    assert _balance(world, pid) == 0


def test_pending_stripe_refund_settles_via_webhook_once(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = _start_stripe_payment(world, pid)
    post_stripe_webhook(world.client, stripe_event("checkout.session.completed",
                                                   fake_stripe.complete(payment["provider_order_id"])))
    v = world.broker_policy(pid)["lock_version"]
    fake_stripe.refund_status = "pending"
    world.post(f"/api/broker/policies/{pid}/cancellation", world.broker, {
        "cancellation_date": "2026-04-11", "reason": "closing", "expected_version": v, "issue_refund": True})
    detail = world.broker_policy(pid)
    refund = detail["refunds"][0]
    assert refund["status"] == "pending" and refund["amount_cents"] == 265_000
    assert detail["financials"]["balance_cents"] == -265_000  # pending refund not yet on the ledger
    # Duplicate refund attempt while pending is blocked.
    r = world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"reason": "double click"})
    assert r.status_code == 422
    stripe_refund = {"id": refund["provider_refund_id"], "object": "refund", "status": "succeeded",
                     "amount": 265_000, "currency": "usd", "metadata": {"refund_id": refund["id"]}}
    event = stripe_event("refund.updated", stripe_refund)
    assert post_stripe_webhook(world.client, event).json()["outcome"] == "succeeded"
    assert post_stripe_webhook(world.client, event).json()["status"] == "duplicate"
    late_created = stripe_event("refund.created", {**stripe_refund, "status": "pending"})
    assert post_stripe_webhook(world.client, late_created).json()["outcome"] == "ignored_stale"
    assert _balance(world, pid) == 0
