# Architecture

PolicyDesk is a **modular monolith**:
- **Frontend:** a Next.js app that is both the UI and a thin backend-for-frontend (BFF).
- **Backend:** a FastAPI service that owns all business rules.
- **Database:** PostgreSQL, the single source of truth.

Payment providers (Stripe, PayPal) are reached only from the backend.

## 1. System overview

```mermaid
flowchart TD
    subgraph Browser
        UI["React UI (broker + policyholder)"]
    end

    subgraph Next["Next.js 16 (frontend/) · Vercel iad1"]
        Pages["App Router pages"]
        Proxy["proxy.ts · role-based redirects"]
        BFF["/api/backend/* · BFF route handler"]
        Auth["/api/auth/login · logout · sets httpOnly cookie"]
        Wake["/api/wake · cold-start warm-up"]
    end

    subgraph API["FastAPI (backend/) · Render Virginia"]
        Routers["api/ · auth · broker · portal · webhooks"]
        Services["services/ · policies · payments · refunds · webhooks · views · reconciliation · integration_log"]
        Finance["finance/ · pure calculation engine"]
        Integrations["integrations/ · Stripe · PayPal · Simulated"]
    end

    DB[("PostgreSQL 16 · Neon us-east-1 · append-only ledger")]
    Stripe["Stripe (test mode)"]
    PayPal["PayPal (sandbox)"]

    UI --> Pages
    UI -- "fetch /api/backend/* (cookie)" --> BFF
    UI -- "credentials" --> Auth
    UI -. "once per tab" .-> Wake
    Wake -- "GET /api/health" --> Routers
    Proxy -.-> Pages
    BFF -- "Bearer JWT" --> Routers
    Auth -- "POST /api/auth/login" --> Routers
    Routers --> Services
    Services --> Finance
    Services --> Integrations
    Services --> DB
    Integrations -- "HTTPS" --> Stripe
    Integrations -- "HTTPS" --> PayPal
    Stripe -- "signed webhooks" --> Routers
    PayPal -- "signed webhooks" --> Routers
    UI -. "hosted checkout redirect" .-> Stripe
    UI -. "approval redirect" .-> PayPal
```

### Layer responsibilities

| Layer | Owns | Must not |
|---|---|---|
| `finance/` | Money math, date math, sign convention, explanations | Touch the DB, network or clock |
| `services/` | Transactions, locking, idempotency, ledger posting, events, audit | Contain provider-specific API code |
| `integrations/` | Translating Stripe / PayPal APIs into neutral value objects | Write to the DB |
| `api/` | HTTP, authentication, role checks, request validation (Pydantic) | Contain business rules |
| Next.js BFF | Holding the session cookie, forwarding to an allow-list of API paths | Make authorization decisions |
| React UI | Presentation, previews, forms (React Hook Form + Zod) | Calculate any amount that is persisted |

### Why a modular monolith
- **Atomicity:** every money operation needs one ACID transaction across policy, ledger, payment and
  audit rows. A single PostgreSQL database and a single service give that without distributed
  transactions or message queues.
- **Room to split later:** the boundaries are still explicit. `finance/` is a pure library and
  `integrations/` sits behind a protocol, so either could be extracted if it ever had to scale on its own.

## 2. Data model

```mermaid
erDiagram
    users }o--o| customers : "policyholder login"
    customers ||--o{ policies : holds
    insurance_products ||--o{ policies : "product of"
    policies ||--|{ coverages : has
    coverages ||--|{ coverage_revisions : "versioned by"
    coverage_revisions |o--o| coverage_revisions : supersedes
    policies ||--o{ policy_events : timeline
    policies ||--o{ ledger_entries : statement
    policies ||--o{ payments : "paid by"
    payments ||--o{ refunds : "refunded by"
    ledger_entries }o--o| coverage_revisions : "premium entries"
    ledger_entries }o--o| payments : "payment entry"
    ledger_entries }o--o| refunds : "refund entry"
    ledger_entries }o--o| ledger_entries : "adjusts original charge"
    ledger_entries }o--o| policy_events : "caused by"
    webhook_events }o--o| payments : about
    webhook_events }o--o| refunds : about
    policies ||--o{ audit_logs : "audited in"
```

