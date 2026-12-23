"""Read models returned by the API. All money is integer cents; all metrics come from the DB."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import today_utc, utcnow
from app.finance import summarize
from app.models import (
    AuditLog,
    Customer,
    LedgerEntry,
    Payment,
    Policy,
    PolicyEvent,
    Refund,
    User,
)

from .common import policy_summary


def display_status(policy: Policy, today: date | None = None) -> str:
    today = today or today_utc()
    if policy.status == "cancelled":
        return "cancelled"
    if today < policy.start_date:
        return "upcoming"
    if today >= policy.end_date:
        return "expired"
    return "active"


def customer_view(c: Customer) -> dict:
    return {
        "id": str(c.id), "legal_name": c.legal_name, "industry": c.industry, "contact_name": c.contact_name,
        "email": c.email, "phone": c.phone, "address_line1": c.address_line1, "city": c.city, "state": c.state,
        "postal_code": c.postal_code, "created_at": c.created_at.isoformat(),
    }


def _revision_view(r, users: dict | None = None) -> dict:
    creator = (users or {}).get(r.created_by) if r.created_by else None
    return {
        "created_by": creator.full_name if creator else "System",
        "id": str(r.id), "revision_number": r.revision_number, "change_type": r.change_type,
        "effective_date": r.effective_date.isoformat(), "end_date": r.end_date.isoformat(),
        "annual_premium_cents": r.annual_premium_cents, "covered_days": r.covered_days,
        "premium_cents": r.premium_cents, "reason": r.reason, "calculation": r.calculation,
        "created_at": r.created_at.isoformat(),
    }


def _coverage_view(cov, today: date, users: dict | None = None) -> dict:
    cur = cov.current_revision
    in_force = cur.effective_date <= today < cur.end_date and cur.covered_days > 0
    return {
        "id": str(cov.id), "kind": cov.kind, "code": cov.code, "name": cov.name, "limit_cents": cov.limit_cents,
        "effective_date": cur.effective_date.isoformat(), "end_date": cur.end_date.isoformat(),
        "annual_premium_cents": cur.annual_premium_cents, "covered_days": cur.covered_days,
        "premium_cents": cur.premium_cents, "daily_rate": cur.calculation.get("daily_rate"),
        "in_force": in_force, "revisions": [_revision_view(r, users) for r in cov.revisions],
    }


def ledger_view(entries: list[LedgerEntry], users: dict[uuid.UUID, User] | None = None) -> list[dict]:
    running = 0
    out = []
    for e in entries:
        running += e.amount_cents
        creator = (users or {}).get(e.created_by) if e.created_by else None
        out.append({
            "id": str(e.id), "entry_type": e.entry_type, "amount_cents": e.amount_cents,
            "running_balance_cents": running, "effective_date": e.effective_date.isoformat(),
            "recorded_at": e.recorded_at.isoformat(), "description": e.description,
            "customer_explanation": e.customer_explanation, "calculation": e.calculation,
            "coverage_id": str(e.coverage_id) if e.coverage_id else None,
            "coverage_revision_id": str(e.coverage_revision_id) if e.coverage_revision_id else None,
            "related_entry_id": str(e.related_entry_id) if e.related_entry_id else None,
            "payment_id": str(e.payment_id) if e.payment_id else None,
            "refund_id": str(e.refund_id) if e.refund_id else None,
            "created_by": creator.full_name if creator else ("System" if e.created_by is None else None),
            "policy_id": str(e.policy_id),
        })
    return out


def payment_view(p: Payment) -> dict:
    return {
        "id": str(p.id), "policy_id": str(p.policy_id), "provider": p.provider, "status": p.status,
        "amount_cents": p.amount_cents, "currency": p.currency, "provider_order_id": p.provider_order_id,
        "provider_payment_id": p.provider_payment_id, "checkout_url": p.checkout_url if p.status == "pending" else None,
        "failure_reason": p.failure_reason, "is_simulated": p.is_simulated, "created_at": p.created_at.isoformat(),
        "succeeded_at": p.succeeded_at.isoformat() if p.succeeded_at else None,
    }


def refund_view(r: Refund) -> dict:
    return {
        "id": str(r.id), "policy_id": str(r.policy_id), "payment_id": str(r.payment_id), "provider": r.provider,
        "status": r.status, "amount_cents": r.amount_cents, "currency": r.currency,
        "provider_refund_id": r.provider_refund_id, "reason": r.reason, "failure_reason": r.failure_reason,
        "is_simulated": r.is_simulated, "created_at": r.created_at.isoformat(),
        "succeeded_at": r.succeeded_at.isoformat() if r.succeeded_at else None,
    }


def event_view(e: PolicyEvent, users: dict[uuid.UUID, User], *, for_customer: bool) -> dict:
    actor = users.get(e.actor_user_id) if e.actor_user_id else None
    view = {
        "id": str(e.id), "policy_id": str(e.policy_id), "event_type": e.event_type,
        "effective_date": e.effective_date.isoformat() if e.effective_date else None,
        "occurred_at": e.occurred_at.isoformat(),
        "summary": e.customer_summary if for_customer else e.summary,
        "customer_summary": e.customer_summary,
        "actor": (actor.full_name if actor else "System") if not for_customer else
                 ("Your broker" if actor and actor.role == "broker" else ("You" if actor else "System")),
    }
    if not for_customer:
        view["details"] = e.details
        view["actor_email"] = actor.email if actor else None
    return view


def _users(db: Session, ids) -> dict[uuid.UUID, User]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u for u in db.execute(select(User).where(User.id.in_(ids))).scalars()}


def policy_list_item(db: Session, policy: Policy, today: date | None = None) -> dict:
    today = today or today_utc()
    summary = policy_summary(db, policy.id)
    return {
        "id": str(policy.id), "policy_number": policy.policy_number, "customer_id": str(policy.customer_id),
        "customer_name": policy.customer.legal_name, "product_name": policy.product.name,
        "start_date": policy.start_date.isoformat(), "end_date": policy.end_date.isoformat(),
        "status": policy.status, "display_status": display_status(policy, today),
        "cancellation_effective_date": policy.cancellation_effective_date.isoformat()
        if policy.cancellation_effective_date else None,
        "coverage_count": len(policy.coverages),
        "net_premium_cents": summary.net_premium, "balance_cents": summary.balance,
        "outstanding_cents": summary.outstanding, "credit_cents": summary.credit,
    }


def policy_detail(db: Session, policy: Policy, *, for_customer: bool) -> dict:
    today = today_utc()
    entries = db.execute(
        select(LedgerEntry).where(LedgerEntry.policy_id == policy.id).order_by(LedgerEntry.recorded_at, LedgerEntry.seq)
    ).scalars().all()
    payments = db.execute(
        select(Payment).where(Payment.policy_id == policy.id).order_by(Payment.created_at.desc())
    ).scalars().all()
    refunds = db.execute(
        select(Refund).where(Refund.policy_id == policy.id).order_by(Refund.created_at.desc())
    ).scalars().all()
    events = db.execute(
        select(PolicyEvent).where(PolicyEvent.policy_id == policy.id).order_by(PolicyEvent.occurred_at.desc())
    ).scalars().all()
    users = _users(db, [e.created_by for e in entries] + [e.actor_user_id for e in events]
                   + [r.created_by for c in policy.coverages for r in c.revisions])
    summary = summarize((e.entry_type, e.amount_cents) for e in entries)
    pending_payments = sum(p.amount_cents for p in payments if p.status == "pending")
    pending_refunds = sum(r.amount_cents for r in refunds if r.status == "pending")
    detail = {
        **policy_list_item(db, policy, today),
        "lock_version": policy.lock_version,
        "cancellation_reason": policy.cancellation_reason,
        "cancelled_at": policy.cancelled_at.isoformat() if policy.cancelled_at else None,
        "customer": customer_view(policy.customer),
        "product": {"code": policy.product.code, "name": policy.product.name,
                    "description": policy.product.description,
                    "coverage_options": policy.product.coverage_options},
        "coverages": [_coverage_view(c, today, users) for c in policy.coverages],
        "financials": {**summary.as_dict(), "pending_payments_cents": pending_payments,
                       "pending_refunds_cents": pending_refunds},
        "ledger": ledger_view(list(entries), users),
        "payments": [payment_view(p) for p in payments],
        "refunds": [refund_view(r) for r in refunds],
        "timeline": [event_view(e, users, for_customer=for_customer) for e in events],
    }
    if not for_customer:
        logs = db.execute(
            select(AuditLog).where(AuditLog.policy_id == policy.id).order_by(AuditLog.created_at.desc())
        ).scalars().all()
        audit_users = _users(db, {a.actor_user_id for a in logs if a.actor_user_id})
        detail["audit"] = [audit_view(a, audit_users) for a in logs]
    return detail


def actor_display(label: str, user: User | None) -> str:
    """Human name for an audit actor: the user's name, or a readable label for system actors."""
    if user is not None:
        return user.full_name
    system = {"system:seed": "Demo data setup", "system:stripe-webhook": "Stripe (webhook)",
              "system:paypal-webhook": "PayPal (webhook)"}
    return system.get(label, "System" if label.startswith("system:") else label)


