"""Policy lifecycle: issue, add coverage, correct, cancel.

Transaction pattern for every mutation:
  1. return the original result if the idempotency key was already used;
  2. lock the policy row (SELECT ... FOR UPDATE);
  3. if the caller previewed the change, check ``expected_version`` still matches;
  4. run the pure finance calculation;
  5. append revision + ledger entry + policy event + audit log; bump lock_version;
  6. the caller commits once (all-or-nothing).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.clock import utcnow
from app.core.errors import BusinessRuleError, Conflict, NotFound
from app.finance import (
    CoverageForCancellation,
    CoverageTerms,
    EntryType,
    FinanceError,
    calculate_cancellation,
    calculate_correction,
    format_usd,
    period_premium,
)
from app.finance.premium import validate_coverage_effective_date, validate_policy_term
from app.finance.refunds import RefundablePayment, allocate_refund
from app.models import Coverage, CoverageRevision, Customer, InsuranceProduct, Payment, Policy, Refund

from .common import (
    Actor,
    add_event,
    audit,
    bump_version,
    coverage_position,
    find_event_by_key,
    lock_policy,
    original_charge,
    policy_summary,
    post_entry,
)


@dataclass(frozen=True)
class CoverageInput:
    code: str
    limit_cents: int | None = None
    annual_premium_cents: int | None = None


def _long(d: date) -> str:
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def get_product(db: Session, code: str) -> InsuranceProduct:
    product = db.execute(select(InsuranceProduct).where(InsuranceProduct.code == code)).scalar_one_or_none()
    if product is None or not product.is_active:
        raise NotFound("Insurance product not found")
    return product


def _option(product: InsuranceProduct, code: str, kind: str) -> dict:
    for opt in product.coverage_options:
        if opt["code"] == code:
            if opt["kind"] != kind:
                raise BusinessRuleError(f"Coverage '{code}' is a {opt['kind']} coverage, not {kind}")
            return opt
    raise BusinessRuleError(f"Coverage '{code}' is not offered by {product.name}")


def load_policy(db: Session, policy_id: uuid.UUID) -> Policy:
    policy = db.execute(
        select(Policy)
        .where(Policy.id == policy_id)
        .options(
            selectinload(Policy.coverages).selectinload(Coverage.revisions),
            selectinload(Policy.customer),
            selectinload(Policy.product),
        )
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if policy is None:
        raise NotFound("Policy not found")
    return policy


def _require_active(policy: Policy) -> None:
    if policy.status == "cancelled":
        raise BusinessRuleError("This policy is cancelled; its coverage can no longer be changed",
                                code="policy_cancelled")


def _check_version(policy: Policy, expected_version: int | None) -> None:
    if expected_version is not None and expected_version != policy.lock_version:
        raise Conflict(
            "The policy changed since you previewed this action. Please review the new preview.",
            code="stale_preview",
            details={"current_version": policy.lock_version},
        )


def _add_coverage_row(
    db: Session,
    *,
    policy: Policy,
    product: InsuranceProduct,
    item: CoverageInput,
    kind: str,
    effective_date: date,
    reason: str,
    actor: Actor,
    event_id: uuid.UUID,
    now: datetime,
) -> tuple[Coverage, int]:
    opt = _option(product, item.code, kind)
    limit = item.limit_cents or opt["default_limit_cents"]
    annual = item.annual_premium_cents or opt["default_annual_premium_cents"]
    if limit <= 0 or annual <= 0:
        raise BusinessRuleError("Coverage limit and annual premium must be positive")
    coverage = Coverage(
        policy_id=policy.id, kind=kind, code=item.code, name=opt["name"], limit_cents=limit,
        created_by=actor.user_id, created_at=now,
    )
    db.add(coverage)
    db.flush()
    calc = period_premium(annual, effective_date, policy.end_date)
    if calc.premium_cents <= 0:
        # Guarantees every coverage has an original charge that later adjustments can reference.
        raise BusinessRuleError("The premium for this coverage period would be $0.00")
    revision = CoverageRevision(
        coverage_id=coverage.id, revision_number=1, change_type="initial",
        effective_date=effective_date, end_date=policy.end_date, annual_premium_cents=annual,
        covered_days=calc.days, premium_cents=calc.premium_cents, calculation=calc.as_dict(),
        reason=reason, created_by=actor.user_id, created_at=now,
    )
    db.add(revision)
    db.flush()
    what = "Initial premium" if kind == "base" else "Additional coverage premium"
    post_entry(
        db, policy=policy, entry_type=EntryType.CHARGE, amount_cents=calc.premium_cents,
        effective_date=effective_date, actor=actor, recorded_at=now,
        description=f"{what} — {coverage.name} ({calc.days} days)",
        customer_explanation=(
            f"{coverage.name} coverage from {_long(effective_date)} until {_long(policy.end_date)} "
            f"(end date not included): {calc.days} days at {format_usd(annual)} per year. {calc.formula}."
        ),
        calculation=calc.as_dict(), coverage_id=coverage.id, coverage_revision_id=revision.id,
        policy_event_id=event_id,
    )
    return coverage, calc.premium_cents


# ------------------------------------------------------------------------------ issue


def issue_policy(
    db: Session,
    actor: Actor,
    *,
    customer_id: uuid.UUID,
    product_code: str,
    start_date: date,
    end_date: date,
    base: CoverageInput,
    additional: list[CoverageInput] | None = None,
    idempotency_key: str | None = None,
    now: datetime | None = None,
) -> Policy:
    if (existing := find_event_by_key(db, idempotency_key)) is not None:
        return load_policy(db, existing.policy_id)
    now = now or utcnow()
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFound("Customer not found")
    product = get_product(db, product_code)
    validate_policy_term(start_date, end_date)
    codes = [base.code] + [c.code for c in additional or []]
    if len(codes) != len(set(codes)):
        raise BusinessRuleError("Each coverage can only be added once per policy")

    seq = db.execute(select(func.nextval("policy_number_seq"))).scalar_one()
    policy = Policy(
        policy_number=f"PD-{start_date.year}-{seq:06d}", customer_id=customer.id, product_id=product.id,
        start_date=start_date, end_date=end_date, status="active", created_by=actor.user_id, created_at=now,
    )
    db.add(policy)
    db.flush()
    event = add_event(
        db, policy=policy, event_type="policy_issued", actor=actor, effective_date=start_date,
        summary=f"Policy {policy.policy_number} issued for {customer.legal_name}",
        customer_summary=f"Your {product.name} policy was issued, covering {_long(start_date)} to {_long(end_date)}.",
        idempotency_key=idempotency_key, occurred_at=now,
    )
    total = 0
    _, p = _add_coverage_row(db, policy=policy, product=product, item=base, kind="base", effective_date=start_date,
                             reason="Policy issued", actor=actor, event_id=event.id, now=now)
    total += p
    for item in additional or []:
        _, p = _add_coverage_row(db, policy=policy, product=product, item=item, kind="additional",
                                 effective_date=start_date, reason="Included at issuance", actor=actor,
                                 event_id=event.id, now=now)
        total += p
    event.details = {"total_premium_cents": total, "policy_number": policy.policy_number}
    audit(db, actor=actor, action="policy.issued", entity_type="policy", entity_id=policy.id, policy_id=policy.id,
          details={"policy_number": policy.policy_number, "total_premium_cents": total}, at=now)
    db.flush()
    return load_policy(db, policy.id)


# ------------------------------------------------------------------------------ add coverage


def add_coverage(
    db: Session,
    actor: Actor,
    *,
    policy_id: uuid.UUID,
    item: CoverageInput,
    effective_date: date,
    reason: str,
    idempotency_key: str | None = None,
    now: datetime | None = None,
) -> Policy:
    if (existing := find_event_by_key(db, idempotency_key)) is not None:
        return load_policy(db, existing.policy_id)
    now = now or utcnow()
    policy = lock_policy(db, policy_id)
    _require_active(policy)
    validate_coverage_effective_date(effective_date, policy.start_date, policy.end_date)
    product = db.get(InsuranceProduct, policy.product_id)
    if db.execute(select(Coverage.id).where(Coverage.policy_id == policy.id, Coverage.code == item.code)).first():
        raise BusinessRuleError("This coverage is already on the policy; correct it instead of adding it again")
    name = _option(product, item.code, "additional")["name"]
    event = add_event(
        db, policy=policy, event_type="coverage_added", actor=actor, effective_date=effective_date,
        summary=f"Added {name} effective {effective_date.isoformat()}",
        customer_summary=f"{name} was added to your policy starting {_long(effective_date)}.",
        idempotency_key=idempotency_key, occurred_at=now,
    )
    coverage, premium = _add_coverage_row(db, policy=policy, product=product, item=item, kind="additional",
                                          effective_date=effective_date, reason=reason, actor=actor,
                                          event_id=event.id, now=now)
    event.details = {"coverage_id": str(coverage.id), "premium_cents": premium}
    bump_version(policy)
    audit(db, actor=actor, action="coverage.added", entity_type="coverage", entity_id=coverage.id,
          policy_id=policy.id, details={"code": item.code, "effective_date": effective_date.isoformat(),
                                        "premium_cents": premium, "reason": reason}, at=now)
    db.flush()
    return load_policy(db, policy.id)


# ------------------------------------------------------------------------------ corrections


def _coverage(policy: Policy, coverage_id: uuid.UUID) -> Coverage:
    for cov in policy.coverages:
        if cov.id == coverage_id:
            return cov
    raise NotFound("Coverage not found on this policy")


def _correction(db: Session, policy: Policy, coverage: Coverage, effective_date: date,
                annual_premium_cents: int | None):
    current = coverage.current_revision
    original = CoverageTerms(current.effective_date, current.end_date, current.annual_premium_cents)
    revised = CoverageTerms(effective_date, current.end_date, annual_premium_cents or current.annual_premium_cents)
    if coverage.kind == "base":
        # Correcting the base coverage start date corrects the policy start date.
        validate_policy_term(effective_date, policy.end_date)
        others = [c.current_revision.effective_date for c in policy.coverages if c.kind == "additional"]
        if others and effective_date > min(others):
            raise FinanceError("the policy cannot start after one of its additional coverages starts")
    else:
        validate_coverage_effective_date(effective_date, policy.start_date, policy.end_date)
    position = coverage_position(db, coverage.id)
    return calculate_correction(original, revised, position)


#: Shown to the broker and stored with the revision when coverage is extended backwards.
LOSS_ACKNOWLEDGMENT = ("I confirm that the required checks for known losses during the additional "
                       "coverage period have been completed.")


def _extends_backwards(coverage: Coverage, effective_date: date) -> bool:
    return effective_date < coverage.current_revision.effective_date


def preview_correction(db: Session, *, policy_id: uuid.UUID, coverage_id: uuid.UUID, effective_date: date,
                       annual_premium_cents: int | None = None) -> dict:
    policy = load_policy(db, policy_id)
    _require_active(policy)
    coverage = _coverage(policy, coverage_id)
    result = _correction(db, policy, coverage, effective_date, annual_premium_cents)
    summary = policy_summary(db, policy.id)
    return {
        "policy_id": str(policy.id),
        "coverage_id": str(coverage.id),
        "coverage_name": coverage.name,
        "expected_version": policy.lock_version,
        **result.as_dict(),
        "balance_before_cents": summary.balance,
        "balance_after_cents": summary.balance + result.adjustment_cents,
        "explanation": result.explanation(coverage.name),
        "current_revision_number": coverage.current_revision.revision_number,
        "requires_loss_acknowledgment": _extends_backwards(coverage, effective_date),
        "loss_acknowledgment_text": LOSS_ACKNOWLEDGMENT,
    }


def apply_correction(
    db: Session,
    actor: Actor,
    *,
    policy_id: uuid.UUID,
    coverage_id: uuid.UUID,
    effective_date: date,
    reason: str,
    annual_premium_cents: int | None = None,
    expected_version: int | None = None,
    acknowledged_no_known_losses: bool = False,
    idempotency_key: str | None = None,
    now: datetime | None = None,
) -> Policy:
    if (existing := find_event_by_key(db, idempotency_key)) is not None:
        return load_policy(db, existing.policy_id)
    if not reason or not reason.strip():
        raise BusinessRuleError("A reason is required for every correction")
    now = now or utcnow()
    lock_policy(db, policy_id)
    policy = load_policy(db, policy_id)
    _require_active(policy)
    _check_version(policy, expected_version)
    coverage = _coverage(policy, coverage_id)
    retroactive = _extends_backwards(coverage, effective_date)
    if retroactive and not acknowledged_no_known_losses:
        raise BusinessRuleError(
            "Moving the effective date earlier extends coverage backwards. Confirm the known-loss check first.",
            code="loss_acknowledgment_required",
        )
    result = _correction(db, policy, coverage, effective_date, annual_premium_cents)
    current = coverage.current_revision
    explanation = result.explanation(coverage.name)
    ack = {"loss_acknowledgment": LOSS_ACKNOWLEDGMENT} if retroactive else {}
    balance_before = policy_summary(db, policy.id).balance

    event = add_event(
        db, policy=policy, event_type="coverage_corrected", actor=actor, effective_date=effective_date,
        summary=(f"Corrected {coverage.name}: effective {result.original.effective_date.isoformat()} → "
                 f"{effective_date.isoformat()}, adjustment {format_usd(result.adjustment_cents, signed=True)}"),
        customer_summary=explanation, idempotency_key=idempotency_key, occurred_at=now,
        details={**result.as_dict(), "reason": reason, "coverage_id": str(coverage.id)},
    )
    revision = CoverageRevision(
        coverage_id=coverage.id, revision_number=current.revision_number + 1, supersedes_revision_id=current.id,
        change_type="correction", effective_date=result.revised.effective_date, end_date=result.revised.end_date,
        annual_premium_cents=result.revised.annual_premium_cents, covered_days=result.revised.days,
        premium_cents=result.revised_calc.premium_cents,
        calculation={**result.as_dict(), "explanation": explanation, "previous_revision_id": str(current.id),
                     "balance_before_cents": balance_before,
                     "balance_after_cents": balance_before + result.adjustment_cents, **ack},
        reason=reason.strip(), created_by=actor.user_id, created_at=now,
    )
    db.add(revision)
    db.flush()
    if result.entry_type is not None:
        charge = original_charge(db, coverage.id)
        post_entry(
            db, policy=policy, entry_type=result.entry_type, amount_cents=result.adjustment_cents,
            effective_date=effective_date, actor=actor, recorded_at=now,
            description=(f"Effective date correction — {coverage.name} "
                         f"({result.original.days} → {result.revised.days} days)"),
            customer_explanation=explanation,
            calculation={**result.as_dict(), "reason": reason.strip()},
            coverage_id=coverage.id, coverage_revision_id=revision.id,
            related_entry_id=charge.id if charge else None, policy_event_id=event.id,
        )
    if coverage.kind == "base":
        policy.start_date = effective_date
    bump_version(policy)
    audit(db, actor=actor, action="coverage.corrected", entity_type="coverage", entity_id=coverage.id,
          policy_id=policy.id, details={**result.as_dict(), "reason": reason.strip(),
                                        "revision_number": revision.revision_number,
                                        "balance_before_cents": balance_before,
                                        "balance_after_cents": balance_before + result.adjustment_cents, **ack},
          at=now)
    db.flush()
    return load_policy(db, policy.id)


# ------------------------------------------------------------------------------ cancellation


def refundable_payments(db: Session, policy_id: uuid.UUID) -> tuple[list[RefundablePayment], int]:
    """Successful payments with their already-refunded (succeeded + pending) amounts, and the
    total of pending refunds on the policy."""
    payments = db.execute(
        select(Payment).where(Payment.policy_id == policy_id, Payment.status == "succeeded")
    ).scalars().all()
    refunds = db.execute(select(Refund).where(Refund.policy_id == policy_id)).scalars().all()
    by_payment: dict[uuid.UUID, int] = {}
    pending = 0
    for r in refunds:
        if r.status in ("succeeded", "pending"):
            by_payment[r.payment_id] = by_payment.get(r.payment_id, 0) + r.amount_cents
        if r.status == "pending":
            pending += r.amount_cents
    result = [
        RefundablePayment(str(p.id), p.provider, p.amount_cents, by_payment.get(p.id, 0), p.succeeded_at)
        for p in payments
    ]
    return result, pending


def _cancellation(db: Session, policy: Policy, cancellation_date: date):
    coverages = [
        CoverageForCancellation(
            coverage_id=str(c.id), name=c.name,
            terms=CoverageTerms(c.current_revision.effective_date, c.current_revision.end_date,
                                c.current_revision.annual_premium_cents),
            premium_position_cents=coverage_position(db, c.id),
        )
        for c in policy.coverages
    ]
    payments, pending_refunds = refundable_payments(db, policy.id)
    return calculate_cancellation(
        cancellation_date=cancellation_date, policy_start=policy.start_date, policy_end=policy.end_date,
        coverages=coverages, balance_cents=policy_summary(db, policy.id).balance,
        pending_refunds_cents=pending_refunds, payments=payments,
    )


def _pending_payment_count(db: Session, policy_id: uuid.UUID) -> int:
    return db.execute(
        select(func.count()).select_from(Payment).where(Payment.policy_id == policy_id, Payment.status == "pending")
    ).scalar_one()


def preview_cancellation(db: Session, *, policy_id: uuid.UUID, cancellation_date: date) -> dict:
    policy = load_policy(db, policy_id)
    _require_active(policy)
    result = _cancellation(db, policy, cancellation_date)
    pending = _pending_payment_count(db, policy.id)
    payments, _ = refundable_payments(db, policy.id)
    by_id = {p.payment_id: p for p in payments}
    allocation = (allocate_refund(result.refund.refundable_cents, payments)
                  if result.refund.refundable_cents > 0 else [])
    return {
        "policy_id": str(policy.id),
        "expected_version": policy.lock_version,
        **result.as_dict(),
        # Where an automatic refund would go: newest successful payment first, original provider.
        "refund_allocation": [
            {"payment_id": a.payment_id, "provider": a.provider, "amount_cents": a.amount_cents,
             "payment_amount_cents": by_id[a.payment_id].amount_cents,
             "already_refunded_cents": by_id[a.payment_id].refunded_cents,
             "paid_at": by_id[a.payment_id].succeeded_at.isoformat() if by_id[a.payment_id].succeeded_at else None}
            for a in allocation
        ],
        "pending_payments": pending,
        "warnings": (["A payment is still in progress. If it completes after cancellation it will "
                      "appear as a credit that can be refunded."] if pending else []),
    }


def cancel_policy(
    db: Session,
    actor: Actor,
    *,
    policy_id: uuid.UUID,
    cancellation_date: date,
    reason: str,
    expected_version: int | None = None,
    idempotency_key: str | None = None,
    now: datetime | None = None,
) -> tuple[Policy, dict]:
    if (existing := find_event_by_key(db, idempotency_key)) is not None:
        return load_policy(db, existing.policy_id), existing.details
    if not reason or not reason.strip():
        raise BusinessRuleError("A cancellation reason is required")
    now = now or utcnow()
    lock_policy(db, policy_id)
    policy = load_policy(db, policy_id)
    if policy.status == "cancelled":
        raise Conflict("This policy is already cancelled", code="already_cancelled")
    _check_version(policy, expected_version)
    result = _cancellation(db, policy, cancellation_date)
    details = result.as_dict()
    event = add_event(
        db, policy=policy, event_type="policy_cancelled", actor=actor, effective_date=cancellation_date,
        summary=(f"Policy cancelled effective {cancellation_date.isoformat()}; unearned premium "
                 f"{format_usd(result.total_credit_cents)} credited"),
        customer_summary=details["explanation"], idempotency_key=idempotency_key, occurred_at=now,
        details={**details, "reason": reason.strip()},
    )
    for line in result.lines:
        coverage = _coverage(policy, uuid.UUID(line.coverage_id))
        current = coverage.current_revision
        revision = CoverageRevision(
            coverage_id=coverage.id, revision_number=current.revision_number + 1, supersedes_revision_id=current.id,
            change_type="cancellation", effective_date=current.effective_date, end_date=line.new_end_date,
            annual_premium_cents=current.annual_premium_cents, covered_days=line.used_days,
            premium_cents=line.earned.premium_cents, calculation=line.as_dict(), reason=reason.strip(),
            created_by=actor.user_id, created_at=now,
        )
        db.add(revision)
        db.flush()
        if line.credit_cents > 0:
            charge = original_charge(db, coverage.id)
            post_entry(
                db, policy=policy, entry_type=EntryType.CANCELLATION_CREDIT, amount_cents=-line.credit_cents,
                effective_date=cancellation_date, actor=actor, recorded_at=now,
                description=f"Cancellation credit — {coverage.name} ({line.unused_days} unused days)",
                customer_explanation=(
                    f"{coverage.name} was cancelled effective {_long(cancellation_date)}. You were charged "
                    f"{format_usd(line.premium_position_cents)} and used {line.used_days} days "
                    f"({line.earned.formula}), so {format_usd(line.credit_cents)} of unused premium is credited back."
                ),
                calculation=line.as_dict(), coverage_id=coverage.id, coverage_revision_id=revision.id,
                related_entry_id=charge.id if charge else None, policy_event_id=event.id,
            )
    policy.status = "cancelled"
    policy.cancellation_effective_date = cancellation_date
    policy.cancellation_reason = reason.strip()
    policy.cancelled_at = now
    bump_version(policy)
    audit(db, actor=actor, action="policy.cancelled", entity_type="policy", entity_id=policy.id, policy_id=policy.id,
          details={"cancellation_date": cancellation_date.isoformat(), "reason": reason.strip(),
                   "total_credit_cents": result.total_credit_cents,
                   "refundable_cents": result.refund.refundable_cents}, at=now)
    db.flush()
    return load_policy(db, policy.id), details
