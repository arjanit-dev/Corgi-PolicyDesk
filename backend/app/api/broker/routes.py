"""Broker API. Every route requires the broker role (server-side)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import Conflict, Forbidden, NotFound
from app.core.security import hash_password
from app.models import AuditLog, Customer, InsuranceProduct, LedgerEntry, Payment, Policy, Refund, User
from app.schemas import (
    AddCoverageIn,
    CancellationIn,
    CancellationPreviewIn,
    CorrectionIn,
    CorrectionPreviewIn,
    CustomerIn,
    PolicyIn,
    PortalAccessIn,
    RefundIn,
)
from app.services import integration_log as integration_log_svc
from app.services import payments as payment_svc
from app.services import policies as policy_svc
from app.services import reconciliation as reconciliation_svc
from app.services import refunds as refund_svc
from app.services.common import Actor, audit, find_event_by_key
from app.services.views import (
    audit_view,
    broker_overview,
    customer_view,
    ledger_view,
    payment_view,
    policy_detail,
    policy_list_item,
    refund_view,
)

from ..deps import broker, idempotency_key, parse_uuid

router = APIRouter(prefix="/api/broker", tags=["broker"])


def _commit_idempotent(db: Session, key: str, action: Callable[[], Policy]) -> Policy:
    """Run a policy mutation and commit; if a concurrent request with the same idempotency
    key committed first, return that result instead of failing."""
    try:
        policy = action()
        db.commit()
        return policy
    except IntegrityError:
        db.rollback()
        existing = find_event_by_key(db, key)
        if existing is None:
            raise Conflict("The request conflicted with a concurrent change. Please retry.") from None
        return policy_svc.load_policy(db, existing.policy_id)


# ------------------------------------------------------------------------------ overview


@router.get("/overview")
def overview(_: Actor = Depends(broker), db: Session = Depends(get_db)):
    return broker_overview(db)


# ------------------------------------------------------------------------------ customers


@router.get("/customers")
def list_customers(
    q: str | None = Query(default=None, max_length=100),
    state: str | None = Query(default=None, max_length=2),
    _: Actor = Depends(broker),
    db: Session = Depends(get_db),
):
    stmt = select(Customer).order_by(Customer.legal_name)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Customer.legal_name).like(like), func.lower(Customer.email).like(like),
                              func.lower(Customer.contact_name).like(like), func.lower(Customer.industry).like(like)))
    if state:
        stmt = stmt.where(Customer.state == state.upper())
    customers = db.execute(stmt).scalars().all()
    balances = dict(db.execute(
        select(LedgerEntry.customer_id, func.sum(LedgerEntry.amount_cents)).group_by(LedgerEntry.customer_id)
    ).all())
    counts = dict(db.execute(select(Policy.customer_id, func.count()).group_by(Policy.customer_id)).all())
    return [{**customer_view(c), "policy_count": counts.get(c.id, 0), "balance_cents": int(balances.get(c.id, 0))}
            for c in customers]


@router.post("/customers", status_code=201)
def create_customer(body: CustomerIn, actor: Actor = Depends(broker), db: Session = Depends(get_db)):
    customer = Customer(**body.model_dump())
    db.add(customer)
    db.flush()
    audit(db, actor=actor, action="customer.created", entity_type="customer", entity_id=customer.id,
          details={"legal_name": customer.legal_name})
    db.commit()
    return customer_view(customer)


@router.get("/customers/{customer_id}")
def get_customer(customer_id: str, _: Actor = Depends(broker), db: Session = Depends(get_db)):
    customer = db.get(Customer, parse_uuid(customer_id, "customer"))
    if customer is None:
        raise NotFound("Customer not found")
    policies = db.execute(
        select(Policy).where(Policy.customer_id == customer.id)
        .options(selectinload(Policy.coverages), selectinload(Policy.customer), selectinload(Policy.product))
        .order_by(Policy.start_date.desc())
    ).scalars().all()
    entries = db.execute(
        select(LedgerEntry).where(LedgerEntry.customer_id == customer.id).order_by(LedgerEntry.recorded_at, LedgerEntry.seq)
    ).scalars().all()
    payments = db.execute(
        select(Payment).where(Payment.customer_id == customer.id).order_by(Payment.created_at.desc())
    ).scalars().all()
    number = {p.id: p.policy_number for p in policies}
    ledger = ledger_view(list(entries))
    for row in ledger:
        row["policy_number"] = number.get(parse_uuid(row["policy_id"]))
    return {
        **customer_view(customer),
        "policies": [policy_list_item(db, p) for p in policies],
        "ledger": ledger,
        "payments": [{**payment_view(p), "policy_number": number.get(p.policy_id)} for p in payments],
        "balance_cents": sum(e.amount_cents for e in entries),
    }


@router.put("/customers/{customer_id}")
def update_customer(customer_id: str, body: CustomerIn, actor: Actor = Depends(broker),
                    db: Session = Depends(get_db)):
    customer = db.get(Customer, parse_uuid(customer_id, "customer"))
    if customer is None:
        raise NotFound("Customer not found")
    before = customer_view(customer)
    for key, value in body.model_dump().items():
        setattr(customer, key, value)
    db.flush()
    after = customer_view(customer)
    changes = {k: {"from": before[k], "to": after[k]} for k in body.model_dump() if before[k] != after[k]}
    audit(db, actor=actor, action="customer.updated", entity_type="customer", entity_id=customer.id,
          details={"changes": changes})
    db.commit()
    return after


@router.post("/customers/{customer_id}/portal-access", status_code=201)
def grant_portal_access(customer_id: str, body: PortalAccessIn, actor: Actor = Depends(broker),
                        db: Session = Depends(get_db)):
    """Create a policyholder login linked to this customer (the broker shares the password out of band)."""
    customer = db.get(Customer, parse_uuid(customer_id, "customer"))
    if customer is None:
        raise NotFound("Customer not found")
    if db.execute(select(User).where(func.lower(User.email) == body.email.lower())).scalar_one_or_none():
        raise Conflict("A user with this e-mail already exists")
    user = User(email=body.email.lower(), full_name=body.full_name, role="policyholder", customer_id=customer.id,
                password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    audit(db, actor=actor, action="customer.portal_access_granted", entity_type="customer", entity_id=customer.id,
          details={"user_email": user.email})
    db.commit()
    return {"id": str(user.id), "email": user.email, "full_name": user.full_name}


@router.get("/customers/{customer_id}/portal-access")
def list_portal_access(customer_id: str, _: Actor = Depends(broker), db: Session = Depends(get_db)):
    users = db.execute(select(User).where(User.customer_id == parse_uuid(customer_id, "customer"))).scalars().all()
    return [{"id": str(u.id), "email": u.email, "full_name": u.full_name, "is_active": u.is_active} for u in users]


# ------------------------------------------------------------------------------ products


@router.get("/products")
def list_products(_: Actor = Depends(broker), db: Session = Depends(get_db)):
    products = db.execute(select(InsuranceProduct).where(InsuranceProduct.is_active)).scalars().all()
    return [{"code": p.code, "name": p.name, "description": p.description, "coverage_options": p.coverage_options}
            for p in products]


# ------------------------------------------------------------------------------ policies


@router.get("/policies")
def list_policies(
    q: str | None = Query(default=None, max_length=100),
    status: str | None = Query(default=None, pattern="^(active|cancelled|upcoming|expired)$"),
    _: Actor = Depends(broker),
    db: Session = Depends(get_db),
):
    stmt = (select(Policy).join(Customer).options(selectinload(Policy.coverages), selectinload(Policy.customer),
                                                  selectinload(Policy.product))
            .order_by(Policy.created_at.desc()))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Policy.policy_number).like(like), func.lower(Customer.legal_name).like(like)))
    items = [policy_list_item(db, p) for p in db.execute(stmt).scalars().all()]
    if status:
        items = [i for i in items if i["display_status"] == status]
    return items


@router.post("/policies", status_code=201)
def issue_policy(body: PolicyIn, actor: Actor = Depends(broker), key: str = Depends(idempotency_key),
                 db: Session = Depends(get_db)):
    k = f"issue:{key}"
    policy = _commit_idempotent(db, k, lambda: policy_svc.issue_policy(
        db, actor, customer_id=parse_uuid(body.customer_id, "customer"), product_code=body.product_code,
        start_date=body.start_date, end_date=body.end_date,
        base=policy_svc.CoverageInput(**body.base_coverage.model_dump()),
        additional=[policy_svc.CoverageInput(**c.model_dump()) for c in body.additional_coverages],
        idempotency_key=k,
    ))
    return policy_detail(db, policy, for_customer=False)


@router.get("/policies/{policy_id}")
def get_policy(policy_id: str, _: Actor = Depends(broker), db: Session = Depends(get_db)):
    policy = policy_svc.load_policy(db, parse_uuid(policy_id, "policy"))
    return policy_detail(db, policy, for_customer=False)


@router.post("/policies/{policy_id}/coverages", status_code=201)
def add_coverage(policy_id: str, body: AddCoverageIn, actor: Actor = Depends(broker),
                 key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    k = f"add-coverage:{key}"
    policy = _commit_idempotent(db, k, lambda: policy_svc.add_coverage(
        db, actor, policy_id=parse_uuid(policy_id, "policy"),
        item=policy_svc.CoverageInput(**body.coverage.model_dump()), effective_date=body.effective_date,
        reason=body.reason, idempotency_key=k,
    ))
    return policy_detail(db, policy, for_customer=False)


@router.post("/policies/{policy_id}/coverages/{coverage_id}/corrections/preview")
def preview_correction(policy_id: str, coverage_id: str, body: CorrectionPreviewIn, _: Actor = Depends(broker),
                       db: Session = Depends(get_db)):
    return policy_svc.preview_correction(
        db, policy_id=parse_uuid(policy_id, "policy"), coverage_id=parse_uuid(coverage_id, "coverage"),
        effective_date=body.effective_date, annual_premium_cents=body.annual_premium_cents,
    )


@router.post("/policies/{policy_id}/coverages/{coverage_id}/corrections", status_code=201)
def apply_correction(policy_id: str, coverage_id: str, body: CorrectionIn, actor: Actor = Depends(broker),
                     key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    k = f"correct:{key}"
    policy = _commit_idempotent(db, k, lambda: policy_svc.apply_correction(
        db, actor, policy_id=parse_uuid(policy_id, "policy"), coverage_id=parse_uuid(coverage_id, "coverage"),
        effective_date=body.effective_date, annual_premium_cents=body.annual_premium_cents, reason=body.reason,
        expected_version=body.expected_version, acknowledged_no_known_losses=body.acknowledged_no_known_losses,
        idempotency_key=k,
    ))
    return policy_detail(db, policy, for_customer=False)


@router.post("/policies/{policy_id}/cancellation/preview")
def preview_cancellation(policy_id: str, body: CancellationPreviewIn, _: Actor = Depends(broker),
                         db: Session = Depends(get_db)):
    return policy_svc.preview_cancellation(db, policy_id=parse_uuid(policy_id, "policy"),
                                           cancellation_date=body.cancellation_date)


@router.post("/policies/{policy_id}/cancellation", status_code=201)
def cancel_policy(policy_id: str, body: CancellationIn, actor: Actor = Depends(broker),
                  key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    k = f"cancel:{key}"
    pid = parse_uuid(policy_id, "policy")
    policy = _commit_idempotent(db, k, lambda: policy_svc.cancel_policy(
        db, actor, policy_id=pid, cancellation_date=body.cancellation_date, reason=body.reason,
        expected_version=body.expected_version, idempotency_key=k,
    )[0])
    refunds = []
    if body.issue_refund:
        preview = refund_svc.refund_preview(db, pid)
        if preview["refundable_cents"] > 0:
            refunds = refund_svc.request_refund(
                db, actor, policy_id=pid, amount_cents=None,
                reason=f"Unearned premium after cancellation: {body.reason}", idempotency_key=f"cancel-refund:{key}",
            )
    policy = policy_svc.load_policy(db, pid)
    return {**policy_detail(db, policy, for_customer=False), "refunds_issued": [refund_view(r) for r in refunds]}


# ------------------------------------------------------------------------------ money


@router.get("/transactions")
def transactions(
    entry_type: str | None = Query(default=None, max_length=30),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=200, ge=1, le=1000),
    _: Actor = Depends(broker),
    db: Session = Depends(get_db),
):
    stmt = (select(LedgerEntry, Policy.policy_number, Customer.legal_name)
            .join(Policy, Policy.id == LedgerEntry.policy_id).join(Customer, Customer.id == LedgerEntry.customer_id)
            .order_by(LedgerEntry.recorded_at.desc(), LedgerEntry.seq.desc()).limit(limit))
    if entry_type:
        stmt = stmt.where(LedgerEntry.entry_type == entry_type)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Policy.policy_number).like(like), func.lower(Customer.legal_name).like(like)))
    rows = db.execute(stmt).all()
    out = []
    for entry, number, name in rows:
        view = ledger_view([entry])[0]
        view.pop("running_balance_cents")
        out.append({**view, "policy_number": number, "customer_name": name})
    return out


@router.get("/payments")
def payments(_: Actor = Depends(broker), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Payment, Policy.policy_number, Customer.legal_name).join(Policy, Policy.id == Payment.policy_id)
        .join(Customer, Customer.id == Payment.customer_id).order_by(Payment.created_at.desc()).limit(500)
    ).all()
    return [{**payment_view(p), "policy_number": n, "customer_name": c} for p, n, c in rows]


@router.post("/payments/{payment_id}/refresh")
def refresh_payment(payment_id: str, actor: Actor = Depends(broker), db: Session = Depends(get_db)):
    """Broker asks the provider for the current status of a payment (no webhook needed)."""
    return payment_view(payment_svc.confirm_payment(db, actor, parse_uuid(payment_id, "payment"), source="broker_refresh"))


@router.get("/refunds")
def list_refunds(_: Actor = Depends(broker), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Refund, Policy.policy_number, Customer.legal_name).join(Policy, Policy.id == Refund.policy_id)
        .join(Customer, Customer.id == Policy.customer_id).order_by(Refund.created_at.desc())
    ).all()
    refunds = [{**refund_view(r), "policy_number": n, "customer_name": c} for r, n, c in rows]
    # Policies with a credit balance that could be refunded now.
    balances = db.execute(
        select(LedgerEntry.policy_id, func.sum(LedgerEntry.amount_cents)).group_by(LedgerEntry.policy_id)
        .having(func.sum(LedgerEntry.amount_cents) < 0)
    ).all()
    eligible = []
    for policy_id, _balance in balances:
        preview = refund_svc.refund_preview(db, policy_id)
        if preview["refundable_cents"] > 0:
            policy = db.get(Policy, policy_id)
            eligible.append({"policy_id": str(policy_id), "policy_number": policy.policy_number,
                             "customer_name": policy.customer.legal_name, **preview})
    return {"refunds": refunds, "eligible": eligible}


@router.get("/policies/{policy_id}/refunds/preview")
def refund_preview(policy_id: str, _: Actor = Depends(broker), db: Session = Depends(get_db)):
    return refund_svc.refund_preview(db, parse_uuid(policy_id, "policy"))


@router.post("/policies/{policy_id}/refunds", status_code=201)
def request_refund(policy_id: str, body: RefundIn, actor: Actor = Depends(broker),
                   key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    refunds = refund_svc.request_refund(db, actor, policy_id=parse_uuid(policy_id, "policy"),
                                        amount_cents=body.amount_cents, reason=body.reason,
                                        idempotency_key=f"refund:{key}")
    return [refund_view(r) for r in refunds]


@router.post("/refunds/{refund_id}/retry")
def retry_refund(refund_id: str, actor: Actor = Depends(broker), db: Session = Depends(get_db)):
    refund = refund_svc.execute_refund(db, parse_uuid(refund_id, "refund"), actor=actor)
    return refund_view(refund)


# ------------------------------------------------------------------------------ activity


@router.get("/policies/{policy_id}/reconciliation")
def policy_reconciliation(policy_id: str, _: Actor = Depends(broker), db: Session = Depends(get_db)):
    """Levels 1 and 2 (internal ledger, payment records). Read-only."""
    return reconciliation_svc.reconcile_policy(db, parse_uuid(policy_id, "policy"))


@router.post("/policies/{policy_id}/reconciliation/provider-check")
def policy_provider_reconciliation(policy_id: str, _: Actor = Depends(broker), db: Session = Depends(get_db)):
    """All three levels, including read-only lookups at Stripe / PayPal. Changes nothing."""
    return reconciliation_svc.reconcile_policy(db, parse_uuid(policy_id, "policy"), check_providers=True)


@router.get("/reconciliation")
def book_reconciliation(_: Actor = Depends(broker), db: Session = Depends(get_db)):
    return reconciliation_svc.reconcile_book(db)


@router.get("/integration-log")
def integration_log(
    _: Actor = Depends(broker),
    db: Session = Depends(get_db),
    provider: str | None = Query(None, max_length=20),
    operation: str | None = Query(None, max_length=60),
    status: str | None = Query(None, max_length=20),
    policy: str | None = Query(None, max_length=40),
    customer: str | None = Query(None, max_length=200),
    reference: str | None = Query(None, max_length=255),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
):
    def _start(d: date | None):
        return datetime(d.year, d.month, d.day, tzinfo=UTC) if d else None

    return integration_log_svc.list_events(
        db, provider=provider, operation=operation, status=status, policy=policy, customer=customer,
        reference=reference, date_from=_start(date_from),
        date_to=_start(date_to) + timedelta(days=1) if date_to else None,
    )


@router.get("/activity")
def activity(
    action: str | None = Query(default=None, max_length=60),
    limit: int = Query(default=200, ge=1, le=1000),
    _: Actor = Depends(broker),
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    logs = db.execute(stmt).scalars().all()
    numbers = dict(db.execute(select(Policy.id, Policy.policy_number)).all())
    users = {u.id: u for u in db.execute(select(User).where(User.id.in_({a.actor_user_id for a in logs if a.actor_user_id}))).scalars()}
    return [{**audit_view(a, users), "policy_number": numbers.get(a.policy_id)} for a in logs]


# ------------------------------------------------------------------------------ demo


@router.get("/demo/status")
def demo_status(_: Actor = Depends(broker)):
    return {"enabled": get_settings().enable_demo_reset}


@router.post("/demo/reset")
def demo_reset(actor: Actor = Depends(broker), db: Session = Depends(get_db)):
    if not get_settings().enable_demo_reset:
        raise Forbidden("Demo reset is disabled in this environment")
    from scripts.seed import seed

    db.close()
    seed(reset=True)
    return {"status": "reset"}
