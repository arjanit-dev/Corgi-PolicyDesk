"""Pro-rata cancellation.

Rule: the customer pays for the days each coverage was actually in force before the
cancellation effective date (exclusive). Everything else is unearned and credited back.

For each coverage, with current terms [effective, end) and premium position P:

    used_days       = days in [effective, min(cancellation_date, end))   (0 if it starts on/after the cancellation date)
    earned_premium  = annual × used_days / 365  (ROUND_HALF_UP, same rule as charging)
    credit          = P − earned_premium        (posted as a CANCELLATION_CREDIT)

Using the premium *position* (charge + all corrections) means previous adjustments are
automatically taken into account. The credits first offset any outstanding debt (they
simply reduce the balance); only a resulting credit balance is refundable, and only up
to the money actually received (see refunds.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .corrections import CoverageTerms
from .money import format_usd
from .premium import FinanceError, PremiumCalculation, covered_days, prorated_premium
from .refunds import RefundablePayment, RefundAvailability, refund_availability


@dataclass(frozen=True)
class CoverageForCancellation:
    coverage_id: str
    name: str
    terms: CoverageTerms
    premium_position_cents: int


@dataclass(frozen=True)
class CoverageCancellationLine:
    coverage_id: str
    name: str
    effective_date: date
    original_end_date: date
    new_end_date: date
    used_days: int
    unused_days: int
    annual_premium_cents: int
    premium_position_cents: int
    earned: PremiumCalculation
    credit_cents: int  # positive magnitude of the cancellation credit

    def as_dict(self) -> dict:
        return {
            "coverage_id": self.coverage_id,
            "name": self.name,
            "effective_date": self.effective_date.isoformat(),
            "original_end_date": self.original_end_date.isoformat(),
            "new_end_date": self.new_end_date.isoformat(),
            "used_days": self.used_days,
            "unused_days": self.unused_days,
            "annual_premium_cents": self.annual_premium_cents,
            "premium_position_cents": self.premium_position_cents,
            "earned_premium_cents": self.earned.premium_cents,
            "unearned_premium_cents": self.credit_cents,
            "earned_formula": self.earned.formula,
        }


@dataclass(frozen=True)
class CancellationResult:
    cancellation_date: date
    lines: list[CoverageCancellationLine]
    balance_before_cents: int
    total_credit_cents: int
    balance_after_cents: int
    refund: RefundAvailability

    @property
    def total_earned_cents(self) -> int:
        return sum(line.earned.premium_cents for line in self.lines)

    def as_dict(self) -> dict:
        return {
            "cancellation_date": self.cancellation_date.isoformat(),
            "lines": [line.as_dict() for line in self.lines],
            "total_earned_cents": self.total_earned_cents,
            "total_unearned_cents": self.total_credit_cents,
            "balance_before_cents": self.balance_before_cents,
            "balance_after_cents": self.balance_after_cents,
            "refund": self.refund.as_dict(),
            "explanation": explain_cancellation(self),
        }


def calculate_cancellation(
    *,
    cancellation_date: date,
    policy_start: date,
    policy_end: date,
    coverages: list[CoverageForCancellation],
    balance_cents: int,
    pending_refunds_cents: int,
    payments: list[RefundablePayment],
) -> CancellationResult:
    if cancellation_date < policy_start:
        raise FinanceError("cancellation date cannot be before the policy start date")
    if cancellation_date >= policy_end:
        raise FinanceError("cancellation date must be before the policy end date")

    lines: list[CoverageCancellationLine] = []
    for cov in coverages:
        t = cov.terms
        new_end = max(t.effective_date, min(cancellation_date, t.end_date))
        used = covered_days(t.effective_date, new_end)
        earned = prorated_premium(t.annual_premium_cents, used)
        credit = cov.premium_position_cents - earned.premium_cents
        if credit < 0:
            raise FinanceError(f"inconsistent premium position for coverage {cov.name}")
        lines.append(
            CoverageCancellationLine(
                coverage_id=cov.coverage_id,
                name=cov.name,
                effective_date=t.effective_date,
                original_end_date=t.end_date,
                new_end_date=new_end,
                used_days=used,
                unused_days=t.days - used,
                annual_premium_cents=t.annual_premium_cents,
                premium_position_cents=cov.premium_position_cents,
                earned=earned,
                credit_cents=credit,
            )
        )
    total_credit = sum(line.credit_cents for line in lines)
    balance_after = balance_cents - total_credit
    return CancellationResult(
        cancellation_date=cancellation_date,
        lines=lines,
        balance_before_cents=balance_cents,
        total_credit_cents=total_credit,
        balance_after_cents=balance_after,
        refund=refund_availability(balance_after, pending_refunds_cents, payments),
    )


def explain_cancellation(result: CancellationResult) -> str:
    parts = [f"The policy is cancelled effective {result.cancellation_date.isoformat()}."]
    for line in result.lines:
        if line.used_days == 0:
            parts.append(
                f"{line.name} had not started yet, so the full {format_usd(line.credit_cents)} is credited back."
            )
        else:
            parts.append(
                f"{line.name}: you used {line.used_days} days ({line.earned.formula}); "
                f"the unused {line.unused_days} days are credited back ({format_usd(line.credit_cents)})."
            )
    if result.balance_before_cents > 0:
        parts.append(
            f"The credit first covers your unpaid balance of {format_usd(result.balance_before_cents)}."
        )
    if result.refund.refundable_cents > 0:
        parts.append(f"{format_usd(result.refund.refundable_cents)} will be refunded to your original payment method.")
    elif result.balance_after_cents > 0:
        parts.append(f"You still owe {format_usd(result.balance_after_cents)} for coverage already used.")
    return " ".join(parts)
