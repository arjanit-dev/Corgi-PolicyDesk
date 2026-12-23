"""Reconciliation (levels 1–3), the integration log, and financial invariants over random
sequences of corrections, payments, cancellations and refunds."""

from __future__ import annotations

import json
import random
import threading
import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import select, text

from app.core.db import SessionLocal
from app.models import IntegrationEvent, LedgerEntry, Payment

from .conftest import post_stripe_webhook, stripe_event


def _rec(world, pid: str) -> dict:
    r = world.get(f"/api/broker/policies/{pid}/reconciliation", world.broker)
    assert r.status_code == 200, r.text
    return r.json()


def _bad(rec: dict) -> list[dict]:
    return [c for lvl in rec["levels"][:2] for c in lvl["checks"] if c["status"] != "reconciled"]


def _stripe_paid(world, fake_stripe, pid: str, amount: int | None = None) -> dict:
    body = {"policy_id": pid, "provider": "stripe", **({"amount_cents": amount} if amount else {})}
    payment = world.post("/api/portal/payments", world.maya, body).json()
    session = fake_stripe.complete(payment["provider_order_id"])
    assert post_stripe_webhook(world.client, stripe_event("checkout.session.completed", session)).status_code == 200
    return payment


# ------------------------------------------------------------------------------ levels 1 and 2


def test_clean_policy_reconciles_and_reports_every_category(world):
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid)
    cyber = world.coverage(world.add_cyber(pid), "cyber_liability")
    world.pay_simulated(pid)
    v = world.broker_policy(pid)["lock_version"]
    world.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections", world.broker,
               {"effective_date": "2026-09-16", "reason": "Earlier", "expected_version": v,
                "acknowledged_no_known_losses": True})
    rec = _rec(world, pid)
    assert rec["status"] == "reconciled" and not _bad(rec)
    t = rec["totals"]
    assert (t["charges_cents"], t["debit_adjustments_cents"], t["payments_cents"]) == (385_000, 1_400, 385_000)
    assert t["net_written_premium_cents"] == 386_400
    assert t["ledger_balance_cents"] == 1_400
    assert rec["levels"][2]["status"] == "not_run"  # providers are only called on request


def test_missing_ledger_entry_for_a_successful_payment_is_detected(world):
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid, outcome="failed")
    # Simulate a bug that marked the payment paid without posting it to the ledger.
    with SessionLocal() as s:
        s.execute(text("UPDATE payments SET status='succeeded', succeeded_at=now() WHERE policy_id=:p"), {"p": pid})
        s.commit()
    rec = _rec(world, pid)
    assert rec["status"] == "discrepancy"
    check = next(c for c in rec["levels"][1]["checks"] if c["id"] == "payments_match_ledger")
    assert check["status"] == "discrepancy"
    assert (check["expected_cents"], check["actual_cents"], check["difference_cents"]) == (365_000, 0, -365_000)
    assert "no ledger entry" in check["explanation"]


def test_book_reconciliation_lists_every_policy(world):
    a = world.issue_interview_policy()["id"]
    b = world.issue_interview_policy(world.customer_b)["id"]
    world.pay_simulated(a)
    r = world.get("/api/broker/reconciliation", world.broker)
    assert r.status_code == 200
    book = r.json()
    assert {p["policy_id"] for p in book["policies"]} == {a, b}
    assert book["status"] == "reconciled"
    assert book["totals"]["ledger_balance_cents"] == 365_000  # b is unpaid
    assert world.get("/api/broker/reconciliation", world.maya).status_code == 403


# ------------------------------------------------------------------------------ level 3


def test_provider_check_compares_stripe_records_read_only(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = _stripe_paid(world, fake_stripe, pid)
    r = world.post(f"/api/broker/policies/{pid}/cancellation/preview", world.broker,
                   {"cancellation_date": "2026-04-11"})
    preview = r.json()
    world.post(f"/api/broker/policies/{pid}/cancellation", world.broker,
               {"cancellation_date": "2026-04-11", "reason": "Closed", "expected_version": preview["expected_version"]})
    r = world.post(f"/api/broker/policies/{pid}/reconciliation/provider-check", world.broker)
    assert r.status_code == 200, r.text
    level3 = r.json()["levels"][2]
    assert level3["checked"] is True
    statuses = {(t["kind"], t["status"]) for t in level3["transactions"]}
    assert statuses == {("payment", "reconciled"), ("refund", "reconciled")}
    assert level3["status"] == "reconciled"

    # Stripe now reports a different amount for the same session: flagged, nothing changed locally.
    fake_stripe.sessions[payment["provider_order_id"]]["amount_total"] = 1
    before = world.broker_policy(pid)["financials"]
    level3 = world.post(f"/api/broker/policies/{pid}/reconciliation/provider-check", world.broker).json()["levels"][2]
    pay_row = next(t for t in level3["transactions"] if t["kind"] == "payment")
    assert pay_row["status"] == "discrepancy" and "amount differs" in pay_row["explanation"]
    assert world.broker_policy(pid)["financials"] == before


def test_provider_check_labels_simulated_and_unconfigured_providers(world):
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid)
    rows = world.post(f"/api/broker/policies/{pid}/reconciliation/provider-check", world.broker).json()
    assert [t["status"] for t in rows["levels"][2]["transactions"]] == ["simulated"]
    # Nothing was compared with a real provider, so level 3 must not claim "reconciled".
    assert rows["levels"][2]["status"] == "simulated"
    # A provider-backed record whose provider is not configured in this environment.
    with SessionLocal() as s:
        p = s.execute(select(Payment).where(Payment.policy_id == uuid.UUID(pid))).scalar_one()
        s.execute(text("UPDATE payments SET provider='paypal', is_simulated=false, provider_payment_id='CAP-1' "
                       "WHERE id=:i"), {"i": p.id})
        s.commit()
    rows = world.post(f"/api/broker/policies/{pid}/reconciliation/provider-check", world.broker).json()
    assert [t["status"] for t in rows["levels"][2]["transactions"]] == ["not_configured"]
    assert rows["levels"][2]["status"] == "not_configured"


