"""Money primitives.

Rules (see docs/FINANCIAL_LOGIC.md):
* Stored monetary amounts are integer cents (Python ``int``). Never ``float``.
* Intermediate calculations use ``Decimal`` with an explicit rounding step.
* Rounding to cents uses ROUND_HALF_UP, applied once, at the end of a calculation.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CURRENCY = "USD"


def to_cents(value: Decimal) -> int:
    """Round a Decimal amount *expressed in cents* to an integer number of cents."""
    if not isinstance(value, Decimal):
        raise TypeError("to_cents expects a Decimal; floats are not allowed for money")
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def dollars_to_cents(value: str | Decimal | int) -> int:
    """Parse a dollar amount (e.g. "3650.00") into integer cents, rejecting sub-cent precision."""
    if isinstance(value, float):
        raise TypeError("floats are not allowed for money")
    d = Decimal(str(value))
    cents = d * 100
    if cents != cents.to_integral_value():
        raise ValueError("amount has more than two decimal places")
    return int(cents)


def format_usd(cents: int, *, signed: bool = False) -> str:
    """Human-readable USD, e.g. 1400 -> "$14.00", -1400 -> "-$14.00"."""
    sign = "-" if cents < 0 else ("+" if signed and cents > 0 else "")
    whole, frac = divmod(abs(cents), 100)
    return f"{sign}${whole:,}.{frac:02d}"


def format_usd_decimal(cents: Decimal, places: int = 2) -> str:
    """Format a non-integer cent amount (e.g. a daily rate) for explanations."""
    dollars = (cents / Decimal(100)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    sign = "-" if dollars < 0 else ""
    return f"{sign}${abs(dollars):,.{places}f}"
