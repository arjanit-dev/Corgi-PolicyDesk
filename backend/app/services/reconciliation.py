"""Financial reconciliation. Read-only: it recomputes and compares, and never writes.

Three levels, each answering a different question:

* Level 1, internal ledger: does the ledger agree with itself and with the coverage
  revisions? (category formula, per-coverage premium position, revision deltas,
  adjustment references, net written premium)
* Level 2, payment records: does every successful payment and refund have exactly one
  matching ledger entry, with the right amount, currency, policy and provider reference?
* Level 3, external provider: does Stripe / PayPal still hold the same status, amount
  and currency for each provider-backed payment and refund? This one calls the providers'
  read-only lookup endpoints, so it only runs when a broker asks for it.

A check is only reported as ``reconciled`` after the comparison has actually been made.
"""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.clock import utcnow
from app.core.errors import BusinessRuleError, NotFound
from app.finance import format_usd
from app.finance.ledger import PREMIUM_TYPES, SIGN, EntryType
from app.integrations import get_provider
from app.integrations.base import ProviderUnavailable
from app.models import Coverage, Customer, LedgerEntry, Payment, Policy, Refund

RECONCILED = "reconciled"
DISCREPANCY = "discrepancy"
PENDING = "pending_verification"
UNAVAILABLE = "provider_unavailable"
NOT_CONFIGURED = "not_configured"
SIMULATED = "simulated"
NOT_RUN = "not_run"
NOTHING_TO_VERIFY = "nothing_to_verify"


@dataclass
class Check:
    id: str
    label: str
    status: str
    expected_cents: int | None = None
    actual_cents: int | None = None
    explanation: str = ""
    related: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        diff = None
        if self.expected_cents is not None and self.actual_cents is not None:
            diff = self.actual_cents - self.expected_cents
        return {"id": self.id, "label": self.label, "status": self.status, "expected_cents": self.expected_cents,
                "actual_cents": self.actual_cents, "difference_cents": diff, "explanation": self.explanation,
                "related": self.related}


def _ok(cond: bool) -> str:
    return RECONCILED if cond else DISCREPANCY


def _ref(kind: str, obj_id, label: str) -> dict:
    return {"kind": kind, "id": str(obj_id), "label": label}


def _load(db: Session, policy_id: uuid.UUID):
    policy = db.execute(
        select(Policy).where(Policy.id == policy_id)
        .options(selectinload(Policy.coverages).selectinload(Coverage.revisions))
    ).scalar_one_or_none()
    if policy is None:
        raise NotFound("Policy not found")
    entries = db.execute(
        select(LedgerEntry).where(LedgerEntry.policy_id == policy_id).order_by(LedgerEntry.seq)
    ).scalars().all()
    payments = db.execute(select(Payment).where(Payment.policy_id == policy_id)).scalars().all()
    refunds = db.execute(select(Refund).where(Refund.policy_id == policy_id)).scalars().all()
    return policy, entries, payments, refunds


# ------------------------------------------------------------------------------ level 1


