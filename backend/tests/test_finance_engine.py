"""Unit tests for the pure financial engine (no database)."""

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.finance import (
    CoverageForCancellation,
    CoverageTerms,
    EntryType,
    FinanceError,
    RefundablePayment,
    allocate_refund,
    calculate_cancellation,
    calculate_correction,
    covered_days,
    prorated_premium,
    refund_availability,
    signed_amount,
    summarize,
    to_cents,
)
from app.finance.money import dollars_to_cents, format_usd
from app.finance.premium import validate_coverage_effective_date, validate_policy_term

POLICY_START = date(2026, 1, 1)
POLICY_END = date(2027, 1, 1)
BASE_ANNUAL = 365_000  # $3,650.00
EXTRA_ANNUAL = 73_000  # $730.00 -> $2.00/day


# ---------------------------------------------------------------- premiums & dates


def test_initial_premium_full_year_equals_annual_premium():
    assert covered_days(POLICY_START, POLICY_END) == 365
    assert prorated_premium(BASE_ANNUAL, 365).premium_cents == 365_000


def test_mid_term_additional_coverage_100_days_is_200():
    days = covered_days(date(2026, 9, 23), POLICY_END)
    assert days == 100
    calc = prorated_premium(EXTRA_ANNUAL, days)
    assert calc.premium_cents == 20_000
    assert calc.daily_rate_display == "$2.00"


def test_end_date_is_exclusive_and_same_day_is_zero_days():
    assert covered_days(date(2026, 3, 1), date(2026, 3, 1)) == 0
    assert covered_days(date(2026, 3, 1), date(2026, 3, 2)) == 1
    assert prorated_premium(EXTRA_ANNUAL, 0).premium_cents == 0


def test_invalid_dates_rejected():
    with pytest.raises(FinanceError):
        covered_days(date(2026, 3, 2), date(2026, 3, 1))
    with pytest.raises(FinanceError):
        validate_policy_term(date(2026, 1, 1), date(2026, 1, 1))
    with pytest.raises(FinanceError):
        validate_policy_term(date(2026, 1, 1), date(2027, 1, 3))  # 367 days
    with pytest.raises(FinanceError):
        validate_coverage_effective_date(date(2025, 12, 31), POLICY_START, POLICY_END)
    with pytest.raises(FinanceError):
        validate_coverage_effective_date(POLICY_END, POLICY_START, POLICY_END)  # end is exclusive
    validate_coverage_effective_date(date(2026, 12, 31), POLICY_START, POLICY_END)  # last day ok


def test_leap_year_uses_fixed_365_denominator_and_caps_full_term():
    # 2028 is a leap year: a full one-year term has 366 days.
    days = covered_days(date(2028, 1, 1), date(2029, 1, 1))
    assert days == 366
    calc = prorated_premium(BASE_ANNUAL, days)
    assert calc.capped is True
    assert calc.premium_cents == BASE_ANNUAL  # never more than the annual premium
    # A partial period spanning Feb 29 is charged per actual day at annual/365.
    feb = covered_days(date(2028, 2, 1), date(2028, 3, 1))
    assert feb == 29
    assert prorated_premium(BASE_ANNUAL, feb).premium_cents == 29_000  # 29 × $10


def test_rounding_is_half_up_on_cents():
    # $1,000.00 × 1 / 365 = 273.972602... cents -> 274
    assert prorated_premium(100_000, 1).premium_cents == 274
    # $1,000.00 × 2 / 365 = 547.945... cents -> 548 (rounded once, not 2 × rounded daily rate = 548)
    assert prorated_premium(100_000, 2).premium_cents == 548
    # $1,000.00 × 3 / 365 = 821.917... -> 822, whereas 3 × round(273.97) would give 822 too;
    # 7 days: 1917.808 -> 1918 vs 7 × 274 = 1918; 100 days: 27397.26 -> 27397 vs 100 × 274 = 27400.
    assert prorated_premium(100_000, 100).premium_cents == 27_397
    # Note: with integer cents and an odd denominator (365) an exact half-cent tie can never
    # occur in a pro-rata calculation (2·annual·days is even, 365·odd is odd). Ties are
    # therefore only exercised on the generic rounding helper:
    assert to_cents(Decimal("2.5")) == 3
    assert to_cents(Decimal("-2.5")) == -3  # half away from zero
    assert to_cents(Decimal("2.4999")) == 2


