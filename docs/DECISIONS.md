# Decision log

A short record of the decisions taken while building PolicyDesk for Corgi Track 1 (Policy
administration). Every entry describes a decision actually taken in this codebase, the
alternatives considered and the trade-off.

**Status:**
- **Accepted:** taken and implemented.
- **Open question:** a product or business assumption that a carrier or product owner should confirm
  before production.
- **Superseded:** replaced by a later entry.

All dates are 2026 (UTC). The build happened within one 48-hour work trial, so most entries share a date.

---

## Scope and product

### D-01 · One product, one premium model — 2026-12-23 · Accepted
**Decision:** a single product, the *Business Owner's Policy* (BOP):
- one base coverage: Commercial General Liability;
- four optional add-ons: Cyber, Hired & Non-Owned Auto, Equipment Breakdown, EPL.

Each coverage has a broker-entered annual premium. The options live in
`insurance_products.coverage_options` (JSONB).

**Alternatives:**
- A rating engine (class codes, territory, limits): out of scope for 48 h; the brief asks for
  "a simple premium calculation".
- A product catalogue with versioned rate tables: same reason.

**Trade-off:** the annual premium is an input, not a computed rate. All the financial difficulty
(proration, corrections, cancellation, refunds) is still exercised.

### D-02 · Explicitly out of scope — 2026-12-23 · Open question
**Decision:** not built, per the brief and to protect the core workflow:
- claims, renewals, broker commissions, underwriting;
- installment billing plans, taxes and fees;
- multi-currency;
- removing a coverage mid-term or changing a coverage limit (other than through cancellation);
- e-mail notifications;
- password reset.

**Why:** a smaller application that is correct end-to-end beats a wide, unfinished one.

**Open question:** build order after the core workflow. Proposed: installments, then short-rate
cancellation, then renewals.

---

## Architecture

### D-03 · Modular monolith (Next.js + FastAPI + PostgreSQL) — 2026-12-23 · Accepted
**Decision:** one FastAPI service holds all business logic, in layered packages:
- `api` → `services` → `finance` (pure), plus `integrations`;
- one PostgreSQL database;
- Next.js for the UI and a thin BFF.

**Alternatives:**
- Microservices (billing, policy, payments): rejected. Money operations need one ACID transaction
  across policy, ledger, payment and audit rows.
- Next.js-only full stack: rejected. Python `Decimal` and pytest give a clearer, independently
  testable financial core.

### D-04 · Local JWT auth behind an httpOnly cookie — 2026-12-23 · Open question
**Decision:**
- users table with bcrypt (cost 12);
- the backend issues an HS256 JWT (8 h);
- the Next.js login route stores it in an httpOnly, SameSite=Lax cookie;
- a BFF route forwards an allow-list of API paths with `Authorization: Bearer`;
- the backend re-reads user and role on every request.

**Alternatives:** Supabase Auth, suggested in the brief. It adds an external dependency and network
calls in tests, and needs a hosted project to demo.

**Trade-off:** no SSO, MFA or password reset; a revoked JWT stays valid until expiry, but deactivated
users are rejected immediately because the user row is re-read.

**Open question:** a managed identity provider (Supabase Auth, Auth0) is the production path once SSO,
password reset and MFA are needed; the token boundary in the BFF keeps that swap local.

### D-05 · Hosted payment pages, not embedded card fields — 2026-12-23 · Accepted
**Decision:** Stripe Checkout (hosted) and the PayPal Orders v2 approval page.

**Why:** card data never reaches PolicyDesk (minimal PCI scope), both are fast to integrate, and
both have first-class sandbox support.

**Trade-off:** less control over the payment UI; one redirect.

### D-06 · Provider abstraction with one payment state machine — 2026-12-23 · Accepted
**Decision:** each provider implements the same protocol:
`create_checkout`, `fetch_payment_state`, `cancel_checkout`, `refund`, `parse_webhook`.

They return neutral value objects, so `services/payments.py::apply_payment_state` is the single place
where a payment changes state, for all providers.

**Why:** redirects, webhooks, the broker's "Check status" and the simulated provider share one code
path, so idempotency and ordering rules are implemented and tested once.

### D-07 · A labelled simulated provider next to the real ones — 2026-12-23 · Open question
**Decision:** keep a `simulated` provider, used for:
- the seed data (historical payments);
- CI without credentials;
- a deterministic demo.

Every simulated row has `is_simulated = true`, and the UI labels it "Simulated (no real money)".
`ENABLE_SIMULATED_PAYMENTS=false` hides it from customers.

**Alternatives:** create real sandbox payments for seeds. That is slow, needs credentials in CI, and
seeds would not be repeatable.

**Open question:** whether a public deployment should offer "Simulated" at all, or only Stripe and
PayPal (`ENABLE_SIMULATED_PAYMENTS=false`).

---

## Financial model

### D-08 · Integer cents, `Decimal`, round once with ROUND_HALF_UP — 2026-12-23 · Accepted
**Decision:**
- amounts are stored as `BIGINT` cents;
- intermediate values use `Decimal`;
- each calculated amount is rounded once, at the end;
- `float` is rejected by the money helpers.