def _level1(policy: Policy, entries: list[LedgerEntry]) -> tuple[list[Check], dict]:
    checks: list[Check] = []
    known = {t.value for t in EntryType}
    magnitudes = {t.value: 0 for t in EntryType}
    bad_sign: list[LedgerEntry] = []
    for e in entries:
        if e.entry_type not in known:
            continue
        if e.amount_cents == 0 or (e.amount_cents > 0) != (SIGN[EntryType(e.entry_type)] > 0) or e.currency != "USD":
            bad_sign.append(e)
        magnitudes[e.entry_type] += abs(e.amount_cents)
    unknown = [e for e in entries if e.entry_type not in known]
    ledger_sum = sum(e.amount_cents for e in entries)
    formula = (magnitudes["charge"] + magnitudes["debit_adjustment"] - magnitudes["credit_adjustment"]
               - magnitudes["cancellation_credit"] - magnitudes["payment"] + magnitudes["refund"])
    totals = {
        "charges_cents": magnitudes["charge"], "debit_adjustments_cents": magnitudes["debit_adjustment"],
        "credit_adjustments_cents": magnitudes["credit_adjustment"],
        "cancellation_credits_cents": magnitudes["cancellation_credit"],
        "payments_cents": magnitudes["payment"], "refunds_cents": magnitudes["refund"],
        "net_written_premium_cents": magnitudes["charge"] + magnitudes["debit_adjustment"]
        - magnitudes["credit_adjustment"] - magnitudes["cancellation_credit"],
        "ledger_balance_cents": ledger_sum, "entry_count": len(entries),
    }

    checks.append(Check(
        "ledger_formula", "Ledger balance equals the accounting formula", _ok(formula == ledger_sum and not unknown),
        expected_cents=formula, actual_cents=ledger_sum,
        explanation=("Charges + debit adjustments − credit adjustments − cancellation credits − payments + refunds "
                     f"= {format_usd(formula, signed=True)}; sum of all {len(entries)} posted entries "
                     f"= {format_usd(ledger_sum, signed=True)}."
                     + (f" {len(unknown)} entries have an unknown type." if unknown else "")),
    ))
    by_type = Counter(e.entry_type for e in entries)
    checks.append(Check(
        "categories_exclusive", "Every entry is counted in exactly one category",
        _ok(sum(by_type[t] for t in known) == len(entries)),
        expected_cents=None, actual_cents=None,
        explanation=", ".join(f"{t.replace('_', ' ')}: {by_type[t]}" for t in sorted(known) if by_type[t]) or "No entries.",
    ))
    checks.append(Check(
        "signs_and_currency", "Every entry has the right sign and currency (USD)", _ok(not bad_sign),
        explanation=("All entries follow the sign convention." if not bad_sign
                     else f"{len(bad_sign)} entries break the sign or currency rule."),
        related=[_ref("ledger_entry", e.id, e.description) for e in bad_sign],
    ))

    # Per coverage: ledger position vs latest revision, and each revision's delta posted once.
    entries_by_revision: dict[uuid.UUID, list[LedgerEntry]] = defaultdict(list)
    for e in entries:
        if e.coverage_revision_id:
            entries_by_revision[e.coverage_revision_id].append(e)
    premium_types = {t.value for t in PREMIUM_TYPES}
    revision_total = 0
    for cov in policy.coverages:
        position = sum(e.amount_cents for e in entries if e.coverage_id == cov.id and e.entry_type in premium_types)
        current = cov.revisions[-1]
        revision_total += current.premium_cents
        checks.append(Check(
            f"coverage_position:{cov.code}", f"{cov.name}: ledger premium equals the latest revision",
            _ok(position == current.premium_cents), expected_cents=current.premium_cents, actual_cents=position,
            explanation=(f"Revision {current.revision_number} ({current.change_type}) recognises "
                         f"{format_usd(current.premium_cents)}; the charge plus adjustments on the ledger total "
                         f"{format_usd(position)}."),
            related=[_ref("coverage", cov.id, cov.name)],
        ))
        problems: list[str] = []
        charge = next((e for e in entries if e.coverage_id == cov.id and e.entry_type == "charge"), None)
        previous = 0
        for rev in cov.revisions:
            posted = entries_by_revision.get(rev.id, [])
            delta = rev.premium_cents - previous
            if len(posted) > 1:
                problems.append(f"revision {rev.revision_number} is posted {len(posted)} times")
            amount = posted[0].amount_cents if posted else 0
            if amount != delta:
                problems.append(f"revision {rev.revision_number} should post {format_usd(delta, signed=True)}, "
                                f"ledger has {format_usd(amount, signed=True)}")
            for e in posted:
                if e.entry_type != "charge" and (charge is None or e.related_entry_id != charge.id):
                    problems.append(f"the entry for revision {rev.revision_number} does not reference the original charge")
            previous = rev.premium_cents
        checks.append(Check(
            f"revision_chain:{cov.code}", f"{cov.name}: each revision is posted once as the difference",
            _ok(not problems),
            explanation=("; ".join(problems) if problems else
                         f"{len(cov.revisions)} revision(s); every change posted exactly its difference against the "
                         "previous revision, referencing the original charge."),
            related=[_ref("coverage", cov.id, cov.name)],
        ))
    checks.append(Check(
        "net_written_premium", "Net written premium equals the sum of current coverage premiums",
        _ok(totals["net_written_premium_cents"] == revision_total),
        expected_cents=revision_total, actual_cents=totals["net_written_premium_cents"],
        explanation="Charges + debit adjustments − credit adjustments − cancellation credits, against the "
                    "premium of each coverage's latest revision.",
    ))
    return checks, totals


# ------------------------------------------------------------------------------ level 2


