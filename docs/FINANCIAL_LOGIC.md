# Financial logic

This document specifies every rule PolicyDesk uses to turn policy actions into money. If this document and
the code disagree, the code is wrong. Each rule here is enforced in
[`backend/app/finance/`](../backend/app/finance), and the integration tests and Playwright E2E specs
reproduce the worked examples.

`backend/app/finance/` is a pure module: no database, no HTTP, no clock. The service layer passes in the
current state, such as coverage terms, premium position, balance and refundable payments, and gets back
immutable result objects. Those objects carry the amounts, the formulas and a plain-language explanation.
The same objects feed the ledger rows, the broker previews and the customer-facing text. A number shown to
a customer therefore always comes from the calculation that produced the ledger entry.

| Module | Responsibility |
|---|---|
| `money.py` | Integer-cent primitives, `ROUND_HALF_UP`, USD formatting, rejects `float` |
| `premium.py` | Day counting, Actual/365 pro-rata premium, term and date validation |
| `corrections.py` | Retroactive coverage corrections, adjustment against the premium position |
| `ledger.py` | Entry types, sign convention, balance arithmetic |
| `cancellation.py` | Pro-rata cancellation, earned and unearned premium per coverage |
| `refunds.py` | Refund eligibility and allocation to original payments |

---

## 1. Money representation

- **Storage:** every stored amount is an integer number of US cents (`BIGINT`). There are no floats
  anywhere in the money path. API request fields are integer cents (Pydantic strict integers, so a float is
  rejected), `to_cents()` and `dollars_to_cents()` raise `TypeError` for a `float`, and PayPal's decimal
  strings are parsed with `dollars_to_cents()`, which rejects sub-cent precision.
- **Intermediate values:** these use Python `Decimal`. Example: `$730.00 × 107 / 365 = 21400.0000` cents.
- **Rounding:** each calculated amount is rounded to the cent exactly **once**, at the end, with
  `ROUND_HALF_UP` (ties round away from zero). A rounded daily rate is never multiplied by a day count:

  | Calculation | Result |
  |---|---|
  | `$1,000.00 × 100 / 365` | `$273.9726…`, rounded to **`$273.97`** (what we charge) |
  | `100 × round($1,000.00 / 365)` | `100 × $2.74 = $274.00` (wrong by 3¢) |

  The daily rate appears only in explanations, for example "At $2.00 per day".
- **Currency:** USD only. Every money table has `CHECK (currency = 'USD')`.

## 2. Date conventions

| Concept | Convention |
|---|---|
| Coverage period | Calendar dates (`DATE`), **start inclusive, end exclusive**: `[start, end)` |
| Covered days | `end − start` in days. `[2026-09-23, 2027-01-01)` = **100 days** |
| Last covered day | `end − 1 day`. The UI shows both the exclusive end date and the last covered day |
| System events | UTC timestamps (`TIMESTAMPTZ`): `recorded_at`, `occurred_at`, `created_at` |
| Effective vs recorded | Every ledger entry stores both `effective_date` (when it applies to the coverage) and `recorded_at` (when the system wrote it). The interview correction is *effective* Sep 16, 2026 and *recorded* three weeks later |

**Validation rules:**

| Rule | Constraint |
|---|---|
| Policy term | `1 ≤ days ≤ 366`, also enforced by `ck_policies_term` and `ck_policies_max_term` |
| Additional coverage effective date | `policy_start ≤ effective < policy_end` |
| Corrections | Keep the coverage end date. To end coverage early, the broker cancels the policy |
| Cancellation effective date | `policy_start ≤ cancellation < policy_end` (`ck_policies_cancellation_in_term`) |
| Cancelled policies | Reject coverage changes and corrections; their history stays readable |

## 3. Premium calculation: Actual/365 Fixed

```
premium = annual_premium × covered_days / 365        → ROUND_HALF_UP to cents
```

- **Denominator:** always 365, including in leap years. A day therefore always costs `annual / 365`,
  whichever year it falls in.
- **Leap-year cap:** a single coverage period never costs more than its annual premium. Without this cap,
  a full one-year term containing Feb 29 (366 days) would charge 366/365 of the quoted premium. The cap
  only matters for that case and is shown in the formula as "capped at the annual premium".
  - `[2028-01-01, 2029-01-01)`: 366 days, `$3,650 × 366 / 365 = $3,660.00`, **capped at `$3,650.00`**.
  - `[2028-02-01, 2028-03-01)`: 29 days, `$3,650 × 29 / 365 = $290.00` (Feb 29 is charged like any other day).