**Why:** no binary floating-point error, and no drift from multiplying a rounded daily rate
(`100 × $2.74 = $274.00` vs the correct `$273.97`).

### D-09 · Actual/365 Fixed, capped at the annual premium — 2026-12-23 · Open question
**Decision:** `premium = annual × days / 365`, start inclusive and end exclusive, denominator always
365. A single period is capped at its annual premium, so a 366-day leap-year term costs exactly the
quoted annual premium.

**Alternatives:**
- Actual/Actual (divide by 366 in leap years): the daily rate changes by year, which is harder to
  explain.
- Monthly pro-rata: imprecise for mid-month changes.

**Open question:** the cap is a customer-friendly product choice; a carrier may prefer Actual/Actual.

### D-10 · Append-only ledger with a documented sign convention — 2026-12-23 · Accepted
**Decision:**
- six entry types: charge, debit adjustment, credit adjustment, cancellation credit, payment, refund;
- signed amounts from the customer's point of view;
- balance is the sum of the amounts;
- a PostgreSQL trigger forbids `UPDATE` and `DELETE` on `ledger_entries` and `coverage_revisions`;
- check constraints enforce signs and references;
- partial unique indexes allow at most one entry per payment, refund and revision.

**Alternatives:**
- A stored balance column: can drift from history.
- Mutable charges: lose the audit trail the brief requires.

**Trade-off:** balances are summed on read (fine at this scale; snapshots would be added at volume).

### D-11 · Corrections = new revision + delta against the premium position — 2026-12-23 · Accepted
**Decision:**
- a correction writes coverage revision *n+1* (superseding *n*);
- it writes at most one adjustment, `revised premium − premium already recognised for the coverage`;
- no entry when the difference is zero;
- the adjustment references the original charge.

**Alternatives:**
- Reverse the original charge and re-charge in full: more noise on the customer statement
  ("−$200, +$214" instead of "+$14").
- Diff against the *original* charge: double-charges on the second correction.

**Why:** satisfies "preserve the original charge and show the correction separately", and is
idempotent across repeated corrections.

### D-12 · Corrections keep the end date; base corrections move the policy start — 2026-12-23 · Accepted
**Decision:**
- a correction changes the effective date and/or the annual premium, never the coverage end date
  (ending early is a cancellation);
- correcting the base coverage start date also corrects the policy start date;
- the policy can never start after one of its add-ons.

### D-13 · Pro-rata cancellation, no short-rate penalty — 2026-12-23 · Open question
**Decision:**
- earned premium = `annual × days in force / 365` per coverage;
- the unearned part of the premium position is credited back;
- coverages that had not started are credited in full;
- credits first offset outstanding debt.

**Alternatives:** short-rate tables or a minimum earned premium. Common in commercial lines, but they
need carrier-specific rules.

**Open question:** real BOP policies often apply short-rate on insured-requested cancellation;
pro-rata here is a deliberate simplification.

### D-14 · Refunds: min(credit, money received), newest payment first, original provider — 2026-12-23 · Accepted
**Decision:**
- `refundable = min(credit after pending refunds, sum of each successful payment's unrefunded amount)`;
- allocated to the newest payments first;
- each part is refunded through the provider that took that payment;
- refund rows are inserted as `pending` under the policy lock before the provider is called.

**Why:** a refund can never exceed what was paid, a double click cannot refund twice, and money goes
back where it came from.

**Alternative:** oldest first. Newest first means fewer provider calls in the common
"recent add-on payment" case, and a smaller refund on the large original payment.

### D-15 · Cancellation issues the refund in the same action (opt-out) — 2026-12-23 · Open question
**Decision:** the cancellation request has `issue_refund: true` by default, so the refund is requested
right after the cancellation commits. The broker can still refund later from the policy page.

**Open question:** some carriers require a separate approval step before a refund is released.

---

## Reliability

### D-16 · Never mark paid from a redirect — 2026-12-23 · Accepted
**Decision:** the return page calls `POST /portal/payments/{id}/confirm`; the backend asks the provider
for the real state. For PayPal, the capture uses `PayPal-Request-Id: capture-<payment id>`, so it is
safe to repeat. Webhooks reach the same state machine.

**Also:** a broker-side "Check status" (added 2026-12-23) resolves payments that stayed `pending`
because the customer closed the tab, without needing webhooks.

### D-17 · Idempotency at three levels — 2026-12-23 · Accepted
| Level | Mechanism |
|---|---|
| Client | Every money-moving POST requires an `Idempotency-Key` header, generated per user action |
| Provider | Stripe idempotency keys `checkout-<id>` and `refund-<id>`; PayPal `PayPal-Request-Id` |
| Database | Unique `(provider, external_event_id)` for webhooks, one `pending` payment per policy, unique ledger entry per payment / refund / revision |

