"""Test fixtures. Integration tests run against a real PostgreSQL database (policydesk_test)
migrated with Alembic, because constraints, triggers and row locks are part of what we test."""

from __future__ import annotations

import os

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://policydesk:policydesk@localhost:5433/policydesk_test"
)
os.environ["DATABASE_URL"] = TEST_DB
os.environ["ENVIRONMENT"] = "test"
os.environ["ENABLE_SIMULATED_PAYMENTS"] = "true"
os.environ["ENABLE_DEMO_RESET"] = "false"
os.environ["STRIPE_SECRET_KEY"] = ""
os.environ["PAYPAL_CLIENT_ID"] = ""
os.environ["FRONTEND_URL"] = "http://frontend.test"

import json  # noqa: E402
import time  # noqa: E402
import uuid  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
import stripe  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.db import SessionLocal, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.integrations import set_provider_override  # noqa: E402
from app.integrations.base import CheckoutSession, ProviderPaymentState, ProviderRefundState  # noqa: E402
from app.integrations.stripe_provider import StripeProvider  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Customer, InsuranceProduct, User  # noqa: E402
from scripts.seed import PRODUCT  # noqa: E402

STRIPE_WEBHOOK_SECRET = "whsec_test_policydesk"
PASSWORD = "Correct-Horse-9"
TABLES = ["integration_events", "webhook_events", "audit_logs", "ledger_entries", "refunds", "payments", "policy_events",
          "coverage_revisions", "coverages", "policies", "users", "customers", "insurance_products"]


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def clean_db(migrated_db):
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
    yield
    for name in ("stripe", "paypal"):
        set_provider_override(name, None)


@pytest.fixture()
def db():
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture()
def client():
    return TestClient(app)


class World:
    """Users + product + helpers for API tests."""

    def __init__(self, client: TestClient):
        self.client = client
        s = SessionLocal()
        s.add(InsuranceProduct(**PRODUCT))
        self.customer_a = Customer(legal_name="Juniper Lane Bakery LLC", industry="Food", contact_name="Maya Chen",
                                   email="maya@juniper.example", state="OR")
        self.customer_b = Customer(legal_name="Ridgeline Plumbing", industry="Trades", contact_name="Dan Okafor",
                                   email="dan@ridgeline.example", state="CO")
        s.add_all([self.customer_a, self.customer_b])
        s.flush()
        s.add_all([
            User(email="broker@test.example", full_name="Avery Brooks", role="broker",
                 password_hash=hash_password(PASSWORD)),
            User(email="maya@test.example", full_name="Maya Chen", role="policyholder",
                 customer_id=self.customer_a.id, password_hash=hash_password(PASSWORD)),
            User(email="dan@test.example", full_name="Dan Okafor", role="policyholder",
                 customer_id=self.customer_b.id, password_hash=hash_password(PASSWORD)),
        ])
        s.commit()
        s.close()
        self.broker = self.login("broker@test.example")
        self.maya = self.login("maya@test.example")
        self.dan = self.login("dan@test.example")

    def login(self, email: str) -> dict:
        r = self.client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def post(self, path: str, headers: dict, body: dict | None = None, key: str | None = None):
        h = {**headers, "Idempotency-Key": key or uuid.uuid4().hex}
        return self.client.post(path, json=body or {}, headers=h)

    def get(self, path: str, headers: dict):
        return self.client.get(path, headers=headers)

    # ---- scenario helpers -------------------------------------------------------------
    def issue_interview_policy(self, customer: Customer | None = None) -> dict:
        r = self.post("/api/broker/policies", self.broker, {
            "customer_id": str((customer or self.customer_a).id), "product_code": "BOP",
            "start_date": "2026-01-01", "end_date": "2027-01-01",
            "base_coverage": {"code": "general_liability", "annual_premium_cents": 365_000},
        })
        assert r.status_code == 201, r.text
        return r.json()

    def pay_simulated(self, policy_id: str, headers: dict | None = None, amount: int | None = None,
                      outcome: str = "succeeded") -> dict:
        headers = headers or self.maya
        body = {"policy_id": policy_id, "provider": "simulated"}
        if amount is not None:
            body["amount_cents"] = amount
        r = self.post("/api/portal/payments", headers, body)
        assert r.status_code == 201, r.text
        pid = r.json()["id"]
        r = self.client.post(f"/api/portal/payments/{pid}/simulate", json={"outcome": outcome}, headers=headers)
        assert r.status_code == 200, r.text
        return r.json()

    def add_cyber(self, policy_id: str, effective: str = "2026-09-23") -> dict:
        r = self.post(f"/api/broker/policies/{policy_id}/coverages", self.broker, {
            "coverage": {"code": "cyber_liability", "annual_premium_cents": 73_000},
            "effective_date": effective, "reason": "Customer requested cyber coverage",
        })
        assert r.status_code == 201, r.text
        return r.json()

    def broker_policy(self, policy_id: str) -> dict:
        r = self.get(f"/api/broker/policies/{policy_id}", self.broker)
        assert r.status_code == 200, r.text
        return r.json()

    def portal_policy(self, policy_id: str, headers: dict | None = None) -> dict:
        r = self.get(f"/api/portal/policies/{policy_id}", headers or self.maya)
        assert r.status_code == 200, r.text
        return r.json()

    @staticmethod
    def coverage(policy: dict, code: str) -> dict:
        return next(c for c in policy["coverages"] if c["code"] == code)