def _level2(entries: list[LedgerEntry], payments: list[Payment], refunds: list[Refund]) -> tuple[list[Check], dict]:
    checks: list[Check] = []
    pay_entries: dict[uuid.UUID, list[LedgerEntry]] = defaultdict(list)
    ref_entries: dict[uuid.UUID, list[LedgerEntry]] = defaultdict(list)
    for e in entries:
        if e.entry_type == "payment" and e.payment_id:
            pay_entries[e.payment_id].append(e)
        if e.entry_type == "refund" and e.refund_id:
            ref_entries[e.refund_id].append(e)

    issues: list[tuple[str, Payment | Refund]] = []
    for p in payments:
        posted = pay_entries.get(p.id, [])
        label = f"{p.provider} payment {format_usd(p.amount_cents)}"
        if p.status == "succeeded":
            if not posted:
                issues.append((f"{label} succeeded but has no ledger entry", p))
            elif len(posted) > 1:
                issues.append((f"{label} is posted {len(posted)} times", p))
            elif posted[0].amount_cents != -p.amount_cents:
                issues.append((f"{label} is posted as {format_usd(posted[0].amount_cents, signed=True)}", p))
            if not p.is_simulated and not p.provider_payment_id:
                issues.append((f"{label} succeeded without a provider transaction reference", p))
        elif posted:
            issues.append((f"{label} is {p.status} but has a ledger entry", p))
        if p.currency != "USD":
            issues.append((f"{label} is in {p.currency}", p))
    succeeded_payments = sum(p.amount_cents for p in payments if p.status == "succeeded")
    ledger_payments = -sum(e.amount_cents for e in entries if e.entry_type == "payment")
    checks.append(Check(
        "payments_match_ledger", "Successful payments match payment ledger entries",
        _ok(succeeded_payments == ledger_payments and not issues),
        expected_cents=succeeded_payments, actual_cents=ledger_payments,
        explanation=("; ".join(i for i, _ in issues) if issues else
                     f"{sum(1 for p in payments if p.status == 'succeeded')} successful payment(s), each posted once "
                     "with the same amount; pending, failed and canceled payments have no ledger entry."),
        related=[_ref("payment", o.id, i) for i, o in issues],
    ))

    r_issues: list[tuple[str, Refund]] = []
    by_payment: dict[uuid.UUID, int] = defaultdict(int)
    pay_by_id = {p.id: p for p in payments}
    for r in refunds:
        posted = ref_entries.get(r.id, [])
        label = f"{r.provider} refund {format_usd(r.amount_cents)}"
        if r.status in ("succeeded", "pending"):
            by_payment[r.payment_id] += r.amount_cents
        if r.status == "succeeded":
            if not posted:
                r_issues.append((f"{label} succeeded but has no ledger entry", r))
            elif len(posted) > 1:
                r_issues.append((f"{label} is posted {len(posted)} times", r))
            elif posted[0].amount_cents != r.amount_cents:
                r_issues.append((f"{label} is posted as {format_usd(posted[0].amount_cents, signed=True)}", r))
            if not r.is_simulated and not r.provider_refund_id:
                r_issues.append((f"{label} succeeded without a provider refund reference", r))
        elif posted:
            r_issues.append((f"{label} is {r.status} but has a ledger entry", r))
        original = pay_by_id.get(r.payment_id)
        if original is None or original.policy_id != r.policy_id:
            r_issues.append((f"{label} is linked to a payment on another policy", r))
        elif original.provider != r.provider:
            r_issues.append((f"{label} was sent to a different provider than the original payment", r))
    for pid, total in by_payment.items():
        p = pay_by_id.get(pid)
        if p is not None and total > p.amount_cents:
            r_issues.append((f"refunds against the {format_usd(p.amount_cents)} payment total {format_usd(total)}", p))
    succeeded_refunds = sum(r.amount_cents for r in refunds if r.status == "succeeded")
    ledger_refunds = sum(e.amount_cents for e in entries if e.entry_type == "refund")
    checks.append(Check(
        "refunds_match_ledger", "Successful refunds match refund ledger entries",
        _ok(succeeded_refunds == ledger_refunds and not r_issues),
        expected_cents=succeeded_refunds, actual_cents=ledger_refunds,
        explanation=("; ".join(i for i, _ in r_issues) if r_issues else
                     f"{sum(1 for r in refunds if r.status == 'succeeded')} successful refund(s), each posted once; "
                     "no payment is refunded beyond its original amount; every refund went back through the "
                     "provider of its original payment."),
        related=[_ref("refund" if isinstance(o, Refund) else "payment", o.id, i) for i, o in r_issues],
    ))
    totals = {
        "succeeded_payments_cents": succeeded_payments,
        "pending_payments_cents": sum(p.amount_cents for p in payments if p.status == "pending"),
        "pending_payments": sum(1 for p in payments if p.status == "pending"),
        "failed_payments": sum(1 for p in payments if p.status == "failed"),
        "succeeded_refunds_cents": succeeded_refunds,
        "pending_refunds_cents": sum(r.amount_cents for r in refunds if r.status == "pending"),
        "pending_refunds": sum(1 for r in refunds if r.status == "pending"),
        "failed_refunds": sum(1 for r in refunds if r.status == "failed"),
    }
    return checks, totals