- **Initial premium:** the base coverage over the full term. For `[2026-01-01, 2027-01-01)` at $3,650/yr:
  `$3,650.00 × 365 / 365 = $3,650.00`.
- **Additional coverage mid-term:** the same formula, from its effective date to the policy end date.
  For Cyber at $730/yr from Sep 23, 2026: `$730.00 × 100 / 365 = $200.00`.

> **Tie note:** with integer cents and the odd denominator 365, an exact half-cent tie cannot occur in a
> pro-rata premium. `ROUND_HALF_UP` is still the rule, and the generic helper is tested on ties
> (`2.5 → 3`, `−2.5 → −3`).

## 4. Ledger and sign convention

The ledger (`ledger_entries`) is **append-only**. A PostgreSQL trigger rejects every `UPDATE` and
`DELETE` on `ledger_entries` and `coverage_revisions`. Mistakes are fixed by appending new entries,
never by editing old ones.

Each entry stores a **signed** `amount_cents` from the customer's point of view: positive means the
customer owes more, negative means the customer owes less.

| Entry type | Sign | Created by | Must reference |
|---|---|---|---|
| `charge` | + | Policy issuance, coverage added | coverage revision |
| `debit_adjustment` | + | Correction that increases premium | coverage revision **and** the original charge (`related_entry_id`) |
| `credit_adjustment` | − | Correction that decreases premium | coverage revision **and** the original charge |
| `cancellation_credit` | − | Cancellation (unearned premium) | coverage revision **and** the original charge |
| `payment` | − | A payment reaching `succeeded` | payment (unique: one entry per payment) |
| `refund` | + | A refund reaching `succeeded` | refund (unique: one entry per refund) |

The database enforces these rules with check constraints: `ck_ledger_sign`, `ck_ledger_payment_ref`,
`ck_ledger_refund_ref`, `ck_ledger_revision_ref` and `ck_ledger_adjustment_references_original`. Partial
unique indexes (`uq_ledger_payment`, `uq_ledger_refund`, `uq_ledger_revision`) make it physically
impossible to post the same payment, refund or revision twice. Zero-value entries are never written.

```
balance = sum of all amount_cents
        = charges + debit adjustments − credit adjustments − cancellation credits
          − successful payments + successful refunds

balance > 0   the customer owes money (outstanding balance)
balance < 0   the customer has a credit (refundable up to what they actually paid)
```

**Pending, failed and cancelled payments never create ledger entries**, so they cannot reduce the balance.
The UI shows them separately as "in flight".

The **premium position** of a coverage is the sum of its premium-type entries:
`charge + debit/credit adjustments + cancellation credits`. It is the amount of premium already
recognised for that coverage, and corrections and cancellations are calculated against it.

Statement order is deterministic: `recorded_at`, then `seq`, a monotonic identity column added in
migration `0002`. Entries written in the same transaction keep their insertion order.

## 5. Retroactive corrections

A correction changes a coverage's effective date and/or annual premium. It never edits the original
charge. It produces:

1. a new **coverage revision** (`revision_number + 1`, `supersedes_revision_id` pointing to the old one),
   with the revised terms and the full calculation as JSON;
2. **at most one** ledger entry, the difference against the latest financial position:

```
adjustment = revised_premium − premium_position
```

| Adjustment | Ledger effect |
|---|---|
| `> 0` | `debit_adjustment` (customer owes more) |
| `< 0` | `credit_adjustment` (customer credit) |
| `= 0` | **No ledger entry.** The revision and the audit log still record the correction |

The adjustment is computed against the **position**, not the original charge. That is why repeated
corrections can never charge the same difference twice: each correction posts only the change since the
previous one.

**Repeated corrections on the interview coverage** ($730/yr, ends Jan 1, 2027):

| # | Effective date | Days | Revised premium | Position before | Adjustment | Position after |
|---|---|---|---|---|---|---|
| Original | Sep 23, 2026 | 100 | $200.00 | — | +$200.00 (charge) | $200.00 |
| 1 | Sep 16, 2026 | 107 | $214.00 | $200.00 | **+$14.00** | $214.00 |
| 2 | Sep 19, 2026 | 104 | $208.00 | $214.00 | **−$6.00** | $208.00 |
| 3 | Sep 16, 2026 | 107 | $214.00 | $208.00 | **+$6.00** | $214.00 |

