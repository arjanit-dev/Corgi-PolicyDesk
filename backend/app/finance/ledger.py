"""Ledger sign convention and balance arithmetic.

Every ledger entry stores a *signed* ``amount_cents`` from the customer's point of view:

    positive  -> increases what the customer owes  (charge, debit adjustment, refund)
    negative  -> decreases what the customer owes  (payment, credit adjustment, cancellation credit)

Therefore:

    balance = sum(amount_cents)
            = charges + debit_adjustments − credit_adjustments − cancellation_credits
              − successful_payments + successful_refunds

balance > 0  : the customer owes money (outstanding balance)
balance < 0  : the customer has a credit (we owe them; refundable up to what they paid)

Only *successful* payments and refunds ever produce ledger entries, so pending or failed
payments can never reduce the outstanding balance.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum


class EntryType(StrEnum):
    CHARGE = "charge"
    DEBIT_ADJUSTMENT = "debit_adjustment"
    CREDIT_ADJUSTMENT = "credit_adjustment"
    CANCELLATION_CREDIT = "cancellation_credit"
    PAYMENT = "payment"
    REFUND = "refund"


#: +1 means the stored amount must be positive, -1 means it must be negative.
SIGN: dict[EntryType, int] = {
    EntryType.CHARGE: +1,
    EntryType.DEBIT_ADJUSTMENT: +1,
    EntryType.REFUND: +1,
    EntryType.CREDIT_ADJUSTMENT: -1,
    EntryType.CANCELLATION_CREDIT: -1,
    EntryType.PAYMENT: -1,
}

#: Entry types that change the premium owed for a coverage (as opposed to cash movements).
PREMIUM_TYPES = frozenset(
    {
        EntryType.CHARGE,
        EntryType.DEBIT_ADJUSTMENT,
        EntryType.CREDIT_ADJUSTMENT,
        EntryType.CANCELLATION_CREDIT,
    }
)


def signed_amount(entry_type: EntryType, magnitude_cents: int) -> int:
    """Turn a positive magnitude into the stored signed amount for ``entry_type``."""
    if magnitude_cents <= 0:
        raise ValueError("ledger magnitudes must be positive; zero-value entries are not recorded")
    return SIGN[EntryType(entry_type)] * magnitude_cents


def check_sign(entry_type: EntryType, amount_cents: int) -> None:
    if amount_cents == 0 or (amount_cents > 0) != (SIGN[EntryType(entry_type)] > 0):
        raise ValueError(f"invalid sign for {entry_type}: {amount_cents}")


@dataclass(frozen=True)
class LedgerSummary:
    charges: int = 0
    debit_adjustments: int = 0
    credit_adjustments: int = 0  # stored as a positive magnitude here
    cancellation_credits: int = 0  # positive magnitude
    payments: int = 0  # positive magnitude
    refunds: int = 0

    @property
    def net_premium(self) -> int:
        """Premium the customer is liable for after all adjustments and cancellation credits."""
        return self.charges + self.debit_adjustments - self.credit_adjustments - self.cancellation_credits

    @property
    def net_paid(self) -> int:
        return self.payments - self.refunds

    @property
    def balance(self) -> int:
        return self.net_premium - self.net_paid

    @property
    def outstanding(self) -> int:
        return max(self.balance, 0)

    @property
    def credit(self) -> int:
        return max(-self.balance, 0)

    def as_dict(self) -> dict:
        return {
            "charges_cents": self.charges,
            "debit_adjustments_cents": self.debit_adjustments,
            "credit_adjustments_cents": self.credit_adjustments,
            "cancellation_credits_cents": self.cancellation_credits,
            "payments_cents": self.payments,
            "refunds_cents": self.refunds,
            "net_premium_cents": self.net_premium,
            "net_paid_cents": self.net_paid,
            "balance_cents": self.balance,
            "outstanding_cents": self.outstanding,
            "credit_cents": self.credit,
        }


def summarize(entries: Iterable[tuple[EntryType | str, int]]) -> LedgerSummary:
    """Summarize (entry_type, signed_amount_cents) pairs. Validates signs."""
    totals = {t: 0 for t in EntryType}
    for entry_type, amount in entries:
        et = EntryType(entry_type)
        check_sign(et, amount)
        totals[et] += abs(amount)
    summary = LedgerSummary(
        charges=totals[EntryType.CHARGE],
        debit_adjustments=totals[EntryType.DEBIT_ADJUSTMENT],
        credit_adjustments=totals[EntryType.CREDIT_ADJUSTMENT],
        cancellation_credits=totals[EntryType.CANCELLATION_CREDIT],
        payments=totals[EntryType.PAYMENT],
        refunds=totals[EntryType.REFUND],
    )
    return summary


def balance(entries: Iterable[tuple[EntryType | str, int]]) -> int:
    return summarize(entries).balance
