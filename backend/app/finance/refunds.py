"""Refund eligibility and allocation.

A refund is only possible when the customer has a credit balance, and it can never
exceed what the customer actually paid us (net of refunds already issued or in flight).

    credit_available  = max(0, −balance − pending_refunds)
    payment_capacity  = sum over successful payments of (amount − refunds succeeded − refunds pending)
    refundable        = min(credit_available, payment_capacity)

Refunds go back through the provider that took the original payment. When the refund
spans several payments it is allocated to the most recent payments first.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .premium import FinanceError


@dataclass(frozen=True)
class RefundablePayment:
    payment_id: str
    provider: str
    amount_cents: int
    refunded_cents: int  # succeeded + pending refunds against this payment
    succeeded_at: datetime

    @property
    def remaining_cents(self) -> int:
        return max(self.amount_cents - self.refunded_cents, 0)


@dataclass(frozen=True)
class RefundAvailability:
    balance_cents: int
    pending_refunds_cents: int
    credit_available_cents: int
    payment_capacity_cents: int
    refundable_cents: int

    def as_dict(self) -> dict:
        return {
            "balance_cents": self.balance_cents,
            "pending_refunds_cents": self.pending_refunds_cents,
            "credit_available_cents": self.credit_available_cents,
            "payment_capacity_cents": self.payment_capacity_cents,
            "refundable_cents": self.refundable_cents,
        }


def refund_availability(
    balance_cents: int, pending_refunds_cents: int, payments: list[RefundablePayment]
) -> RefundAvailability:
    credit_available = max(0, -balance_cents - pending_refunds_cents)
    capacity = sum(p.remaining_cents for p in payments)
    return RefundAvailability(
        balance_cents=balance_cents,
        pending_refunds_cents=pending_refunds_cents,
        credit_available_cents=credit_available,
        payment_capacity_cents=capacity,
        refundable_cents=min(credit_available, capacity),
    )


@dataclass(frozen=True)
class RefundAllocation:
    payment_id: str
    provider: str
    amount_cents: int


def allocate_refund(amount_cents: int, payments: list[RefundablePayment]) -> list[RefundAllocation]:
    """Split a refund across payments, newest first. Raises if it exceeds total capacity."""
    if amount_cents <= 0:
        raise FinanceError("refund amount must be positive")
    capacity = sum(p.remaining_cents for p in payments)
    if amount_cents > capacity:
        raise FinanceError("refund exceeds the remaining refundable amount of the original payments")
    remaining = amount_cents
    allocations: list[RefundAllocation] = []
    for p in sorted(payments, key=lambda p: p.succeeded_at, reverse=True):
        if remaining == 0:
            break
        take = min(p.remaining_cents, remaining)
        if take > 0:
            allocations.append(RefundAllocation(p.payment_id, p.provider, take))
            remaining -= take
    return allocations