After any sequence of corrections, `position = premium for the current terms`. This invariant is covered
by `test_multiple_consecutive_corrections_never_double_charge`.

**Other correction rules:**
- **Base coverage:** correcting the base coverage start date also moves the policy start date. It can
  never move later than an additional coverage's start.
- **Optimistic concurrency:** a preview returns the policy's `lock_version`. Confirming with a stale
  version returns `409 stale_preview`, so the broker always confirms the numbers they saw.
- **Reason required:** every correction needs a reason. It is stored on the revision, the ledger
  calculation, the policy event and the audit log, together with the acting user and a UTC timestamp.

## 6. The interview scenario: complete $14 example

**Setup:**

| Item | Value |
|---|---|
| Policy | Jan 1, 2026 → Jan 1, 2027 (exclusive) |
| Base premium | $3,650/yr, fully paid |
| Cyber Liability | $730/yr ($2.00/day), originally effective Sep 23, 2026 |

**Original Cyber charge:**

```
covered days  = [2026-09-23, 2027-01-01) = 8 (Sep) + 31 + 30 + 31 = 100
premium       = $730.00 × 100 / 365 = $200.0000 → $200.00      (charged and paid)
```

**Correction to Sep 16, 2026 (seven days earlier):**

```
covered days  = [2026-09-16, 2027-01-01) = 15 (Sep) + 31 + 30 + 31 = 107
revised       = $730.00 × 107 / 365 = $214.0000 → $214.00
position      = $200.00   (original charge, no earlier adjustments)
adjustment    = $214.00 − $200.00 = +$14.00   → debit_adjustment
```

**Resulting statement:** the original charge and payment remain; the correction is a separate line.

| Effective | Description | Amount | Balance |
|---|---|---:|---:|
| Jan 1, 2026 | Initial premium — Commercial General Liability (365 days) | +$3,650.00 | $3,650.00 |
| Jan 1, 2026 | Payment received | −$3,650.00 | $0.00 |
| Sep 23, 2026 | Additional coverage premium — Cyber Liability (100 days) | +$200.00 | $200.00 |
| Sep 24, 2026 | Payment received | −$200.00 | $0.00 |
| Sep 16, 2026 | Effective date correction — Cyber Liability (100 → 107 days) | +$14.00 | **$14.00** |

The correction's *effective* date (Sep 16) is earlier than the lines above it, but it is *recorded* last.
The statement is ordered by recording time, so it reads as the history of what happened.

**What the customer sees**, generated from the calculation object:

> Your Cyber Liability coverage was corrected to start 7 days earlier, on September 16, 2026 instead of
> September 23, 2026. It now covers 107 days (previously 100 days). $730.00 × 107 days / 365 =
> $214.0000 → $214.00. At $2.00 per day for 7 days, this results in an additional charge of $14.00.

**Other dates the reviewer may try:**
- **Credit:** moving the date later produces a credit. Sep 30, 2026 is 93 days, $186.00, so −$14.00.
- **Odd daily rates:** if the daily rate is not a whole cent, the explanation states "You had been charged
  $X so far" instead of the per-day framing.

## 7. Payments and balance effects

| Payment state | Balance effect |
|---|---|
| `pending` | None. Shown as "in flight" |
| `succeeded` | One `payment` entry (−amount). Terminal |
| `failed` / `canceled` | None. The policy event explains that no money was taken |

**Payment rules:**
- **Partial payments:** any amount from $0.01 up to the outstanding balance is allowed. Stripe card
  payments must be at least $0.50.
- **Overpayment:** this only happens if money arrives after the balance changed. For example, the
  provider reports success after a checkout expired, or a credit correction was made while a payment was
  in flight. The payment is still recorded, and the balance becomes a **credit** (negative). It is never
  dropped.
- **Mismatch:** if the provider reports an amount or currency different from our record, the payment
  is **not credited**. It is flagged with an audit entry for manual review.

## 8. Cancellation (pro-rata)

**Rule:** the customer pays for the days each coverage was in force before the cancellation effective
date. Everything after it is unearned and credited back. There is no short-rate penalty and no minimum
earned premium (see [DECISIONS.md](DECISIONS.md)).

For each coverage with current terms `[effective, end)` and premium position `P`:

```
used_days       = days in [effective, min(cancellation_date, end))   (0 if it starts on/after the cancellation date)
earned_premium  = annual × used_days / 365                           (same rounding as charging)
credit          = P − earned_premium                                 → cancellation_credit (if > 0)
```

