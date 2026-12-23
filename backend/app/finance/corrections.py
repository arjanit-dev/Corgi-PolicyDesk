"""Coverage corrections (retroactive effective-date / annual-premium fixes).

A correction never edits history. It produces:
  1. a new coverage revision with the corrected terms, and
  2. at most ONE new ledger entry: the difference between the revised premium and the
     premium already recognised for that coverage ("latest effective financial position").

    adjustment = revised_premium − premium_position

``premium_position`` is the sum of every premium ledger entry (charge + adjustments)
already posted for the coverage. Using the position — not the original charge — is what
makes repeated corrections safe: a second correction only posts the *new* difference,
so the same difference can never be charged twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .ledger import EntryType
from .money import format_usd
from .premium import FinanceError, PremiumCalculation, covered_days, period_premium


@dataclass(frozen=True)
class CoverageTerms:
    effective_date: date
    end_date: date  # exclusive
    annual_premium_cents: int

    @property
    def days(self) -> int:
        return covered_days(self.effective_date, self.end_date)

    def premium(self) -> PremiumCalculation:
        return period_premium(self.annual_premium_cents, self.effective_date, self.end_date)


@dataclass(frozen=True)
class CorrectionResult:
    original: CoverageTerms
    revised: CoverageTerms
    original_calc: PremiumCalculation
    revised_calc: PremiumCalculation
    premium_position_cents: int  # what has been recognised so far for this coverage
    adjustment_cents: int  # revised premium − position (signed)

    @property
    def entry_type(self) -> EntryType | None:
        if self.adjustment_cents > 0:
            return EntryType.DEBIT_ADJUSTMENT
        if self.adjustment_cents < 0:
            return EntryType.CREDIT_ADJUSTMENT
        return None

    @property
    def day_difference(self) -> int:
        return self.revised.days - self.original.days

    def explanation(self, coverage_name: str) -> str:
        return explain_correction(self, coverage_name)

    def as_dict(self) -> dict:
        return {
            "original_effective_date": self.original.effective_date.isoformat(),
            "revised_effective_date": self.revised.effective_date.isoformat(),
            "end_date": self.revised.end_date.isoformat(),
            "original_annual_premium_cents": self.original.annual_premium_cents,
            "revised_annual_premium_cents": self.revised.annual_premium_cents,
            "original_days": self.original.days,
            "revised_days": self.revised.days,
            "day_difference": self.day_difference,
            "original_premium_cents": self.original_calc.premium_cents,
            "revised_premium_cents": self.revised_calc.premium_cents,
            "premium_position_cents": self.premium_position_cents,
            "adjustment_cents": self.adjustment_cents,
            "entry_type": self.entry_type.value if self.entry_type else None,
            "original_formula": self.original_calc.formula,
            "revised_formula": self.revised_calc.formula,
            "daily_rate": self.revised_calc.daily_rate_display,
        }


def calculate_correction(
    original: CoverageTerms,
    revised: CoverageTerms,
    premium_position_cents: int,
) -> CorrectionResult:
    if revised == original:
        raise FinanceError("the correction does not change anything")
    if revised.end_date != original.end_date:
        raise FinanceError("corrections keep the coverage end date; use cancellation to end coverage early")
    if revised.effective_date >= revised.end_date:
        raise FinanceError("corrected effective date must be before the coverage end date")
    original_calc = original.premium()
    revised_calc = revised.premium()
    return CorrectionResult(
        original=original,
        revised=revised,
        original_calc=original_calc,
        revised_calc=revised_calc,
        premium_position_cents=premium_position_cents,
        adjustment_cents=revised_calc.premium_cents - premium_position_cents,
    )


def _long_date(d: date) -> str:
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def _days(n: int) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


def explain_correction(result: CorrectionResult, coverage_name: str) -> str:
    """Plain-language explanation generated purely from the calculation data."""
    o, r = result.original, result.revised
    parts: list[str] = []
    if r.effective_date != o.effective_date:
        shift = (o.effective_date - r.effective_date).days
        direction = "earlier" if shift > 0 else "later"
        parts.append(
            f"Your {coverage_name} coverage was corrected to start {_days(abs(shift))} {direction}, "
            f"on {_long_date(r.effective_date)} instead of {_long_date(o.effective_date)}."
        )
    if r.annual_premium_cents != o.annual_premium_cents:
        parts.append(
            f"The annual premium for {coverage_name} was corrected from "
            f"{format_usd(o.annual_premium_cents)} to {format_usd(r.annual_premium_cents)}."
        )
    parts.append(
        f"It now covers {_days(r.days)} (previously {_days(o.days)}). "
        f"{result.revised_calc.formula}."
    )
    adj = result.adjustment_cents
    if adj == 0:
        parts.append(
            f"You were already charged {format_usd(result.premium_position_cents)}, so nothing changes."
        )
        return " ".join(parts)

    # Simple per-day framing when only the date moved and the daily rate is a whole cent amount.
    simple = (
        r.annual_premium_cents == o.annual_premium_cents
        and result.premium_position_cents == result.original_calc.premium_cents
        and (r.annual_premium_cents % 365 == 0)
        and abs(adj) == abs(result.day_difference) * (r.annual_premium_cents // 365)
    )
    if simple:
        rate = format_usd(r.annual_premium_cents // 365)
        noun = "an additional charge" if adj > 0 else "a credit"
        parts.append(
            f"At {rate} per day for {_days(abs(result.day_difference))}, this results in {noun} of {format_usd(abs(adj))}."
        )
    elif adj > 0:
        parts.append(
            f"You had been charged {format_usd(result.premium_position_cents)} so far, "
            f"so this results in an additional charge of {format_usd(adj)}."
        )
    else:
        parts.append(
            f"You had been charged {format_usd(result.premium_position_cents)} so far, "
            f"so this results in a credit of {format_usd(-adj)} to your account."
        )
    return " ".join(parts)