### D-18 · Locking: pessimistic on the policy row, optimistic version for previews — 2026-12-23 · Accepted
**Decision:**
- every financial mutation takes `SELECT ... FOR UPDATE` on the policy, then on the payment or refund
  (fixed lock order, no deadlocks);
- previews return `lock_version`; confirming a stale preview returns `409 stale_preview`.

### D-19 · Amount / currency mismatches are flagged, not credited — 2026-12-23 · Accepted
**Decision:** if the provider reports a different amount or currency, the payment is not credited; an
audit entry records it for manual review. A late success after expiry or cancellation *is* recorded
(the money really moved) and becomes a credit if nothing is owed.

### D-20 · Deterministic statement order (`seq` column) — 2026-12-23 · Accepted
**Context:** entries written in the same transaction (a cancellation credit and the refunds it
triggers) shared `recorded_at`, and the statement order was unstable between reloads.

**Decision:** migration `0002` adds an identity column `seq`; statements order by
`recorded_at, seq`.

---

## Integrations and environment

### D-21 · Stripe: restricted test key, card only, adaptive pricing off — 2026-12-23 · Accepted
**Decision:** a restricted `rk_test_` key; the backend refuses any non-test key at start-up.
Checkout Sessions use `allowed_payment_method_types=["card"]` and disable adaptive pricing, so the
customer is always charged exactly the USD amount on the statement.

### D-22 · Sandbox-only guards in configuration — 2026-12-23 · Accepted
**Decision:** settings validation rejects Stripe keys that are not `sk_test_` / `rk_test_` and PayPal
base URLs that are not sandbox. Secrets are read only server-side from environment variables, never
committed (`.env` is git-ignored), and never logged.

### D-23 · Demo data and safe reset — 2026-12-23 · Accepted
**Decision:**
- an idempotent seed creates seven fictional US businesses through the real service layer, including
  the interview scenario;
- the "Reset demo data" button and its API endpoint require `ENABLE_DEMO_RESET=true`; the CLI
  `--reset` refuses in production unless the same flag is set;
- seeded users and customers get stable UUIDv5 ids, so a reset does not invalidate open sessions;
- shared demo accounts cannot change their password, so one reviewer cannot lock out another.

---

## User experience

### D-24 · Customer-facing explanations generated from calculation data — 2026-12-23 · Accepted
**Decision:** every ledger entry and policy event stores a plain-language explanation built from the
same calculation object that produced the amount, e.g. "corrected to start 7 days earlier … At $2.00
per day for 7 days, this results in an additional charge of $14.00". Nothing is hard-coded per
scenario.

### D-25 · Formulas typeset with KaTeX — 2026-12-23 · Accepted
**Decision:** the backend's formula strings (`$730.00 × 107 days / 365 = $214.0000 → $214.00`) are
parsed and typeset with KaTeX in the app's typeface. Copying a formula yields the plain text.

### D-26 · Action panels slide in from the right — 2026-12-23 · Accepted
**Decision:** correction, cancellation, payment and refund flows open as right-side panels rather than
centred modals, so the policy stays visible behind the calculation. The ⌘K search palette is the one
centred dialog.

### D-27 · Notification read-state stored in the browser — 2026-12-23 · Open question
**Decision:** notifications are real `policy_events` from the database; only the "read" marker lives
in `localStorage`.

**Trade-off:** no extra table, but read-state does not follow the user across devices. For production,
store it server-side.

### D-28 · Hosting: Vercel (frontend, database) + Render (API) — 2026-12-23 · Accepted
**Decision:** the Next.js frontend runs on Vercel, PostgreSQL on Vercel Postgres (Neon, free, US East),
and the FastAPI backend as a Docker web service on Render's free plan (`render.yaml`, region Virginia),
so all three run in the same region. The API uses Neon's direct (unpooled) URL: one small instance
needs few connections, and it avoids pooler issues with migrations and prepared statements. The
browser only talks to the Vercel app; the BFF route calls the API server-side, so the session cookie
stays first-party and no CORS is needed for the browser. The deployment is seeded with the fictional
demo book, and the demo broker can reset it so reviewers can repeat the $14 correction.

**Alternatives:** Render's free PostgreSQL would keep the API and database in one Blueprint, but it
expires 30 days after creation, which could take the demo down while it is still being reviewed.
Fly.io / Railway need a card on file.

**Trade-off:** one connection string is copied from Vercel to Render by hand. Render's free service
sleeps when idle, so the first request after a pause takes about a minute.

### D-29 · CI gates deployment — 2026-12-23 · Accepted
**Decision:** GitHub Actions runs the backend suite against a real PostgreSQL service and the frontend
type check, lint and production build. Render redeploys only after those checks pass
(`autoDeployTrigger: checksPass`). Playwright E2E stays local: it needs the full stack and demo reset.

---

## Open items (not decisions)
- Webhook delivery has been verified only by automated tests with signed fixtures, not yet against
  live sandbox deliveries (see [INTEGRATIONS.md](INTEGRATIONS.md)).
- The public deployment is configured (`render.yaml`, Vercel project settings in the README); going live is in progress.