| Table | Purpose | Key constraints |
|---|---|---|
| `users` | Brokers and policyholder logins (bcrypt hashes) | `email` unique; role ∈ {broker, policyholder}; policyholder ⇔ `customer_id` set |
| `customers` | Insured businesses | `state` is 2 chars |
| `insurance_products` | One product (BOP) with coverage options in JSONB | `code` unique |
| `policies` | Term, status, cancellation data, `lock_version` | `end > start`, term ≤ 366 days, cancellation date inside term, status ⇔ cancellation date |
| `coverages` | Base and additional coverages of a policy | one base per policy (partial unique index), `(policy_id, code)` unique |
| `coverage_revisions` | **Append-only** history of each coverage's terms, with the full calculation | `revision_number` unique per coverage, chain via `supersedes_revision_id`, `covered_days = end − effective` |
| `policy_events` | Human-readable timeline (broker and customer wording), idempotency keys | `idempotency_key` unique |
| `ledger_entries` | **Append-only** signed money movements | sign check per type, reference checks, unique per payment / refund / revision, `seq` identity |
| `payments` | Provider checkout attempts and their state | one `pending` per policy (partial unique), unique provider order / payment ids, `idempotency_key` unique, USD only |
| `refunds` | Refunds against a specific payment | unique provider refund id, `idempotency_key` unique |
| `webhook_events` | Every verified provider event, deduplicated | `(provider, external_event_id)` unique |
| `audit_logs` | Who did what, when, with which request id | indexed by entity, policy and time |
| `integration_events` | Every outbound provider call and inbound webhook: operation, status, reference, timing, attempt, correlation id, sanitized error | no foreign keys (written in its own transaction, D-33); indexed by time, payment, refund and policy |

### Effective time vs recorded time
- **Effective dates:** `ledger_entries.effective_date`, `policy_events.effective_date` and
  `coverage_revisions.effective_date` say *when an amount applies to the coverage*.
- **Recorded times:** `recorded_at`, `occurred_at` and `created_at` (UTC) say *when the system learned
  about it*.
- **Reconstruction:** a policy's full history can be rebuilt by replaying `coverage_revisions` and
  `ledger_entries` in `seq` order. Every balance is the sum of its ledger rows, and every row links to the
  revision, payment or refund that caused it.

### Append-only enforcement
Migration `0001` installs the `forbid_mutation()` trigger on `ledger_entries` and `coverage_revisions`.
It rejects any `UPDATE` or `DELETE` at the database level, so even a bug or a manual SQL session cannot
rewrite financial history. The only exception is the demo reset script: it uses `TRUNCATE`, which
row-level triggers do not intercept. The UI reset requires `ENABLE_DEMO_RESET=true`, and the CLI
reset refuses to run in production without it.

## 3. Request lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant N as Next.js BFF
    participant A as FastAPI
    participant S as Service
    participant F as finance/
    participant D as PostgreSQL

    B->>N: POST /api/backend/broker/policies/{id}/coverages/{cid}/corrections · cookie pd_session, Idempotency-Key
    N->>N: path in allow-list?
    N->>A: same request + Authorization: Bearer <JWT>
    A->>A: verify JWT signature, issuer, expiry
    A->>D: re-read user (active? role? customer link?)
    A->>A: require broker role · validate body (Pydantic)
    A->>S: apply_correction(...)
    S->>D: idempotency key already used? → return original result
    S->>D: SELECT policy ... FOR UPDATE
    S->>S: expected_version == lock_version? else 409 stale_preview
    S->>F: calculate_correction(current terms, revised terms, premium position)
    F-->>S: CorrectionResult (amounts, formula, explanation)
    S->>D: INSERT policy_event, coverage_revision, ledger_entry, audit_log · lock_version += 1
    S->>D: COMMIT
    A-->>N: 201 policy detail
    N-->>B: 201 (on 401 the BFF also clears the cookie)
