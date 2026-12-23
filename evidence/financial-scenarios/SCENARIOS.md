# Seeded financial scenarios

Exported from the API of an isolated local stack right after `Reset demo data` (no hand-written numbers).
Reconciliation status for the whole book: **reconciled** (checked 2026-12-23T22:19:33.270528+00:00).

## PD-2026-001001 · Juniper Lane Bakery LLC

Interview scenario (untouched): base + $200 Cyber add-on, both paid

| Effective | Type | Amount | Description |
|---|---|---:|---|
| 2026-01-01 | charge | +$3,650.00 | Initial premium — Commercial General Liability (365 days) |
| 2026-01-01 | payment | -$3,650.00 | Payment received — simulated payment |
| 2026-09-23 | charge | +$200.00 | Additional coverage premium — Cyber Liability (100 days) |
| 2026-09-24 | payment | -$200.00 | Payment received — simulated payment |

Balance **+$0.00** · reconciliation **reconciled** · pending payments +$0.00

## PD-2026-001002 · Ridgeline Plumbing & Heating Co.

Completed NEGATIVE correction: Equipment Breakdown start moved 10 days later (Jordan Reyes)

| Effective | Type | Amount | Description |
|---|---|---:|---|
| 2026-03-01 | charge | +$2,400.00 | Initial premium — Commercial General Liability (365 days) |
| 2026-03-02 | payment | -$2,400.00 | Payment received — simulated payment |
| 2026-09-01 | charge | +$181.00 | Additional coverage premium — Equipment Breakdown (181 days) |
| 2026-08-30 | payment | -$181.00 | Payment received — simulated payment |
| 2026-09-11 | credit_adjustment | -$10.00 | Effective date correction — Equipment Breakdown (181 → 171 days) |

Balance **-$10.00** · reconciliation **reconciled** · pending payments +$0.00

Revision history, Equipment Breakdown:

| Rev | Effective | Days | Premium | Difference | By | Reason |
|---|---|---:|---:|---:|---|---|
| #1 | 2026-09-01 | 181 | $181.00 | charge | Avery Brooks | New walk-in boiler equipment |
| #2 | 2026-09-11 | 171 | $171.00 | -$10.00 | Jordan Reyes | Equipment delivered Sep 11, not Sep 1 (delivery receipt) |

## PD-2026-001003 · Harbor Point Marine Supply Inc.

Partial payment: $1,500 paid, balance outstanding

| Effective | Type | Amount | Description |
|---|---|---:|---|
| 2026-06-15 | charge | +$4,200.00 | Initial premium — Commercial General Liability (365 days) |
| 2026-06-15 | charge | +$547.50 | Additional coverage premium — Hired & Non-Owned Auto (365 days) |
| 2026-06-16 | payment | -$1,500.00 | Payment received — simulated payment |

Balance **+$3,247.50** · reconciliation **reconciled** · pending payments +$0.00

## PD-2026-001004 · Copperleaf Dental Studio PLLC

Pending payment: checkout started, not completed

| Effective | Type | Amount | Description |
|---|---|---:|---|
| 2026-11-01 | charge | +$1,825.00 | Initial premium — Commercial General Liability (365 days) |

Balance **+$1,825.00** · reconciliation **reconciled** · pending payments +$1,825.00

## PD-2026-001005 · Northwind Freight Logistics LLC

Cancelled and refunded (pro-rata)

| Effective | Type | Amount | Description |
|---|---|---:|---|
| 2026-02-01 | charge | +$5,475.00 | Initial premium — Commercial General Liability (365 days) |
| 2026-02-01 | payment | -$5,475.00 | Payment received — simulated payment |
| 2026-08-01 | cancellation_credit | -$2,760.00 | Cancellation credit — Commercial General Liability (184 unused days) |
| 2026-07-28 | refund | +$2,760.00 | Refund issued — simulated payment |

Balance **+$0.00** · reconciliation **reconciled** · pending payments +$0.00

Revision history, Commercial General Liability:

| Rev | Effective | Days | Premium | Difference | By | Reason |
|---|---|---:|---:|---:|---|---|
| #1 | 2026-02-01 | 365 | $5,475.00 | charge | Avery Brooks | Policy issued |
| #2 | 2026-02-01 | 181 | $2,715.00 | -$2,760.00 | Avery Brooks | Business sold; insured requested cancellation |

## PD-2026-001006 · Bluebird Coffee Roasters

Failed payment: simulated card decline

| Effective | Type | Amount | Description |
|---|---|---:|---|
| 2026-12-01 | charge | +$1,460.00 | Initial premium — Commercial General Liability (365 days) |

Balance **+$1,460.00** · reconciliation **reconciled** · pending payments +$0.00

## PD-2026-001007 · Summit Ridge Architects PC

Multiple consecutive corrections: +$21.00 (Avery) then -$9.00 (Jordan), then paid

| Effective | Type | Amount | Description |
|---|---|---:|---|
| 2026-04-01 | charge | +$2,920.00 | Initial premium — Commercial General Liability (365 days) |
| 2026-04-01 | payment | -$2,920.00 | Payment received — simulated payment |
| 2026-07-01 | charge | +$822.00 | Additional coverage premium — Employment Practices Liability (274 days) |
| 2026-07-02 | payment | -$822.00 | Payment received — simulated payment |
| 2026-06-24 | debit_adjustment | +$21.00 | Effective date correction — Employment Practices Liability (274 → 281 days) |
| 2026-06-27 | credit_adjustment | -$9.00 | Effective date correction — Employment Practices Liability (281 → 278 days) |
| 2026-07-25 | payment | -$12.00 | Payment received — simulated payment |

Balance **+$0.00** · reconciliation **reconciled** · pending payments +$0.00

Revision history, Employment Practices Liability:

| Rev | Effective | Days | Premium | Difference | By | Reason |
|---|---|---:|---:|---:|---|---|
| #1 | 2026-07-01 | 274 | $822.00 | charge | Avery Brooks | New hires; EPL added |
| #2 | 2026-06-24 | 281 | $843.00 | +$21.00 | Avery Brooks | Employees onboarded Jun 24; coverage should start then |
| #3 | 2026-06-27 | 278 | $834.00 | -$9.00 | Jordan Reyes | Signed EPL application is dated Jun 27 |

## Live interview preview (not committed)

`POST /corrections/preview` for Cyber Liability on PD-2026-001001:

| Corrected date | Days | Revised premium | Adjustment | Balance after |
|---|---:|---:|---:|---:|
| 2026-09-16 | 107 | $214.00 | +$14.00 | +$14.00 |
| 2026-09-09 | 114 | $228.00 | +$28.00 | +$28.00 |
| 2026-09-26 | 97 | $194.00 | -$6.00 | -$6.00 |
| 2026-10-03 | 90 | $180.00 | -$20.00 | -$20.00 |
