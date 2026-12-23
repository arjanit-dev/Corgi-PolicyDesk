"""Pure financial calculation engine (no database, no I/O).

Everything in this package is deterministic and unit-tested in tests/test_finance_*.py.
The services layer feeds it data from the database and persists its results.
"""

from .cancellation import CancellationResult, CoverageForCancellation, calculate_cancellation
from .corrections import CorrectionResult, CoverageTerms, calculate_correction
from .ledger import EntryType, LedgerSummary, signed_amount, summarize
from .money import format_usd, to_cents
from .premium import FinanceError, PremiumCalculation, covered_days, period_premium, prorated_premium
from .refunds import RefundablePayment, allocate_refund, refund_availability

__all__ = [
    "CancellationResult",
    "CorrectionResult",
    "CoverageForCancellation",
    "CoverageTerms",
    "EntryType",
    "FinanceError",
    "LedgerSummary",
    "PremiumCalculation",
    "RefundablePayment",
    "allocate_refund",
    "calculate_cancellation",
    "calculate_correction",
    "covered_days",
    "format_usd",
    "period_premium",
    "prorated_premium",
    "refund_availability",
    "signed_amount",
    "summarize",
    "to_cents",
]