def test_money_helpers_refuse_floats():
    with pytest.raises(TypeError):
        to_cents(2.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        dollars_to_cents(3650.0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        dollars_to_cents("1.005")
    assert dollars_to_cents("3650.00") == 365_000
    assert format_usd(1400) == "$14.00"
    assert format_usd(-265_000) == "-$2,650.00"


# ---------------------------------------------------------------- the interview scenario


def _extra(effective: date) -> CoverageTerms:
    return CoverageTerms(effective, POLICY_END, EXTRA_ANNUAL)


def test_seven_day_earlier_correction_is_exactly_14_dollars():
    result = calculate_correction(_extra(date(2026, 9, 23)), _extra(date(2026, 9, 16)), 20_000)
    assert result.original.days == 100
    assert result.revised.days == 107
    assert result.original_calc.premium_cents == 20_000
    assert result.revised_calc.premium_cents == 21_400
    assert result.adjustment_cents == 1_400
    assert result.entry_type == EntryType.DEBIT_ADJUSTMENT
    text = result.explanation("Cyber Liability")
    assert "7 days earlier" in text
    assert "At $2.00 per day" in text
    assert "additional charge of $14.00" in text


def test_seven_day_later_correction_is_a_14_dollar_credit():
    result = calculate_correction(_extra(date(2026, 9, 23)), _extra(date(2026, 9, 30)), 20_000)
    assert result.revised.days == 93
    assert result.adjustment_cents == -1_400
    assert result.entry_type == EntryType.CREDIT_ADJUSTMENT
    assert "credit of $14.00" in result.explanation("Cyber Liability")


def test_multiple_consecutive_corrections_never_double_charge():
    position = 20_000  # original $200 charge
    first = calculate_correction(_extra(date(2026, 9, 23)), _extra(date(2026, 9, 16)), position)
    position += first.adjustment_cents
    assert (first.adjustment_cents, position) == (1_400, 21_400)

    # Re-submitting the same corrected date is rejected as a no-op (cannot charge $14 twice).
    with pytest.raises(FinanceError):
        calculate_correction(_extra(date(2026, 9, 16)), _extra(date(2026, 9, 16)), position)

    # A further correction is measured against the latest position ($214), not the original $200.
    second = calculate_correction(_extra(date(2026, 9, 16)), _extra(date(2026, 9, 20)), position)
    assert second.revised.days == 103
    assert second.adjustment_cents == -800  # 206 - 214
    position += second.adjustment_cents

    # Moving back to the original date fully reverses all adjustments.
    third = calculate_correction(_extra(date(2026, 9, 20)), _extra(date(2026, 9, 23)), position)
    position += third.adjustment_cents
    assert position == 20_000
    assert 1_400 - 800 + third.adjustment_cents == 0


def test_zero_value_correction_posts_no_ledger_entry():
    # Changing the annual premium by an amount that rounds away over 1 day produces 0 adjustment.
    one_day = CoverageTerms(date(2026, 12, 31), POLICY_END, 100)  # 100c × 1/365 = 0.27c -> 0
    revised = CoverageTerms(date(2026, 12, 31), POLICY_END, 110)  # 0.30c -> 0
    result = calculate_correction(one_day, revised, 0)
    assert result.adjustment_cents == 0
    assert result.entry_type is None
    assert "nothing changes" in result.explanation("Test")


def test_correction_rejects_invalid_dates():
    with pytest.raises(FinanceError):
        calculate_correction(_extra(date(2026, 9, 23)), _extra(POLICY_END), 20_000)
    with pytest.raises(FinanceError):
        calculate_correction(
            _extra(date(2026, 9, 23)), CoverageTerms(date(2026, 9, 1), date(2026, 12, 1), EXTRA_ANNUAL), 20_000
        )


# ---------------------------------------------------------------- ledger


def _scenario_entries():
    return [
        (EntryType.CHARGE, signed_amount(EntryType.CHARGE, 365_000)),
        (EntryType.PAYMENT, signed_amount(EntryType.PAYMENT, 365_000)),
        (EntryType.CHARGE, signed_amount(EntryType.CHARGE, 20_000)),
        (EntryType.PAYMENT, signed_amount(EntryType.PAYMENT, 20_000)),
        (EntryType.DEBIT_ADJUSTMENT, signed_amount(EntryType.DEBIT_ADJUSTMENT, 1_400)),
    ]


def test_statement_reconciles_to_14_dollars_outstanding():
    summary = summarize(_scenario_entries())
    assert summary.charges == 385_000
    assert summary.payments == 385_000
    assert summary.debit_adjustments == 1_400
    assert summary.balance == 1_400
    assert summary.outstanding == 1_400
    assert summary.credit == 0


def test_partial_payment_leaves_balance_outstanding():
    entries = [(EntryType.CHARGE, 365_000), (EntryType.PAYMENT, -100_000)]
    assert summarize(entries).outstanding == 265_000


def test_overpayment_creates_credit_balance():
    entries = _scenario_entries() + [
        (EntryType.PAYMENT, -1_400),
        (EntryType.CREDIT_ADJUSTMENT, -2_000),
    ]
    summary = summarize(entries)
    assert summary.balance == -2_000
    assert summary.credit == 2_000
    assert summary.outstanding == 0


def test_ledger_rejects_wrong_signs_and_zero_amounts():
    with pytest.raises(ValueError):
        summarize([(EntryType.PAYMENT, 100)])
    with pytest.raises(ValueError):
        summarize([(EntryType.CHARGE, 0)])
    with pytest.raises(ValueError):
        signed_amount(EntryType.CHARGE, 0)


# ---------------------------------------------------------------- cancellation & refunds

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _payment(pid: str, amount: int, refunded: int = 0, month: int = 1, provider: str = "stripe"):
    return RefundablePayment(pid, provider, amount, refunded, T0.replace(month=month))


def test_cancellation_after_100_days_refunds_2650():
    result = calculate_cancellation(
        cancellation_date=date(2026, 4, 11),  # Jan 1 + 100 days
        policy_start=POLICY_START,
        policy_end=POLICY_END,
        coverages=[
            CoverageForCancellation("base", "General Liability", CoverageTerms(POLICY_START, POLICY_END, BASE_ANNUAL), 365_000)
        ],
        balance_cents=0,
        pending_refunds_cents=0,
        payments=[_payment("p1", 365_000)],
    )
    line = result.lines[0]
    assert line.used_days == 100
    assert line.earned.premium_cents == 100_000
    assert line.credit_cents == 265_000
    assert result.balance_after_cents == -265_000
    assert result.refund.refundable_cents == 265_000


def test_cancellation_accounts_for_corrections_outstanding_debt_and_future_coverage():
    # Interview policy after the $14 correction, unpaid. Cancel on Oct 1, 2026.
    cancel = date(2026, 10, 1)
    result = calculate_cancellation(
        cancellation_date=cancel,
        policy_start=POLICY_START,
        policy_end=POLICY_END,
        coverages=[
            CoverageForCancellation("base", "GL", CoverageTerms(POLICY_START, POLICY_END, BASE_ANNUAL), 365_000),
            CoverageForCancellation("extra", "Cyber", _extra(date(2026, 9, 16)), 21_400),
            # coverage starting after the cancellation date -> fully credited
            CoverageForCancellation("later", "EPL", CoverageTerms(date(2026, 11, 1), POLICY_END, 36_500), 6_100),
        ],
        balance_cents=1_400 + 6_100,  # $14 adjustment + EPL charge unpaid
        pending_refunds_cents=0,
        payments=[_payment("p1", 365_000), _payment("p2", 20_000, month=9)],
    )
    base, extra, later = result.lines
    assert base.used_days == 273 and base.earned.premium_cents == 273_000 and base.credit_cents == 92_000
    assert extra.used_days == 15 and extra.earned.premium_cents == 3_000 and extra.credit_cents == 18_400
    assert later.used_days == 0 and later.credit_cents == 6_100
    assert result.total_credit_cents == 116_500
    # Credits first offset the $75 owed, the rest is refundable.
    assert result.balance_after_cents == 7_500 - 116_500 == -109_000
    assert result.refund.refundable_cents == 109_000
    # Sanity: earned premium equals what the customer ends up paying.
    assert result.total_earned_cents == 385_000 - 109_000


def test_cancellation_date_validation():
    kwargs = dict(policy_start=POLICY_START, policy_end=POLICY_END, coverages=[], balance_cents=0,
                  pending_refunds_cents=0, payments=[])
    with pytest.raises(FinanceError):
        calculate_cancellation(cancellation_date=date(2025, 12, 31), **kwargs)
    with pytest.raises(FinanceError):
        calculate_cancellation(cancellation_date=POLICY_END, **kwargs)


def test_refund_limited_to_successful_payments():
    # Credit of $500 but the customer only ever paid $300 -> at most $300 refundable.
    avail = refund_availability(-50_000, 0, [_payment("p1", 30_000)])
    assert avail.refundable_cents == 30_000


def test_duplicate_refund_prevention_via_pending_and_prior_refunds():
    payments = [_payment("p1", 365_000, refunded=265_000)]
    # The $2,650 refund already succeeded: balance is back to 0 -> nothing refundable.
    assert refund_availability(0, 0, payments).refundable_cents == 0
    # Refund still pending: balance still -2650 but pending refunds consume it.
    assert refund_availability(-265_000, 265_000, payments).refundable_cents == 0
    with pytest.raises(FinanceError):
        allocate_refund(100_001, payments)


def test_refund_allocation_newest_payment_first():
    payments = [_payment("old", 365_000, month=1), _payment("new", 20_000, month=9, provider="paypal")]
    allocations = allocate_refund(30_000, payments)
    assert [(a.payment_id, a.amount_cents) for a in allocations] == [("new", 20_000), ("old", 10_000)]
    assert allocations[0].provider == "paypal"
