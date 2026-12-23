"""Premium calculation: Actual/365 Fixed pro-rata.

Conventions (documented in docs/FINANCIAL_LOGIC.md):
* Coverage periods are calendar dates, start inclusive, end exclusive.
  [2026-09-23, 2027-01-01) covers 100 days.
* premium = annual_premium * covered_days / 365, rounded to cents ROUND_HALF_UP.
* The denominator is always 365, also in leap years ("Actual/365 Fixed").
* Cap: a single coverage period never costs more than its annual premium. This only
  matters for a full one-year term that contains February 29 (366 days); without the
  cap the customer would be charged 366/365 of the quoted annual premium.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .money import format_usd, format_usd_decimal, to_cents

DAY_COUNT_BASIS = 365
MAX_TERM_DAYS = 366


class FinanceError(ValueError):
    """Raised when inputs violate a financial or date rule."""


def covered_days(start: date, end: date) -> int:
    """Number of covered days in [start, end). Zero when end == start."""
    if end < start:
        raise FinanceError(f"end date {end} is before start date {start}")
    return (end - start).days


def daily_rate_cents(annual_premium_cents: int) -> Decimal:
    """Exact (unrounded) daily rate in cents. Only used for explanations."""
    return Decimal(annual_premium_cents) / Decimal(DAY_COUNT_BASIS)


@dataclass(frozen=True)
class PremiumCalculation:
    annual_premium_cents: int
    days: int
    exact_cents: Decimal  # annual * days / 365 before rounding
    premium_cents: int  # rounded (and capped) result
    capped: bool

    @property
    def formula(self) -> str:
        text = (
            f"{format_usd(self.annual_premium_cents)} × {self.days} days / {DAY_COUNT_BASIS}"
            f" = {format_usd_decimal(self.exact_cents, 4)}"
        )
        if self.capped:
            text += f", capped at the annual premium {format_usd(self.premium_cents)}"
        else:
            text += f" → {format_usd(self.premium_cents)}"
        return text

    @property
    def daily_rate_display(self) -> str:
        return format_usd_decimal(daily_rate_cents(self.annual_premium_cents), 2)

    def as_dict(self) -> dict:
        return {
            "annual_premium_cents": self.annual_premium_cents,
            "days": self.days,
            "day_count_basis": DAY_COUNT_BASIS,
            "exact_cents": str(self.exact_cents),
            "premium_cents": self.premium_cents,
            "capped": self.capped,
            "formula": self.formula,
            "daily_rate": self.daily_rate_display,
        }


def prorated_premium(annual_premium_cents: int, days: int) -> PremiumCalculation:
    """annual × days / 365, ROUND_HALF_UP to cents, capped at the annual premium."""
    if not isinstance(annual_premium_cents, int) or isinstance(annual_premium_cents, bool):
        raise TypeError("annual_premium_cents must be an int")
    if annual_premium_cents <= 0:
        raise FinanceError("annual premium must be positive")
    if days < 0:
        raise FinanceError("covered days cannot be negative")
    if days > MAX_TERM_DAYS:
        raise FinanceError(f"a coverage period cannot exceed {MAX_TERM_DAYS} days")
    exact = Decimal(annual_premium_cents) * Decimal(days) / Decimal(DAY_COUNT_BASIS)
    rounded = to_cents(exact)
    capped = rounded > annual_premium_cents
    return PremiumCalculation(
        annual_premium_cents=annual_premium_cents,
        days=days,
        exact_cents=exact,
        premium_cents=annual_premium_cents if capped else rounded,
        capped=capped,
    )


def period_premium(annual_premium_cents: int, start: date, end: date) -> PremiumCalculation:
    return prorated_premium(annual_premium_cents, covered_days(start, end))


def validate_policy_term(start: date, end: date) -> int:
    days = covered_days(start, end)
    if days < 1:
        raise FinanceError("policy end date must be after the start date")
    if days > MAX_TERM_DAYS:
        raise FinanceError("policy term cannot exceed one year (366 days)")
    return days


def validate_coverage_effective_date(effective: date, policy_start: date, policy_end: date) -> None:
    """A coverage must start inside the policy term: policy_start <= effective < policy_end."""
    if effective < policy_start:
        raise FinanceError(
            f"coverage cannot start ({effective.isoformat()}) before the policy starts ({policy_start.isoformat()})"
        )
    if effective >= policy_end:
        raise FinanceError(
            f"coverage must start before the policy ends ({policy_end.isoformat()}, exclusive)"
        )