# ------------------------------------------------------------------------------ level 3


def _provider(name: str):
    try:
        return get_provider(name)
    except BusinessRuleError:
        return None


def _level3(payments: list[Payment], refunds: list[Refund]) -> list[dict]:
    rows: list[dict] = []
    for p in payments:
        if p.status in ("failed", "canceled") and not p.provider_payment_id:
            continue
        row = {"kind": "payment", "id": str(p.id), "provider": p.provider, "local_status": p.status,
               "expected_cents": p.amount_cents, "actual_cents": None, "provider_status": None,
               "reference": p.provider_payment_id or p.provider_order_id, "explanation": ""}
        if p.is_simulated:
            row.update(status=SIMULATED, explanation="Simulated payment: there is no external record to compare.")
        elif not p.provider_order_id:
            row.update(status=PENDING, explanation="No provider reference has been stored yet.")
        elif (provider := _provider(p.provider)) is None:
            row.update(status=NOT_CONFIGURED, explanation=f"{p.provider} credentials are not configured here.")
        else:
            try:
                state = provider.lookup_payment(p.provider_order_id, p.provider_payment_id, str(p.id))
            except ProviderUnavailable as exc:
                row.update(status=UNAVAILABLE, explanation=f"Lookup failed: {exc}")
            else:
                row.update(actual_cents=state.amount_cents, provider_status=state.status)
                problems = []
                if state.status != p.status and not (p.status == "canceled" and state.status in ("pending", "canceled")):
                    problems.append(f"PolicyDesk says {p.status}, {p.provider} says {state.status}")
                if p.status == "succeeded" and state.amount_cents != p.amount_cents:
                    problems.append("amount differs")
                if p.status == "succeeded" and (state.currency or "USD") != "USD":
                    problems.append(f"currency is {state.currency}")
                if p.status == "pending" and state.status == "pending":
                    row.update(status=PENDING, explanation="Still pending at the provider.")
                else:
                    row.update(status=DISCREPANCY if problems else RECONCILED,
                               explanation="; ".join(problems) or f"{p.provider} holds the same status, amount and currency.")
        rows.append(row)
    for r in refunds:
        row = {"kind": "refund", "id": str(r.id), "provider": r.provider, "local_status": r.status,
               "expected_cents": r.amount_cents, "actual_cents": None, "provider_status": None,
               "reference": r.provider_refund_id, "explanation": ""}
        if r.is_simulated:
            row.update(status=SIMULATED, explanation="Simulated refund: there is no external record to compare.")
        elif not r.provider_refund_id:
            row.update(status=PENDING if r.status == "pending" else NOTHING_TO_VERIFY if r.status == "failed" else DISCREPANCY,
                       explanation=("The provider rejected this refund; nothing was sent back." if r.status == "failed"
                                    else "No provider refund reference has been stored yet."))
        elif (provider := _provider(r.provider)) is None:
            row.update(status=NOT_CONFIGURED, explanation=f"{r.provider} credentials are not configured here.")
        else:
            try:
                state = provider.lookup_refund(r.provider_refund_id, str(r.id))
            except ProviderUnavailable as exc:
                row.update(status=UNAVAILABLE, explanation=f"Lookup failed: {exc}")
            else:
                row.update(actual_cents=state.amount_cents, provider_status=state.status)
                problems = []
                if state.status != r.status:
                    problems.append(f"PolicyDesk says {r.status}, {r.provider} says {state.status}")
                if state.amount_cents is not None and state.amount_cents != r.amount_cents:
                    problems.append("amount differs")
                if r.status == "pending" and state.status == "pending":
                    row.update(status=PENDING, explanation="Still pending at the provider.")
                else:
                    row.update(status=DISCREPANCY if problems else RECONCILED,
                               explanation="; ".join(problems) or f"{r.provider} holds the same status and amount.")
        rows.append(row)
    return rows


