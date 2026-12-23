from __future__ import annotations

import threading

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Policy, Refund


def test_concurrent_refund_requests_refund_once(world):
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid)
    v = world.broker_policy(pid)["lock_version"]
    world.post(f"/api/broker/policies/{pid}/cancellation", world.broker, {
        "cancellation_date": "2026-04-11", "reason": "closing", "expected_version": v, "issue_refund": False})
    assert world.broker_policy(pid)["financials"]["credit_cents"] == 265_000
    codes = []

    def attempt():
        codes.append(world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"reason": "refund credit"}).status_code)

    threads = [threading.Thread(target=attempt) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert codes.count(201) == 1, codes
    with SessionLocal() as s:
        refunds = s.execute(select(Refund)).scalars().all()
    assert [r.amount_cents for r in refunds] == [265_000]
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 0


def test_refund_limited_and_partial(world):
    pid = world.issue_interview_policy()["id"]
    world.pay_simulated(pid)
    v = world.broker_policy(pid)["lock_version"]
    world.post(f"/api/broker/policies/{pid}/cancellation", world.broker, {
        "cancellation_date": "2026-04-11", "reason": "closing", "expected_version": v, "issue_refund": False})
    r = world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"reason": "too much", "amount_cents": 265_001})
    assert r.status_code == 422 and r.json()["error"]["code"] == "refund_exceeds_available"
    r = world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"reason": "first half", "amount_cents": 100_000})
    assert r.status_code == 201
    preview = world.get(f"/api/broker/policies/{pid}/refunds/preview", world.broker).json()
    assert preview["refundable_cents"] == 165_000
    # Same idempotency key replays the original refund rather than creating another.
    key = "replay-key-123"
    a = world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"reason": "rest"}, key=key)
    b = world.post(f"/api/broker/policies/{pid}/refunds", world.broker, {"reason": "rest"}, key=key)
    assert a.json()[0]["id"] == b.json()[0]["id"]
    assert world.broker_policy(pid)["financials"]["balance_cents"] == 0


def test_seed_builds_interview_scenario(client):
    from scripts.seed import seed

    seed(reset=True)
    with SessionLocal() as s:
        juniper = s.execute(select(Policy).where(Policy.policy_number == "PD-2026-001001")).scalar_one()
    login = client.post("/api/auth/login", json={"email": "broker@policydesk.example", "password": "Broker!Demo2026"})
    broker = {"Authorization": f"Bearer {login.json()['access_token']}"}
    detail = client.get(f"/api/broker/policies/{juniper.id}", headers=broker).json()
    assert [(e["entry_type"], e["amount_cents"]) for e in detail["ledger"]] == [
        ("charge", 365_000), ("payment", -365_000), ("charge", 20_000), ("payment", -20_000)]
    cyber = next(c for c in detail["coverages"] if c["code"] == "cyber_liability")
    preview = client.post(f"/api/broker/policies/{juniper.id}/coverages/{cyber['id']}/corrections/preview",
                          json={"effective_date": "2026-09-16"}, headers=broker).json()
    assert preview["adjustment_cents"] == 1_400
    overview = client.get("/api/broker/overview", headers=broker).json()
    m = overview["metrics"]
    # Metrics are computed from the ledger: cross-check the identity.
    assert m["outstanding_cents"] - m["customer_credits_cents"] == (
        m["net_written_premium_cents"] - m["payments_collected_cents"] + m["refunds_issued_cents"])
    # Deterministic correction examples: every seeded policy reconciles, and the amounts match.
    book = client.get("/api/broker/reconciliation", headers=broker).json()
    assert book["status"] == "reconciled", [p["discrepancy_labels"] for p in book["policies"] if p["discrepancies"]]
    by_number = {p["policy_number"]: p for p in book["policies"]}
    ridgeline, summit = by_number["PD-2026-001002"], by_number["PD-2026-001007"]
    assert ridgeline["balance_cents"] == -1_000          # negative correction left a $10.00 credit
    assert summit["balance_cents"] == 0                  # +$21.00 then -$9.00, net $12.00 paid
    summit_detail = client.get(f"/api/broker/policies/{summit['policy_id']}", headers=broker).json()
    adjustments = [(e["entry_type"], e["amount_cents"]) for e in summit_detail["ledger"] if "adjustment" in e["entry_type"]]
    assert adjustments == [("debit_adjustment", 2_100), ("credit_adjustment", -900)]
    jordan = client.post("/api/auth/login", json={"email": "jordan@policydesk.example", "password": "Broker!Demo2026"})
    assert jordan.status_code == 200
    # Re-running without --reset does not duplicate anything.
    seed(reset=False)
    with SessionLocal() as s:
        assert len(s.execute(select(Policy)).scalars().all()) == 7


def test_seed_adds_a_missing_demo_broker_without_touching_existing_data(client):
    """A database seeded by an older version (no second broker) gains the login on the next start."""
    from sqlalchemy import func, text

    from app.core.db import SessionLocal
    from app.models import LedgerEntry, User
    from scripts.seed import seed

    seed(reset=True)
    with SessionLocal() as s:
        # Simulate the older seed: the second broker's login does not exist yet.
        s.execute(text("UPDATE users SET email = 'retired-broker@policydesk.example' WHERE email = 'jordan@policydesk.example'"))
        s.commit()
        entries_before = s.execute(select(func.count()).select_from(LedgerEntry)).scalar_one()
    assert client.post("/api/auth/login", json={"email": "jordan@policydesk.example",
                                                "password": "Broker!Demo2026"}).status_code == 401
    seed(reset=False)
    assert client.post("/api/auth/login", json={"email": "jordan@policydesk.example",
                                                "password": "Broker!Demo2026"}).status_code == 200
    with SessionLocal() as s:
        assert s.execute(select(func.count()).select_from(LedgerEntry)).scalar_one() == entries_before
        assert s.execute(select(func.count()).select_from(User).where(User.role == "broker")).scalar_one() == 3