**Why this formula is sufficient:**
- **Previous adjustments:** using the position `P` includes every earlier correction automatically.
- **Future coverage:** a coverage starting after the cancellation date has `used_days = 0`, so it is
  credited in full.
- **Outstanding debt:** credits simply reduce the balance, so they offset what the customer owes
  before anything becomes refundable.
- **Revisions:** each coverage also gets a `cancellation` revision recording the shortened period and
  the earned premium.

**Spec example:** $3,650 paid, cancelled after 100 days (Apr 11, 2026):

```
earned   = $3,650.00 × 100 / 365 = $1,000.00
unearned = $3,650.00 − $1,000.00 = $2,650.00   → refund due $2,650.00
```

**Interview policy cancelled Dec 1, 2026** (after the $14 was paid; verified by the E2E test):

| Coverage | Position | Used days | Earned | Credit |
|---|---:|---:|---:|---:|
| General Liability | $3,650.00 | 334 | `$3,650 × 334/365` = $3,340.00 | $310.00 |
| Cyber Liability | $214.00 | 76 | `$730 × 76/365` = $152.00 | $62.00 |
| **Total** | | | | **$372.00** |

The balance goes from $0.00 to −$372.00, and $372.00 is refundable.

## 9. Refunds

```
credit_available = max(0, −balance − pending_refunds)
payment_capacity = sum over successful payments of (amount − refunds succeeded − refunds pending)
refundable       = min(credit_available, payment_capacity)
```

**Refund rules:**
- **Cap:** a refund can never exceed the customer's credit, nor the money actually received.
- **Allocation:** the refund is split across the original payments, **newest first**, and each part is
  sent back through **the provider that took that payment** (Stripe, PayPal or simulated). In the
  cancellation above, the $372.00 is refunded as $14.00 + $200.00 + $158.00 against the three original
  payments.
- **Visible before confirming:** the cancellation preview lists the allocation (which payment, which
  provider, how much, and what was already refunded from it), computed by the same `allocate_refund`
  function that the refund itself uses.
- **Double-click protection:** refunds are created as `pending` rows under the policy lock before the
  provider is called. Pending refunds immediately reduce both `credit_available` and `payment_capacity`,
  so a double click or a concurrent request finds nothing left to refund.
- **Ledger effect:** only a refund reaching `succeeded` posts a `refund` entry (+amount), at most once
  per refund. A failed refund leaves the credit in place and can be retried with the same provider
  idempotency key.

## 10. Broker dashboard metrics

All metrics are computed from ledger and payment rows at request time. Nothing is hard-coded or cached.

| Metric | Definition |
|---|---|
| Active policies | Not cancelled, and `start ≤ today < end` |
| Net written premium | Total charges + debit adjustments − credit adjustments − cancellation credits |
| Payments collected | Total of successful payments (pending and failed excluded) |
| Outstanding | Total of all positive policy balances |
| Customer credits | Total of all negative policy balances not yet refunded |
| Refunds issued | Total of successful refunds |

## 11. Edge-case scenarios (A–J)

Each row is an automated test in `backend/tests/test_financial_scenarios.py`, run against PostgreSQL
through the HTTP API.

| | Scenario | Result |
|---|---|---|
| A | $200 add-on paid; start moved 7 days earlier | +$14.00 adjustment; balance $14.00 |
| B | Then a second correction to a $210 position | −$4.00 (measured from $214, not $200); balance $10.00 |
| C | $214 fully paid; corrected to $190 | −$24.00; customer credit $24.00 |
| D | $150 of $200 paid; corrected to $214 | +$14.00; balance $64.00 |
| E | $350/yr, 335 → 342 days | $321.23 → $327.95, adjustment **$6.72**: the difference of two rounded positions, not 7 × a rounded daily rate ($0.96 × 7 = $6.72 here only by coincidence; the test pins the method) |
| F | $1,000 premium, $600 paid, $700 cancellation credit | Balance $400 → −$300; refund **$300**, the debt is offset first |
| G | Payments $1,000 then $200; flat cancellation; $350 refunded first | $200 from the newer payment, then $150 from the older. Of the $850 left, $850.01 is refused (422) and $850.00 succeeds; afterwards nothing is refundable |
| H | A payment is pending when the broker corrects | The pending payment is untouched and does not reduce the balance; no second payment can start; when it settles only the new $14.00 remains |
| I | A payment completes after the policy was cancelled | It is applied normally; the excess becomes a refundable credit, and the cancellation preview warned about the pending payment |
| J | Date and rate corrected so the premium is unchanged | A new revision and audit entry; **no** ledger entry and no amount due |