```

### Authentication and authorization
- **Login:** `POST /api/auth/login` checks the bcrypt hash, with a constant-time dummy check for
  unknown e-mails, and returns a JWT (HS256, 8 h). The Next.js login route stores it in an
  **httpOnly, SameSite=Lax** cookie (`Secure` in production). Browser JavaScript never sees the token.
- **BFF forwarding:** the BFF forwards only `broker/*`, `portal/*`, `auth/me`, `auth/notifications` and
  `auth/password`. Webhook routes are not reachable through it.
- **Per-request checks:** the backend re-reads the user on every request, so deactivation and role
  changes take effect immediately. `broker` and `policyholder` FastAPI dependencies guard each router.
- **Customer isolation:** portal endpoints **never accept a customer id** from the client. It always
  comes from the authenticated user. Another customer's resource returns `404`, not `403`, so its
  existence is not revealed.
- **Frontend redirects:** `proxy.ts` only does optimistic redirects. It decodes the token without
  verifying it, which is acceptable because the backend verifies every call.

## 4. Payment processing

```mermaid
sequenceDiagram
    autonumber
    participant C as Customer (browser)
    participant A as FastAPI
    participant D as PostgreSQL
    participant P as Stripe / PayPal

    C->>A: POST /portal/payments {policy, provider, amount?} + Idempotency-Key
    A->>D: lock policy · amount ≤ outstanding · no other pending payment
    A->>D: INSERT payment (pending) · COMMIT
    A->>P: create Checkout Session / Order (provider idempotency key)
    A->>D: store provider order id + checkout URL
    A-->>C: checkout URL
    C->>P: pay / approve on the provider's hosted page
    par Return redirect
        P-->>C: redirect to /portal/payments/return
        C->>A: POST /portal/payments/{id}/confirm
        A->>P: fetch real state (PayPal: capture with PayPal-Request-Id)
    and Webhook
        P->>A: POST /api/webhooks/{provider} (signed)
        A->>A: verify signature
        A->>D: INSERT webhook_event ON CONFLICT DO NOTHING
    end
    A->>D: lock policy → lock payment · check reference, amount, currency
    A->>D: pending → succeeded · INSERT ledger payment entry (unique per payment) · event · audit
```

The same flow as a decision chart. Whichever of the redirect, the webhook or "Check status" arrives
first does the work; the others find the payment already settled:

```mermaid
flowchart TD
    Start["Customer clicks Pay"] --> Slot{"Another payment pending on this policy?"}
    Slot -- "yes" --> R409["409 payment_in_progress"]
    Slot -- "no" --> Reserve["INSERT payment (pending) · COMMIT"]
    Reserve --> Create{"Provider creates checkout / order?"}
    Create -- "outage" --> Failed1["payment → failed, 'No money was taken'"]
    Create -- "ok" --> Hosted["Customer pays on the provider's page"]
    Hosted --> Signal["Redirect, webhook or Check status"]
    Signal --> Ask["Backend asks the provider (never trusts the redirect)"]
    Ask --> Lock["Lock policy → lock payment"]
    Lock --> Settled{"Already succeeded?"}
    Settled -- "yes" --> Noop["No-op (duplicate / out of order)"]
    Settled -- "no" --> Match{"Amount, currency and payment reference match?"}
    Match -- "no" --> Flag["Flag payment_mismatch, not credited"]
    Match -- "yes" --> State{"Provider state"}
    State -- "succeeded" --> Post["payment → succeeded, one ledger entry (−amount)"]
    State -- "failed / expired / canceled" --> Failed2["payment → failed / canceled · no ledger entry"]
    State -- "pending" --> Wait["Stay pending, no ledger entry"]
```

The payment state machine is `services/payments.py::apply_payment_state`. Redirect confirmation,
webhooks, the broker's "Check status" and the simulated provider all go through it.

**State transitions:**

| From → to | Allowed? | Ledger effect |
|---|---|---|
| `pending → succeeded` | Yes | Writes the single `payment` ledger entry |
| `pending → failed` / `canceled` | Yes | None |
| `failed` / `canceled → succeeded` | Yes. Money that really moved is recorded, never lost | Writes the payment entry |
| `succeeded → anything` | **Ignored** (out-of-order or stale events) | None |
| Duplicate success | Returns `duplicate` | None (`uq_ledger_payment` also blocks it) |

**Protections:**

| Concern | Mechanism |
|---|---|
| Redirect spoofing | A redirect never marks a payment paid; the backend asks the provider |
| Wrong amount / currency / object | Compared with our record; a mismatch is flagged and **not credited** |
| Double submit | `Idempotency-Key` header (8–80 chars) on every money-moving POST; partial unique index allows one `pending` payment per policy |
| Duplicate provider calls | Stripe idempotency keys `checkout-<payment id>` and `refund-<refund id>`; PayPal `PayPal-Request-Id` on order, capture and refund |
| Duplicate / concurrent webhooks | `INSERT ... ON CONFLICT DO NOTHING` + `SELECT ... FOR UPDATE` on `(provider, external_event_id)` |
| Out-of-order webhooks | State machine ignores stale transitions; `succeeded` is terminal |
| Race between redirect and webhook | Both lock the policy row, then the payment row (fixed lock order); `uq_ledger_payment` is the final guard |
| Provider outage | Checkout creation failure marks the payment `failed` (no money taken, slot freed); refund failure leaves it `pending` for retry |
| Retry semantics | Webhooks answer 200 for processed / duplicate / ignored / permanently rejected events and 500 only for unexpected errors, so the provider retries those |

## 5. Financial transaction lifecycle

| Action | Rows written (one transaction) | Ledger |
|---|---|---|
| Issue policy | policy, coverages, revision 1 per coverage, event, audit | `charge` per coverage |
| Add coverage | coverage, revision 1, event, audit | `charge` from effective date to policy end |
| Correct coverage | revision n+1 (supersedes n), event, audit | `debit_adjustment` / `credit_adjustment` = revised − position (none if 0) |
| Payment succeeds | payment update, event, audit | `payment` (−) |
| Cancel policy | `cancellation` revision per coverage, policy status, event, audit | `cancellation_credit` per coverage with unearned premium |
| Refund requested | pending refund rows (allocated newest payment first), event, audit | none yet |
| Refund succeeds | refund update, event, audit | `refund` (+) |

The formulas are in [FINANCIAL_LOGIC.md](FINANCIAL_LOGIC.md).

### A correction, step by step

```mermaid
flowchart TD
    Open["Broker opens Correct on a coverage"] --> Pick["Picks a new effective date (and optionally a new annual rate)"]
    Pick --> Preview["POST …/corrections/preview · server calculates, writes nothing"]
    Preview --> Show["Shows days, premium, adjustment, balance after, formula, expected_version"]
    Show --> Change{"Another date?"}
    Change -- "yes" --> Pick
    Change -- "no" --> Earlier{"Start moved earlier?"}
    Earlier -- "yes" --> Ack["Known-loss confirmation required"]
    Earlier -- "no" --> Reason
    Ack --> Reason["Reason (required) → Confirm, Idempotency-Key + expected_version"]
    Reason --> LockP["Lock policy row"]
    LockP --> Fresh{"lock_version still = expected_version?"}
    Fresh -- "no" --> Stale["409 stale_preview, refresh the preview"]
    Fresh -- "yes" --> Calc["adjustment = revised premium − premium already recognised"]
    Calc --> Rev["Append revision n+1 (previous revision, balances, actor, reason)"]
    Rev --> Zero{"adjustment = 0?"}
    Zero -- "yes" --> NoEntry["No ledger entry, nothing to pay"]
    Zero -- "> 0" --> Debit["debit_adjustment, references the original charge"]
    Zero -- "< 0" --> Credit["credit_adjustment, references the original charge"]
    NoEntry --> Audit["Event + audit · lock_version + 1 · COMMIT"]
    Debit --> Audit
    Credit --> Audit
```

## 6. Concurrency model

- **Pessimistic locking:** every mutation of a policy's money takes `SELECT ... FOR UPDATE` on the
  `policies` row first, then on the payment or refund row. The single lock order prevents deadlocks
  between webhooks, redirects and broker actions.
- **Optimistic check for previews:** `policies.lock_version` is bumped by every financial change.
  Correction and cancellation confirmations must send the version from their preview, so a broker
  cannot confirm numbers that are already out of date.
- **Database as the last line of defence:** partial unique indexes guarantee *at most one* ledger entry
  per payment, refund and revision, and *at most one* pending payment per policy, even if application
  logic were bypassed. Tests exercise concurrent duplicate webhooks, concurrent payment creation and
  concurrent refunds with real threads against PostgreSQL.

## 7. Observability and error handling

- **Logging:** structured JSON logs to stdout with a request id, which is also returned as the
  `x-request-id` header and stored on audit rows. The logged fields are an allow-list: path (without
  query string), method, status, duration, provider, event type, entity ids and outcome. Request bodies,
  tokens, card data and secrets are never logged.
- **Error envelope:** errors use one shape, `{"error": {"code", "message", "details"}}`. Business-rule
  violations return 422, conflicts 409, missing or foreign resources 404, provider outages 502/503.
  Unexpected exceptions return a generic 500 without stack traces.
- **Integration log:** provider calls go through `InstrumentedProvider`, which records each call in
  `integration_events` with its duration and the request id as correlation id, in a separate
  transaction so failures are kept even when the request rolls back.
- **Reconciliation:** `services/reconciliation.py` recomputes balances from raw rows and compares them
  with payment records and, on request, with Stripe / PayPal. It is read-only
  ([FINANCIAL_LOGIC.md §14](FINANCIAL_LOGIC.md#14-reconciliation)).
- **Health check:** `/api/health` checks the database and reports the enabled providers.
  `/docs` (OpenAPI) is disabled in production.

## 8. Frontend structure

```
frontend/src/
  app/                 App Router: /login, /broker/*, /portal/*, /api/auth/*, /api/backend/[...path]
  components/ui/       shadcn/ui primitives (dialogs restyled as right-side panels)
  components/app/      shell, ledger table, money tables, date picker, KaTeX formula rendering
  features/            pay flow, payment details, correction / cancellation / refund panels,
                       notifications, ⌘K search, account settings
  hooks/ lib/ types/   TanStack Query helpers, formatting, API types
```

- **Data fetching:** all server state goes through TanStack Query. Queries poll every 5 s while a payment
  is pending, so a webhook's effect appears without a reload.
- **Previews:** correction and cancellation previews come from backend preview endpoints, so the broker
  sees exactly the numbers that will be posted.
- **Formulas:** they are typeset with KaTeX from the server's formula strings. Copying a formula
  yields the plain-text version.

## 9. Engineering trade-offs

| Decision | Benefit | Cost |
|---|---|---|
| Monolith + single Postgres | Real ACID transactions for money, simple to run and explain | One deployable to scale as a whole |
| Hosted checkout (Stripe Checkout, PayPal approval page) | Card data never touches our servers (minimal PCI scope), fast to build | Less control over the payment UI; an extra redirect |
| Append-only ledger + revisions | Complete, explainable history; corrections are additive | More rows; reports must sum rather than read a field |
| Balance computed on read (sum of ledger rows) | No cached balance that can drift | Summation per request; fine at this scale, would need snapshots at high volume |
| Local JWT auth instead of Supabase Auth | No external dependency, fully testable | No SSO, MFA or password reset flows |
| BFF + httpOnly cookie | Token not reachable from JS; one origin for the browser | An extra hop through Next.js |
| Synchronous provider calls in the request | Simple, immediate feedback | A slow provider slows the request; production would move refunds and reconciliation to a job queue |
| Simulated provider kept alongside real ones | Deterministic seeds, CI without credentials | Must be clearly labelled (it is: `is_simulated`, UI badges) and can be disabled with `ENABLE_SIMULATED_PAYMENTS=false` |