@pytest.fixture()
def world(client) -> World:
    return World(client)


# ------------------------------------------------------------------------------ fake Stripe


class FakeStripe(StripeProvider):
    """Real StripeProvider webhook parsing + signature verification; network calls faked."""

    def __init__(self):
        super().__init__("sk_test_fake_for_tests", STRIPE_WEBHOOK_SECRET)
        self.sessions: dict[str, dict] = {}
        self.refunds: list[dict] = []
        self.refund_status = "succeeded"

    def create_checkout(self, req):
        sid = f"cs_test_{uuid.uuid4().hex[:12]}"
        self.sessions[sid] = {"id": sid, "status": "open", "payment_status": "unpaid", "amount_total": req.amount_cents,
                              "currency": "usd", "client_reference_id": req.payment_id,
                              "metadata": {"payment_id": req.payment_id}, "payment_intent": None}
        return CheckoutSession(provider_order_id=sid, checkout_url=f"https://checkout.stripe.test/{sid}")

    def complete(self, sid: str) -> dict:
        s = self.sessions[sid]
        s.update(status="complete", payment_status="paid", payment_intent=f"pi_test_{sid[-8:]}")
        return s

    def fetch_payment_state(self, provider_order_id, payment_id):
        from app.integrations.stripe_provider import session_to_state

        return session_to_state(self.sessions[provider_order_id])

    def lookup_payment(self, provider_order_id, provider_payment_id):
        return self.fetch_payment_state(provider_order_id, "")

    def lookup_refund(self, provider_refund_id):
        r = next(x for x in self.refunds if f"re_test_{x['refund_id'][:8]}" == provider_refund_id)
        return ProviderRefundState(status=r.get("status", self.refund_status), provider_refund_id=provider_refund_id,
                                   refund_ref=r["refund_id"], amount_cents=r["amount"], currency="USD")

    def cancel_checkout(self, provider_order_id):
        s = self.sessions[provider_order_id]
        if s["payment_status"] == "paid":
            return False
        s["status"] = "expired"
        return True

    def refund(self, req):
        self.refunds.append({"refund_id": req.refund_id, "amount": req.amount_cents, "pi": req.provider_payment_id})
        return ProviderRefundState(status=self.refund_status, provider_refund_id=f"re_test_{req.refund_id[:8]}",
                                   refund_ref=req.refund_id, amount_cents=req.amount_cents, currency="USD")


def stripe_event(etype: str, obj: dict, event_id: str | None = None) -> dict:
    return {"id": event_id or f"evt_{uuid.uuid4().hex[:16]}", "object": "event", "type": etype,
            "data": {"object": obj}, "created": int(time.time()), "livemode": False, "api_version": "2026-12-16"}


def sign_stripe(payload: bytes, secret: str = STRIPE_WEBHOOK_SECRET, timestamp: int | None = None) -> str:
    """Produce a valid Stripe-Signature header exactly as Stripe does (HMAC-SHA256 of 't.payload')."""
    import hashlib
    import hmac

    t = timestamp or int(time.time())
    sig = hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={t},v1={sig}"


def post_stripe_webhook(client: TestClient, event: dict, *, secret: str = STRIPE_WEBHOOK_SECRET):
    payload = json.dumps(event).encode()
    return client.post("/api/webhooks/stripe", content=payload,
                       headers={"Stripe-Signature": sign_stripe(payload, secret), "Content-Type": "application/json"})


@pytest.fixture()
def fake_stripe() -> FakeStripe:
    provider = FakeStripe()
    set_provider_override("stripe", provider)
    return provider


__all__ = ["FakeStripe", "ProviderPaymentState", "World", "post_stripe_webhook", "sign_stripe", "stripe", "stripe_event"]