# ------------------------------------------------------------------------------ public


def _overall(checks: list[Check], provider_rows: list[dict] | None) -> str:
    if any(c.status == DISCREPANCY for c in checks) or any(r["status"] == DISCREPANCY for r in provider_rows or []):
        return DISCREPANCY
    if any(r["status"] in (PENDING, UNAVAILABLE) for r in provider_rows or []):
        return PENDING
    return RECONCILED


def _level3_status(rows: list[dict]) -> str:
    """Level 3 may only say "reconciled" when at least one transaction was actually compared with the
    provider's record. Simulated or unconfigured transactions never count as verified."""
    statuses = {r["status"] for r in rows}
    if DISCREPANCY in statuses:
        return DISCREPANCY
    if statuses & {PENDING, UNAVAILABLE}:
        return PENDING
    if RECONCILED in statuses:
        return RECONCILED
    for status in (NOT_CONFIGURED, SIMULATED):
        if status in statuses:
            return status
    return NOTHING_TO_VERIFY


def reconcile_policy(db: Session, policy_id: uuid.UUID, *, check_providers: bool = False) -> dict:
    policy, entries, payments, refunds = _load(db, policy_id)
    l1, ledger_totals = _level1(policy, entries)
    l2, record_totals = _level2(entries, payments, refunds)
    provider_rows = _level3(payments, refunds) if check_providers else None
    return {
        "policy_id": str(policy.id),
        "policy_number": policy.policy_number,
        "checked_at": utcnow().isoformat(),
        "status": _overall(l1 + l2, provider_rows),
        "totals": {**ledger_totals, **record_totals},
        "levels": [
            {"level": 1, "name": "Internal ledger", "status": _overall(l1, None), "checks": [c.as_dict() for c in l1]},
            {"level": 2, "name": "Payment records", "status": _overall(l2, None), "checks": [c.as_dict() for c in l2]},
            {"level": 3, "name": "External provider",
             "status": NOT_RUN if provider_rows is None else _level3_status(provider_rows),
             "checked": provider_rows is not None, "transactions": provider_rows or []},
        ],
    }


def reconcile_book(db: Session) -> dict:
    """Levels 1 and 2 for every policy (level 3 is run per policy, on request)."""
    rows = db.execute(
        select(Policy.id, Policy.policy_number, Policy.status, Customer.legal_name, Customer.id)
        .join(Customer, Customer.id == Policy.customer_id)
        .order_by(Policy.created_at.desc())
    ).all()
    policies = []
    totals: Counter = Counter()
    for pid, number, status, cname, cid in rows:
        result = reconcile_policy(db, pid)
        discrepancies = [c for lvl in result["levels"][:2] for c in lvl["checks"] if c["status"] == DISCREPANCY]
        t = result["totals"]
        for key in ("charges_cents", "debit_adjustments_cents", "credit_adjustments_cents", "cancellation_credits_cents",
                    "payments_cents", "refunds_cents", "net_written_premium_cents", "ledger_balance_cents",
                    "succeeded_payments_cents", "succeeded_refunds_cents", "pending_payments_cents",
                    "pending_refunds_cents"):
            totals[key] += t[key]
        policies.append({
            "policy_id": str(pid), "policy_number": number, "policy_status": status, "customer_id": str(cid),
            "customer_name": cname, "status": result["status"], "balance_cents": t["ledger_balance_cents"],
            "net_written_premium_cents": t["net_written_premium_cents"], "discrepancies": len(discrepancies),
            "discrepancy_labels": [c["label"] for c in discrepancies],
            "pending_payments": t["pending_payments"], "pending_refunds": t["pending_refunds"],
        })
    ledger_count = db.execute(select(func.count()).select_from(LedgerEntry)).scalar_one()
    return {
        "checked_at": utcnow().isoformat(),
        "status": DISCREPANCY if any(p["status"] == DISCREPANCY for p in policies) else RECONCILED,
        "policies": policies,
        "totals": {**dict(totals), "policies": len(policies), "ledger_entries": ledger_count,
                   "policies_with_discrepancies": sum(1 for p in policies if p["status"] == DISCREPANCY)},
    }