# ------------------------------------------------------------------------------ integration log


def test_integration_log_records_outbound_calls_and_webhooks_without_secrets(world, fake_stripe):
    pid = world.issue_interview_policy()["id"]
    payment = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "stripe"}).json()
    event = stripe_event("checkout.session.completed", fake_stripe.complete(payment["provider_order_id"]))
    post_stripe_webhook(world.client, event)
    post_stripe_webhook(world.client, event)                                  # duplicate delivery
    post_stripe_webhook(world.client, event, secret="whsec_wrong")            # forged signature

    r = world.get("/api/broker/integration-log", world.broker)
    assert r.status_code == 200
    log = r.json()
    ops = [(i["operation"], i["direction"], i["status"]) for i in reversed(log["items"])]
    assert ops == [
        ("checkout.create", "outbound", "succeeded"),
        ("webhook.checkout.session.completed", "inbound", "succeeded"),
        ("webhook.checkout.session.completed", "inbound", "duplicate"),
        ("webhook.rejected", "inbound", "failed"),
    ]
    created = log["items"][-1]
    assert created["payment_id"] == payment["id"] and created["policy_number"].startswith("PD-")
    assert created["amount_cents"] == 365_000 and created["external_reference"] == payment["provider_order_id"]
    assert created["duration_ms"] is not None
    webhook = log["items"][-2]
    assert webhook["payment_id"] == payment["id"] and webhook["external_event_id"] == event["id"]
    assert log["summary"]["failed"] == 1 and log["summary"]["total"] == 4
    blob = json.dumps(log)
    assert "whsec" not in blob and "sk_test" not in blob and "Bearer" not in blob

    # The stored webhook receipt is now linked to the payment it settled.
    with SessionLocal() as s:
        from app.models import WebhookEvent
        assert s.execute(select(WebhookEvent.payment_id)).scalar_one() == uuid.UUID(payment["id"])

    assert len(world.get("/api/broker/integration-log?status=failed", world.broker).json()["items"]) == 1
    assert len(world.get(f"/api/broker/integration-log?reference={event['id']}", world.broker).json()["items"]) == 2
    assert world.get("/api/broker/integration-log", world.maya).status_code == 403


def test_failed_provider_call_is_logged_even_though_the_transaction_rolls_back(world, fake_stripe):
    from app.integrations.base import ProviderUnavailable

    def down(req):
        raise ProviderUnavailable("Stripe timed out")

    fake_stripe.create_checkout = down
    pid = world.issue_interview_policy()["id"]
    r = world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "stripe"})
    assert r.status_code == 502
    with SessionLocal() as s:
        e = s.execute(select(IntegrationEvent)).scalar_one()
    assert (e.operation, e.status, e.result, e.error) == ("checkout.create", "failed", "unavailable", "Stripe timed out")
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 365_000  # no money moved


def test_sanitize_redacts_secrets_and_card_numbers():
    from app.services.integration_log import sanitize

    out = sanitize("key sk_test_abc123 whsec_xyz Bearer eyJhbGci.x card 4242424242424242")
    assert "sk_test" not in out and "whsec_" not in out and "eyJ" not in out and "4242424242424242" not in out


# ------------------------------------------------------------------------------ invariants


def _ledger_snapshot(pid: str) -> list[tuple]:
    with SessionLocal() as s:
        rows = s.execute(select(LedgerEntry.id, LedgerEntry.entry_type, LedgerEntry.amount_cents,
                                LedgerEntry.effective_date).where(LedgerEntry.policy_id == uuid.UUID(pid))
                         .order_by(LedgerEntry.seq)).all()
    return [tuple(r) for r in rows]


def _assert_invariants(world, pid: str, history: list[tuple]) -> list[tuple]:
    rec = _rec(world, pid)
    assert not _bad(rec), _bad(rec)                       # 1-5: formula, revisions, payment/refund records
    t = rec["totals"]
    snapshot = _ledger_snapshot(pid)
    assert t["ledger_balance_cents"] == sum(r[2] for r in snapshot)
    assert t["succeeded_payments_cents"] == t["payments_cents"]
    assert t["succeeded_refunds_cents"] == t["refunds_cents"] <= t["payments_cents"]
    assert snapshot[:len(history)] == history             # 9: earlier entries never change
    assert world.broker_policy(pid)["financials"]["balance_cents"] == t["ledger_balance_cents"]
    return snapshot