Also tested: a backdated start requires the known-loss acknowledgment; a preview confirmed after another
broker changed the policy is rejected with `409 stale_preview`; the preview and the committed
correction are identical for several dates; corrections still work after the policy term has ended.

## 12. Corrections: guarantees

| Guarantee | How |
|---|---|
| Preview = result | Preview and apply call the same `_correction()` function on the same data |
| No stale preview | The preview returns `expected_version` (the policy's `lock_version`); apply requires it and fails with `409 stale_preview` if anything changed since |
| No duplicate | `Idempotency-Key` on the request; a replay returns the original result |
| One writer at a time | `SELECT … FOR UPDATE` on the policy row |
| Reason required | Validation rejects an empty reason |
| Traceable | Each revision stores `previous_revision_id`, the balance before and after, the broker and the reason; each adjustment references the coverage's original charge (`related_entry_id`) |

## 13. Where each rule is tested

| Rule | Tests |
|---|---|
| Premium, days, leap year, rounding, float rejection | `backend/tests/test_finance_engine.py` |
| ±$14 corrections, repeated and zero-value corrections | `test_finance_engine.py`, `test_interview_scenario.py` |
| Cancellation (2,650 example, debt offset, future coverage) and refund limits | `test_finance_engine.py`, `test_refunds_and_seed.py` |
| Full lifecycle against PostgreSQL | `test_interview_scenario.py::test_full_lifecycle_with_14_dollar_correction` |
| Scenarios A–J, stale preview, acknowledgment, post-term corrections | `test_financial_scenarios.py` |
| Reconciliation levels 1–3, invariants over random sequences, concurrency | `test_reconciliation.py` |
| Browser flow: correction, customer pays $14, cancel, $372 refund split, reconciliation, integration log | `frontend/tests/e2e/interview-scenario.spec.ts` |

---

## 14. Reconciliation

Reconciliation answers one question: **does every number on a statement agree with the records it
comes from, and with what Stripe and PayPal actually hold?**

It is **read-only**. It recomputes figures from raw rows and reports what it finds. It never posts,
edits or deletes anything. A discrepancy is a signal for a person to investigate; the fix is a new,
explained ledger entry, never a silent rewrite (see [DECISIONS.md](DECISIONS.md) D-30).

| Where | What runs |
|---|---|
| Broker → policy page → **Reconciliation** tab | Levels 1–2 on load; level 3 on "Verify with providers" |
| Broker → **Audit → Reconciliation** | Levels 1–2 for every policy, with book totals |
| `GET /api/broker/policies/{id}/reconciliation` | Levels 1–2 |
| `POST /api/broker/policies/{id}/reconciliation/provider-check` | Levels 1–3 (makes provider calls, still writes nothing financial) |
| `GET /api/broker/reconciliation` | Book-wide levels 1–2 |

Code: [`backend/app/services/reconciliation.py`](../backend/app/services/reconciliation.py).
Tests: [`backend/tests/test_reconciliation.py`](../backend/tests/test_reconciliation.py).

---

### 14.1 The accounting identity

Every ledger entry belongs to exactly one category, and its sign is fixed by its category:

```
Balance =   charges
          + debit adjustments
          − credit adjustments
          − cancellation credits
          − successful payments
          + successful refunds
```

Positive means the customer owes money; negative means PolicyDesk owes the customer a credit.
Pending and failed payments and refunds have **no** ledger entry, so they cannot move the balance.
They are reported separately as "in flight".

**Net written premium** = charges + debit adjustments − credit adjustments − cancellation credits.

### 14.2 Level 1 · Internal ledger

| Check | Passes when |
|---|---|
| `ledger_formula` | The sum of all entries equals the formula above, computed category by category |
| `categories_exclusive` | Every entry has exactly one known type, and the category totals add up to the entry count |
| `signs_and_currency` | Charges and debit adjustments are positive, everything that reduces the balance is negative, refunds are positive; every entry is USD |
| `coverage_position:{code}` | For each coverage, its charges + adjustments + cancellation credits equal the premium of its **latest revision** |
| `revision_chain:{code}` | Each revision is posted exactly once, as the difference from the previous revision, and every adjustment references the coverage's original charge |
| `net_written_premium` | Net written premium equals the sum of the current coverage premiums |

`coverage_position` and `revision_chain` are what prove the delta-adjustment model: the original $200
charge is never changed, the +$14 correction is a separate entry, and $200 + $14 = $214 = the revised
premium of revision #2.

### 14.3 Level 2 · Payment records

| Check | Detects |
|---|---|
| `payments_match_ledger` | A succeeded payment without a ledger entry (**missing**), with two entries (**duplicate**), with a different amount or currency, or without a provider reference; a pending / failed / canceled payment that has a ledger entry |
| `refunds_match_ledger` | The same for refunds, plus a refund linked to another policy's payment, a provider different from the original payment's, and refunds that exceed their payment |

Totals reported alongside: succeeded, pending and failed payments; succeeded and pending refunds.

### 14.4 Level 3 · External provider

For each payment and refund, PolicyDesk calls a **read-only** lookup and compares status, amount and
currency:

| Provider | Payment lookup | Refund lookup |
|---|---|---|
| Stripe | `GET /v1/checkout/sessions/{id}` (with the PaymentIntent) | `GET /v1/refunds/{id}` |
| PayPal | `GET /v2/payments/captures/{id}`, or `GET /v2/checkout/orders/{id}` before capture | `GET /v2/payments/refunds/{id}` |

The PayPal lookup is deliberately separate from payment confirmation, because confirming an approved
PayPal order **captures** it, which is a write (D-32).

#### Statuses

| Status | Meaning |
|---|---|
| **Reconciled** | The check was performed and everything matches |
| **Discrepancy detected** | The check was performed and something differs (shown with expected, actual and difference) |
| **Pending verification** | Money is still in flight, at PolicyDesk or at the provider |
| **Provider unavailable** | The lookup failed (network, provider outage); nothing was concluded |
| **Not configured** | The transaction belongs to a provider whose keys are not set in this environment |
| **Simulated** | A simulated demo payment: there is no external record to compare |
| **Nothing to verify** | No transactions, or a refund the provider rejected at creation (no provider record exists) |
| **Not checked yet** | Level 3 has not been run for this view |

**Honesty rule (D-31):** level 3 shows *Reconciled* only if at least one transaction was actually
compared with Stripe or PayPal and matched. A policy with only simulated payments shows *Simulated*.

Every provider lookup is also recorded in the [integration log](INTEGRATIONS.md#integration-log) as
`reconcile.payment_lookup` / `reconcile.refund_lookup`.

### 14.5 What a discrepancy looks like

Each check returns:

```json
{
  "id": "payments_match_ledger",
  "label": "Successful payments match payment ledger entries",
  "status": "discrepancy",
  "expected_cents": 385000,
  "actual_cents": 365000,
  "difference_cents": -20000,
  "explanation": "stripe payment $200.00 succeeded but has no ledger entry",
  "related": [{ "kind": "payment", "id": "3f2c…", "label": "stripe payment $200.00 succeeded but has no ledger entry" }]
}
```

The **safe manual action** is always one that goes through the normal, audited workflow:
- A payment pending locally but succeeded at the provider → **Check status** on the payment (replays
  the provider state through the idempotent state machine).
- A pending refund → **Retry** (same provider idempotency key, so it cannot pay out twice).
- A real accounting difference → a broker correction with a reason, which posts a new entry.

### 14.6 Invariants under test

`test_reconciliation.py` runs eight seeded random sequences of issue → pay (succeeded / failed /
pending) → add coverage → correct (earlier and later) → cancel → refund. Odd seeds start on
2024-03-01 so the term spans Feb 29. After **every** step it asserts:

1. The ledger balance equals the sum of posted entries.
2. Successful payments equal payment ledger credits.
3. Successful refunds equal refund ledger debits.
4. Each coverage's ledger position equals its latest revision premium.
5. Refunds never exceed the successful payments they go back to.
6. Pending and failed transactions do not change the settled balance.
7. Earlier ledger rows are unchanged after later operations (append-only).
8. Levels 1 and 2 report *reconciled*.

Further tests: a repeated webhook adds nothing; a replayed correction request is idempotent; three
concurrent corrections on one policy produce exactly one success and two `409 stale_preview`
responses; a deliberately broken record (a failed payment given a ledger entry via SQL) is reported
as a discrepancy; a provider reporting a different amount is flagged with no local change.