def audit_view(a: AuditLog, users: dict[uuid.UUID, User] | None = None) -> dict:
    user = (users or {}).get(a.actor_user_id) if a.actor_user_id else None
    return {
        "id": str(a.id), "actor": a.actor_label, "actor_name": actor_display(a.actor_label, user), "action": a.action,
        "entity_type": a.entity_type,
        "entity_id": a.entity_id, "policy_id": str(a.policy_id) if a.policy_id else None, "details": a.details,
        "request_id": a.request_id, "created_at": a.created_at.isoformat(),
    }


# ------------------------------------------------------------------------------ dashboards


METRIC_DEFINITIONS = {
    "active_policies": "Policies not cancelled whose term includes today (start ≤ today < end).",
    "net_written_premium_cents": (
        "Total charges plus debit adjustments, minus credit adjustments and cancellation credits, across all policies."
    ),
    "payments_collected_cents": "Total of all successful payments. Pending and failed payments are not included.",
    "outstanding_cents": "Total of all policies with a positive balance (what customers still owe).",
    "customer_credits_cents": "Total of all policies with a negative balance (credits owed back to customers, not yet refunded).",
    "refunds_issued_cents": "Total of all successful refunds.",
}


def broker_overview(db: Session) -> dict:
    today = today_utc()
    policies = db.execute(select(Policy)).scalars().all()
    balances = dict(
        db.execute(select(LedgerEntry.policy_id, func.sum(LedgerEntry.amount_cents)).group_by(LedgerEntry.policy_id)).all()
    )
    totals = summarize(db.execute(select(LedgerEntry.entry_type, LedgerEntry.amount_cents)).all())
    active = sum(1 for p in policies if display_status(p, today) == "active")
    outstanding = sum(b for b in balances.values() if b > 0)
    credits = -sum(b for b in balances.values() if b < 0)

    recent_entries = db.execute(
        select(LedgerEntry).order_by(LedgerEntry.recorded_at.desc(), LedgerEntry.seq.desc()).limit(8)
    ).scalars().all()
    policy_numbers = {p.id: (p.policy_number, p.customer_id) for p in policies}
    customer_names = dict(db.execute(select(Customer.id, Customer.legal_name)).all())
    recent_tx = []
    for e in recent_entries:
        number, cid = policy_numbers[e.policy_id]
        recent_tx.append({"id": str(e.id), "policy_id": str(e.policy_id), "policy_number": number,
                          "customer_name": customer_names.get(cid), "entry_type": e.entry_type,
                          "amount_cents": e.amount_cents, "description": e.description,
                          "effective_date": e.effective_date.isoformat(), "recorded_at": e.recorded_at.isoformat()})
    changes = db.execute(
        select(PolicyEvent).where(PolicyEvent.event_type.in_(["coverage_added", "coverage_corrected", "policy_cancelled",
                                                                 "policy_issued"]))
        .order_by(PolicyEvent.occurred_at.desc()).limit(8)
    ).scalars().all()
    recent_changes = [{"id": str(c.id), "policy_id": str(c.policy_id), "policy_number": policy_numbers[c.policy_id][0],
                       "event_type": c.event_type, "summary": c.summary, "occurred_at": c.occurred_at.isoformat()}
                      for c in changes]

    attention = []
    stale = utcnow() - timedelta(hours=1)
    pending = db.execute(select(Payment).where(Payment.status == "pending")).scalars().all()
    pending_by_policy = {p.policy_id: p for p in pending}
    failed_recent = {p.policy_id for p in db.execute(
        select(Payment).where(Payment.status == "failed", Payment.updated_at > utcnow() - timedelta(days=30))
    ).scalars()}
    pending_refund_policies = {r.policy_id for r in db.execute(select(Refund).where(Refund.status.in_(["pending", "failed"]))).scalars()}
    for p in policies:
        bal = balances.get(p.id, 0)
        reasons = []
        if bal > 0 and p.status == "active":
            reasons.append("outstanding_balance")
        if bal < 0:
            reasons.append("credit_to_refund")
        if p.id in failed_recent and bal > 0:
            reasons.append("payment_failed")
        if p.id in pending_by_policy and pending_by_policy[p.id].created_at < stale:
            reasons.append("payment_pending")
        if p.id in pending_refund_policies:
            reasons.append("refund_needs_attention")
        if reasons:
            number, cid = policy_numbers[p.id]
            attention.append({"policy_id": str(p.id), "policy_number": number, "customer_name": customer_names.get(cid),
                              "balance_cents": bal, "reasons": reasons})
    attention.sort(key=lambda a: -abs(a["balance_cents"]))
    return {
        "metrics": {
            "active_policies": active,
            "total_policies": len(policies),
            "net_written_premium_cents": totals.net_premium,
            "gross_charges_cents": totals.charges + totals.debit_adjustments,
            "payments_collected_cents": totals.payments,
            "outstanding_cents": outstanding,
            "customer_credits_cents": credits,
            "refunds_issued_cents": totals.refunds,
        },
        "definitions": METRIC_DEFINITIONS,
        "recent_transactions": recent_tx,
        "recent_changes": recent_changes,
        "attention": attention,
    }