@pytest.mark.parametrize("seed", range(8))
def test_random_operation_sequences_keep_every_invariant(world, seed):
    rng = random.Random(seed)
    start = date(2024, 3, 1) if seed % 2 else date(2026, 1, 1)  # odd seeds span Feb 29, 2024
    end = start.replace(year=start.year + 1)
    annual = rng.choice([365_000, 350_000, 123_456, 99_999])
    r = world.post("/api/broker/policies", world.broker, {
        "customer_id": str(world.customer_a.id), "product_code": "BOP",
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "base_coverage": {"code": "general_liability", "annual_premium_cents": annual},
    })
    pid = r.json()["id"]
    history = _assert_invariants(world, pid, [])
    cyber = None
    for step in range(10):
        op = rng.choice(["pay", "pay_partial", "pay_failed", "add", "correct", "correct", "replay"])
        balance = world.broker_policy(pid)["financials"]["balance_cents"]
        if op == "pay" and balance > 0:
            world.pay_simulated(pid)
        elif op == "pay_partial" and balance > 1:
            world.pay_simulated(pid, amount=rng.randint(1, balance - 1))
        elif op == "pay_failed" and balance > 0:
            world.pay_simulated(pid, outcome="failed")
        elif op == "add" and cyber is None:
            eff = start + timedelta(days=rng.randint(30, 300))
            cyber = world.coverage(world.add_cyber(pid, effective=eff.isoformat()), "cyber_liability")["id"]
        elif op in ("correct", "replay") and cyber is not None:
            current = world.coverage(world.broker_policy(pid), "cyber_liability")["effective_date"]
            eff = start + timedelta(days=rng.randint(1, 360))
            if eff.isoformat() == current:
                continue
            body = {"effective_date": eff.isoformat(), "reason": f"step {step}", "acknowledged_no_known_losses": True,
                    "expected_version": world.broker_policy(pid)["lock_version"]}
            key = uuid.uuid4().hex
            assert world.post(f"/api/broker/policies/{pid}/coverages/{cyber}/corrections", world.broker,
                              body, key=key).status_code == 201
            if op == "replay":  # 7: the same request again creates nothing new
                before = _ledger_snapshot(pid)
                assert world.post(f"/api/broker/policies/{pid}/coverages/{cyber}/corrections", world.broker,
                                  body, key=key).status_code == 201
                assert _ledger_snapshot(pid) == before
        history = _assert_invariants(world, pid, history)

    # Finish with a cancellation and the automatic refund, then check everything again.
    cancel_on = start + timedelta(days=rng.randint(0, 364))
    preview = world.post(f"/api/broker/policies/{pid}/cancellation/preview", world.broker,
                         {"cancellation_date": cancel_on.isoformat()}).json()
    r = world.post(f"/api/broker/policies/{pid}/cancellation", world.broker,
                   {"cancellation_date": cancel_on.isoformat(), "reason": "End of test",
                    "expected_version": preview["expected_version"]})
    assert r.status_code == 201, r.text
    history = _assert_invariants(world, pid, history)
    final = world.broker_policy(pid)["financials"]["balance_cents"]
    # Either the customer still owes earned premium, or every refundable cent went back.
    assert final >= 0 or world.get(f"/api/broker/policies/{pid}/refunds/preview", world.broker).json()[
        "refundable_cents"] == 0


def test_concurrent_corrections_from_two_brokers_apply_once(world):
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid)
    cyber = world.coverage(world.add_cyber(pid), "cyber_liability")
    world.pay_simulated(pid)
    version = world.broker_policy(pid)["lock_version"]
    codes: list[int] = []

    def attempt(day: str):
        r = world.post(f"/api/broker/policies/{pid}/coverages/{cyber['id']}/corrections", world.broker,
                       {"effective_date": day, "reason": "Concurrent", "expected_version": version,
                        "acknowledged_no_known_losses": True})
        codes.append(r.status_code)

    threads = [threading.Thread(target=attempt, args=(d,)) for d in ("2026-09-16", "2026-09-10", "2026-09-30")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(codes) == [201, 409, 409], codes
    adjustments = [e for e in world.broker_policy(pid)["ledger"] if "adjustment" in e["entry_type"]]
    assert len(adjustments) == 1
    assert not _bad(_rec(world, pid))


def test_pending_and_failed_payments_never_move_the_settled_balance(world):
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid, outcome="failed")
    world.post("/api/portal/payments", world.maya, {"policy_id": pid, "provider": "simulated"})  # left pending
    rec = _rec(world, pid)
    assert rec["totals"]["ledger_balance_cents"] == 365_000
    assert rec["totals"]["pending_payments_cents"] == 365_000
    assert rec["totals"]["failed_payments"] == 1
    assert not _bad(rec)
