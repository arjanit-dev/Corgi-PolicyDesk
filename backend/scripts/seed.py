"""Idempotent demo seed. All people, companies and payments are FICTIONAL.

    python -m scripts.seed            # seed only if the database is empty (safe to re-run)
    python -m scripts.seed --reset    # wipe ALL data and re-seed (dev / isolated demo only)

The data is created through the real service layer (same calculations, ledger entries,
events and audit logs as the live app), with back-dated timestamps. Seeded payments use
the SIMULATED provider and are labelled as such everywhere in the UI.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select, text

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.security import hash_password
from app.integrations import set_provider_override
from app.integrations.base import ProviderPaymentState
from app.integrations.simulated import SimulatedProvider
from app.models import Customer, InsuranceProduct, Payment, User
from app.services import payments as payment_svc
from app.services import policies as policy_svc
from app.services import refunds as refund_svc
from app.services.common import Actor, policy_summary
from app.services.policies import CoverageInput

PRODUCT = {
    "code": "BOP",
    "name": "Business Owner's Policy",
    "description": "Commercial package policy for small and mid-sized US businesses: general liability "
                   "with optional add-on coverages.",
    "coverage_options": [
        {"code": "general_liability", "kind": "base", "name": "Commercial General Liability",
         "description": "Bodily injury and property damage to third parties.",
         "default_limit_cents": 1_000_000_00, "default_annual_premium_cents": 3_650_00},
        {"code": "cyber_liability", "kind": "additional", "name": "Cyber Liability",
         "description": "Data breach response, notification costs and network liability.",
         "default_limit_cents": 500_000_00, "default_annual_premium_cents": 730_00},
        {"code": "hired_non_owned_auto", "kind": "additional", "name": "Hired & Non-Owned Auto",
         "description": "Liability for rented vehicles and employees' personal vehicles used for work.",
         "default_limit_cents": 1_000_000_00, "default_annual_premium_cents": 547_50},
        {"code": "equipment_breakdown", "kind": "additional", "name": "Equipment Breakdown",
         "description": "Mechanical and electrical breakdown of business equipment.",
         "default_limit_cents": 250_000_00, "default_annual_premium_cents": 365_00},
        {"code": "employment_practices", "kind": "additional", "name": "Employment Practices Liability",
         "description": "Claims of wrongful termination, discrimination or harassment.",
         "default_limit_cents": 500_000_00, "default_annual_premium_cents": 1_095_00},
    ],
}

CUSTOMERS = [
    # key, legal name, industry, contact, email, phone, street, city, state, zip
    ("juniper", "Juniper Lane Bakery LLC", "Food & Beverage", "Maya Chen", "maya.chen@juniperlane.example",
     "(503) 555-0142", "418 SE Alder St", "Portland", "OR", "97214"),
    ("ridgeline", "Ridgeline Plumbing & Heating Co.", "Construction Trades", "Daniel Okafor",
     "dan@ridgelineplumbing.example", "(303) 555-0178", "2210 Larimer St", "Denver", "CO", "80205"),
    ("harbor", "Harbor Point Marine Supply Inc.", "Retail", "Grace Whitfield", "grace@harborpointmarine.example",
     "(843) 555-0111", "75 Concord St", "Charleston", "SC", "29401"),
    ("copperleaf", "Copperleaf Dental Studio PLLC", "Healthcare", "Dr. Priya Raman", "office@copperleafdental.example",
     "(512) 555-0193", "1100 S Lamar Blvd", "Austin", "TX", "78704"),
    ("northwind", "Northwind Freight Logistics LLC", "Transportation", "Marcus Bell", "mbell@northwindfreight.example",
     "(614) 555-0126", "540 Harmon Ave", "Columbus", "OH", "43223"),
    ("bluebird", "Bluebird Coffee Roasters", "Food & Beverage", "Elena Vasquez", "elena@bluebirdroasters.example",
     "(828) 555-0165", "9 Biltmore Ave", "Asheville", "NC", "28801"),
    ("summit", "Summit Ridge Architects PC", "Professional Services", "Owen Park", "owen@summitridgearch.example",
     "(208) 555-0150", "800 W Main St", "Boise", "ID", "83702"),
]

BROKER_EMAIL = "broker@policydesk.example"
# A second broker so actor attribution (who corrected what) and concurrent-correction
# protection can be demonstrated with two real accounts.
BROKER2_EMAIL = "jordan@policydesk.example"
# Policyholder logins. Juniper = interview scenario; Harbor and Bluebird owe money after seeding,
# so a reviewer can pay through the Stripe / PayPal sandboxes straight away.
CUSTOMER_LOGINS = {
    "juniper": "maya.chen@juniperlane.example",
    "ridgeline": "dan@ridgelineplumbing.example",
    "harbor": "grace@harborpointmarine.example",
    "bluebird": "elena@bluebirdroasters.example",
}


def ts(d: date, hour: int = 15) -> datetime:
    return datetime(d.year, d.month, d.day, hour, 0, tzinfo=UTC)


def _pay(db, policy, amount: int, when: datetime, *, outcome: str = "succeeded", creator: User | None = None,
         reason: str | None = None) -> Payment:
    """Record a SIMULATED historical payment through the real payment state machine."""
    payment = Payment(policy_id=policy.id, customer_id=policy.customer_id, provider="simulated", status="pending",
                      amount_cents=amount, currency="USD", idempotency_key=f"seed:{policy.policy_number}:{when.isoformat()}",
                      is_simulated=True, provider_order_id=f"sim_order_seed_{policy.policy_number}_{int(when.timestamp())}",
                      created_by=creator.id if creator else None, created_at=when)
    db.add(payment)
    db.flush()
    actor = Actor(creator.id, creator.email, creator.role, creator.customer_id) if creator else \
        Actor(None, "system:seed", "system")
    if outcome == "pending":
        payment.checkout_url = f"{get_settings().frontend_url.rstrip('/')}/portal/pay/simulated/{payment.id}"
        return payment
    state = (ProviderPaymentState(status="succeeded", payment_ref=str(payment.id), amount_cents=amount, currency="USD",
                                  provider_payment_id=f"sim_pay_seed_{payment.id.hex[:12]}")
             if outcome == "succeeded" else ProviderPaymentState(status="failed", failure_reason=reason))
    payment_svc.apply_payment_state(db, payment.id, state, actor=actor, source="seed", now=when)
    return payment


def _wipe(db) -> None:
    tables = ["integration_events", "webhook_events", "audit_logs", "ledger_entries", "refunds", "payments", "policy_events",
              "coverage_revisions", "coverages", "policies", "users", "customers", "insurance_products"]
    # TRUNCATE does not fire the row-level append-only triggers; it is only used for demo resets.
    db.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    db.execute(text("ALTER SEQUENCE policy_number_seq RESTART WITH 1001"))
    db.commit()


def _stable_id(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"policydesk-demo:{name}")


DEMO_BROKERS = [(BROKER_EMAIL, "Avery Brooks"), (BROKER2_EMAIL, "Jordan Reyes")]


def _ensure_demo_brokers(db, settings) -> list[str]:
    """Create demo broker logins added after a database was first seeded, without touching its data.

    A deployment seeded by an older version keeps its financial history; only the missing
    sign-in accounts are added, so a new demo login works without a reset.
    """
    added = []
    for email, name in DEMO_BROKERS:
        if db.execute(select(User).where(User.email == email)).scalar_one_or_none() is None:
            user_id = _stable_id(f"user:{email}")
            if db.get(User, user_id) is not None:   # the stable id is taken (the email was changed)
                user_id = uuid.uuid4()
            db.add(User(id=user_id, email=email, full_name=name, role="broker",
                        password_hash=hash_password(settings.demo_broker_password)))
            added.append(email)
    db.commit()
    return added


def seed(reset: bool = False) -> None:
    settings = get_settings()
    db = SessionLocal()
    set_provider_override("simulated", SimulatedProvider(settings.frontend_url))
    try:
        if reset:
            _wipe(db)
        elif db.execute(select(User).where(User.email == BROKER_EMAIL)).scalar_one_or_none():
            added = _ensure_demo_brokers(db, settings)
            print(f"Demo data already present; added demo brokers: {added or 'none'} (use --reset to rebuild).")
            return

        product = InsuranceProduct(**PRODUCT)
        db.add(product)
        # Stable ids for seeded customers and users: a demo reset then keeps existing
        # browser sessions valid (the JWT subject still exists) instead of logging everyone out.
        stable_id = _stable_id

        customers = {}
        for key, name, industry, contact, email, phone, street, city, state, zip_ in CUSTOMERS:
            customers[key] = Customer(id=stable_id(f"customer:{key}"), legal_name=name, industry=industry, contact_name=contact,
                                      email=email, phone=phone, address_line1=street, city=city, state=state, postal_code=zip_)
            db.add(customers[key])
        db.flush()
        broker = User(id=stable_id(f"user:{BROKER_EMAIL}"), email=BROKER_EMAIL, full_name="Avery Brooks", role="broker",
                      password_hash=hash_password(settings.demo_broker_password))
        db.add(broker)
        broker2 = User(id=stable_id(f"user:{BROKER2_EMAIL}"), email=BROKER2_EMAIL, full_name="Jordan Reyes", role="broker",
                       password_hash=hash_password(settings.demo_broker_password))
        db.add(broker2)
        holders = {}
        for key, email in CUSTOMER_LOGINS.items():
            holders[key] = User(id=stable_id(f"user:{email}"), email=email, full_name=customers[key].contact_name, role="policyholder",
                                customer_id=customers[key].id, password_hash=hash_password(settings.demo_customer_password))
            db.add(holders[key])
        db.flush()
        b = Actor(broker.id, broker.email, "broker", full_name=broker.full_name)
        b2 = Actor(broker2.id, broker2.email, "broker", full_name=broker2.full_name)
        gl = lambda annual=None: CoverageInput("general_liability", annual_premium_cents=annual)  # noqa: E731

        # 1) INTERVIEW SCENARIO — Juniper Lane Bakery: base paid, $200 Cyber add-on paid.
        p = policy_svc.issue_policy(db, b, customer_id=customers["juniper"].id, product_code="BOP",
                                    start_date=date(2026, 1, 1), end_date=date(2027, 1, 1), base=gl(3_650_00),
                                    now=ts(date(2025, 12, 18)))
        _pay(db, p, 3_650_00, ts(date(2026, 1, 1), 17), creator=holders["juniper"])
        p = policy_svc.add_coverage(db, b, policy_id=p.id, item=CoverageInput("cyber_liability", annual_premium_cents=730_00),
                                    effective_date=date(2026, 9, 23), reason="Customer requested cyber coverage",
                                    now=ts(date(2026, 9, 23), 14))
        _pay(db, p, 200_00, ts(date(2026, 9, 24), 16), creator=holders["juniper"])

        # 2) Active and fully paid — Ridgeline (second login, used for isolation checks).
        p = policy_svc.issue_policy(db, b, customer_id=customers["ridgeline"].id, product_code="BOP",
                                    start_date=date(2026, 3, 1), end_date=date(2027, 3, 1), base=gl(2_400_00),
                                    now=ts(date(2026, 2, 20)))
        _pay(db, p, 2_400_00, ts(date(2026, 3, 2)), creator=holders["ridgeline"])
        #    Completed NEGATIVE correction: Equipment Breakdown ($365/yr = $1.00/day) was recorded as
        #    starting Sep 1 but really started Sep 11, so 10 fewer days are owed → -$10.00 customer credit.
        p = policy_svc.add_coverage(db, b, policy_id=p.id, item=CoverageInput("equipment_breakdown"),
                                    effective_date=date(2026, 9, 1), reason="New walk-in boiler equipment",
                                    now=ts(date(2026, 8, 28)))
        _pay(db, p, policy_summary(db, p.id).outstanding, ts(date(2026, 8, 30)), creator=holders["ridgeline"])
        eb = next(c for c in p.coverages if c.code == "equipment_breakdown")
        p = policy_svc.apply_correction(db, b2, policy_id=p.id, coverage_id=eb.id, effective_date=date(2026, 9, 11),
                                        reason="Equipment delivered Sep 11, not Sep 1 (delivery receipt)",
                                        expected_version=p.lock_version, now=ts(date(2026, 9, 20), 11))

        # 3) Active with outstanding balance after a partial payment — Harbor Point.
        p = policy_svc.issue_policy(db, b, customer_id=customers["harbor"].id, product_code="BOP",
                                    start_date=date(2026, 6, 15), end_date=date(2027, 6, 15), base=gl(4_200_00),
                                    additional=[CoverageInput("hired_non_owned_auto")], now=ts(date(2026, 6, 10)))
        _pay(db, p, 1_500_00, ts(date(2026, 6, 16)))

        # 4) Pending payment — Copperleaf Dental (checkout started, not completed).
        p = policy_svc.issue_policy(db, b, customer_id=customers["copperleaf"].id, product_code="BOP",
                                    start_date=date(2026, 11, 1), end_date=date(2027, 11, 1), base=gl(1_825_00),
                                    now=ts(date(2026, 10, 28)))
        _pay(db, p, 1_825_00, datetime.now(UTC) - timedelta(hours=3), outcome="pending")

        # 5) Cancelled and refunded — Northwind Freight.
        p = policy_svc.issue_policy(db, b, customer_id=customers["northwind"].id, product_code="BOP",
                                    start_date=date(2026, 2, 1), end_date=date(2027, 2, 1), base=gl(5_475_00),
                                    now=ts(date(2026, 1, 25)))
        _pay(db, p, 5_475_00, ts(date(2026, 2, 1), 18))
        p, _ = policy_svc.cancel_policy(db, b, policy_id=p.id, cancellation_date=date(2026, 8, 1),
                                        reason="Business sold; insured requested cancellation", now=ts(date(2026, 7, 28)))
        db.commit()
        refund_svc.request_refund(db, b, policy_id=p.id, amount_cents=None, reason="Unearned premium after cancellation",
                                  idempotency_key=f"seed-refund:{p.policy_number}", now=ts(date(2026, 7, 28), 16))

        # 6) Payment failed — Bluebird Coffee (card declined, full balance outstanding).
        p = policy_svc.issue_policy(db, b, customer_id=customers["bluebird"].id, product_code="BOP",
                                    start_date=date(2026, 12, 1), end_date=date(2027, 12, 1), base=gl(1_460_00),
                                    now=ts(date(2026, 11, 25)))
        _pay(db, p, 1_460_00, ts(date(2026, 12, 2)), outcome="failed", reason="Simulated card decline (insufficient funds)")

        # 7) Additional coverage purchased mid-term and paid — Summit Ridge Architects.
        p = policy_svc.issue_policy(db, b, customer_id=customers["summit"].id, product_code="BOP",
                                    start_date=date(2026, 4, 1), end_date=date(2027, 4, 1), base=gl(2_920_00),
                                    now=ts(date(2026, 3, 25)))
        _pay(db, p, 2_920_00, ts(date(2026, 4, 1), 18))
        p = policy_svc.add_coverage(db, b, policy_id=p.id, item=CoverageInput("employment_practices"),
                                    effective_date=date(2026, 7, 1), reason="New hires; EPL added",
                                    now=ts(date(2026, 6, 28)))
        _pay(db, p, policy_summary(db, p.id).outstanding, ts(date(2026, 7, 2)))
        #    Completed POSITIVE correction followed by a second one (multiple consecutive corrections):
        #    EPL ($1,095/yr = $3.00/day) really started Jun 24 (+7 days = +$21.00, by Avery), then Jordan
        #    finds the signed application dated Jun 27 (-3 days = -$9.00). Each delta is measured against
        #    the latest position, so the net is +$12.00, which the customer then paid.
        epl = next(c for c in p.coverages if c.code == "employment_practices")
        p = policy_svc.apply_correction(db, b, policy_id=p.id, coverage_id=epl.id, effective_date=date(2026, 6, 24),
                                        reason="Employees onboarded Jun 24; coverage should start then",
                                        expected_version=p.lock_version, acknowledged_no_known_losses=True,
                                        now=ts(date(2026, 7, 20), 10))
        p = policy_svc.apply_correction(db, b2, policy_id=p.id, coverage_id=epl.id, effective_date=date(2026, 6, 27),
                                        reason="Signed EPL application is dated Jun 27",
                                        expected_version=p.lock_version, now=ts(date(2026, 7, 22), 15))
        _pay(db, p, policy_summary(db, p.id).outstanding, ts(date(2026, 7, 25)))
        db.commit()
        print("Seeded demo data:")
        print(f"  broker      {BROKER_EMAIL}  (Avery Brooks)")
        print(f"  broker      {BROKER2_EMAIL}  (Jordan Reyes)")
        for key, email in CUSTOMER_LOGINS.items():
            print(f"  customer    {email}  ({customers[key].legal_name})")
        print("  passwords   DEMO_BROKER_PASSWORD / DEMO_CUSTOMER_PASSWORD (see .env.example)")
    finally:
        set_provider_override("simulated", None)
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="wipe all data first (never on real data)")
    args = parser.parse_args()
    if args.reset and get_settings().is_production and not get_settings().enable_demo_reset:
        sys.exit("Refusing to reset: production environment without ENABLE_DEMO_RESET=true")
    seed(reset=args.reset)


if __name__ == "__main__":
    main()
