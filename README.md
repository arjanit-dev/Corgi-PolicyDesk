# PolicyDesk

**Commercial insurance policy administration with an explainable, append-only ledger.**

Built for the Corgi engineering work trial, **Track 1: Policy administration**.

PolicyDesk has two roles:
- **Brokers** issue policies, change coverage mid-term, correct mistakes retroactively, and cancel with
  pro-rata refunds.
- **Policyholders** see their coverage, pay through real Stripe and PayPal sandboxes, and can trace
  every charge, payment, adjustment and refund back to the action that caused it.

All customers are fictional, all amounts are USD, and every payment provider runs in test / sandbox mode.

## Quick demo (one minute)

**Live app:** https://policydesk-app-omega.vercel.app (the API sleeps when idle: the first sign-in can
take up to a minute; the login page says so while it waits).

1. On the login page click **Avery Brooks (Broker)**.
2. Open **Policies → PD-2026-001001** (Juniper Lane Bakery). Base $3,650.00 and the Cyber Liability
   add-on $200.00 are both paid; the balance is **$0.00**.
3. On **Cyber Liability** click **Correct**, pick **Sep 16, 2026** (currently Sep 23).
4. The preview shows 100 → 107 days, $200.00 → $214.00, **adjustment +$14.00**, balance after $14.00.
   Open **How was this calculated?** for the formula. Try any other date; the preview recalculates.
5. Enter a reason, tick the known-loss confirmation (required because cover now starts earlier),
   **Confirm**.
6. **Statement** tab: the original $200.00 charge is still there; the +$14.00 correction is a separate
   line. **Reconciliation** tab: all checks pass.
7. Sign out, click **Maya Chen**: she sees $14.00 due with *"corrected to start 7 days earlier … At
   $2.00 per day for 7 days, this results in an additional charge of $14.00"*, and can pay it with
   Stripe (`4242 4242 4242 4242`) or PayPal sandbox.

Then: **Audit → Integration Log** shows the provider calls; **Audit → Reconciliation** checks the whole
book. To start over, the broker menu has **Reset demo data**.

**Evidence:** [evidence/](evidence/README.md) (real Stripe and PayPal sandbox runs, scenario exports,
test output).

| Document | Contents |
|---|---|
| [docs/FINANCIAL_LOGIC.md](docs/FINANCIAL_LOGIC.md) | Premium, correction, cancellation and refund rules; the complete $14 example; scenarios A–J; reconciliation |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System and data model diagrams, request, payment and correction flows, trade-offs |
| [docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md) | What every folder and file is for, and how they depend on each other |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | CI/CD pipeline, releasing to production, migrations, rollback, cold starts |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Dated decision log: what was decided, alternatives, trade-offs and open questions |
| [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md) | Stripe and PayPal setup, webhooks, integration log, failure recovery, what is verified |
| [evidence/](evidence/README.md) | Sandbox runs per provider, scenario exports, screenshots, test output |

---

## Features

### Broker
- **Overview:** live metrics (net written premium, collected, outstanding, credits, refunds), recent
  transactions and changes, and policies needing attention. Each metric shows its definition.
- **Customers:** create, edit, search, view policies and financial history, and create a portal login.
- **Policies:**
  - issue a policy with a base coverage and optional add-ons;
  - add coverage mid-term (prorated from its effective date);
  - **correct the effective date or annual premium retroactively**, with a server-calculated preview,
    a "How was this calculated?" breakdown, stale-preview protection, and a known-loss confirmation
    when cover is backdated;
  - cancel with a pro-rata preview and an automatic refund through the original provider.
- **Policy page:** summary, coverages with revision history, statement (ledger), payments and
  refunds, timeline, and audit trail.
- **Transactions, Refunds, Activity log:** book-wide views, with a "Check status" action for pending
  payments.
- **Reconciliation:** per policy and for the whole book, three read-only levels: ledger, payment
  records, and (on request) Stripe / PayPal records. See [FINANCIAL_LOGIC.md §14](docs/FINANCIAL_LOGIC.md#14-reconciliation).
- **Integration log:** every outbound provider call and inbound webhook, with references, timings,
  attempts, correlation IDs and sanitized errors; filterable.
- **Navigation:** ⌘K search across policies and customers, and notifications that open the exact
  payment or ledger line they refer to.

### Policyholder
- **Coverage:** an overview with the outstanding balance, active coverage, payments in progress and
  refunds on the way.
- **Plain-language explanations** for every line, generated from the calculation data, for example
  *"corrected to start 7 days earlier … At $2.00 per day for 7 days, this results in an additional
  charge of $14.00"*.
- **Payments:** pay all or part of a balance by card (Stripe Checkout) or PayPal; see payment status
  and receipts.
- **Statements and activity:** a statement per policy and a full activity history.

### Financial engine
- **Money:** integer cents and `Decimal`; one `ROUND_HALF_UP` per calculation.
- **Premium:** Actual/365 Fixed pro-rata, start inclusive and end exclusive, leap-year cap.
- **Ledger:** append-only, enforced by a PostgreSQL trigger, with six entry types and a documented
  sign convention.
- **Corrections:** computed against the latest premium position, so repeated corrections never
  double-charge.
- **Cancellation:** pro-rata, offsets debt first; refunds are limited to money actually received.

---

## Technology

| Layer | Stack |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript (strict), Tailwind CSS 4, shadcn/ui, Lucide, TanStack Query 5, React Hook Form + Zod 4, KaTeX, react-day-picker |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, PyJWT, bcrypt, httpx, stripe-python |
| Database | PostgreSQL 16 |
| Payments | Stripe (test mode, hosted Checkout), PayPal (sandbox, Orders v2) |
| Testing | pytest against real PostgreSQL, respx for PayPal HTTP mocks, Playwright E2E |
| Runtime | Docker Compose (db + backend + frontend) |

```
.
├── backend/
│   ├── app/
│   │   ├── api/            # auth, broker, portal, webhooks (FastAPI routers)
│   │   ├── core/           # config, db, security, errors, structured logging
│   │   ├── finance/        # pure calculation engine (no DB, no network)
│   │   ├── integrations/   # Stripe, PayPal, Simulated providers behind one protocol
│   │   ├── models/         # SQLAlchemy models
│   │   ├── schemas/        # Pydantic request models
│   │   └── services/       # transactions, locking, idempotency, ledger posting, views
│   ├── alembic/            # migrations 0001 (schema + triggers), 0002 (ledger seq), 0003 (integration log)
│   ├── scripts/            # seed.py (idempotent demo data), start.sh
│   └── tests/              # 63 tests
├── frontend/
│   ├── src/app/            # /login, /broker/*, /portal/*, /api/auth/*, /api/backend/* (BFF)
│   ├── src/components/     # ui/ (shadcn) and app/ (shell, ledger, formulas, date picker)
│   ├── src/features/       # payment, correction, cancellation, refund, search, notifications
│   └── tests/e2e/          # Playwright specs
├── docs/                   # financial logic, architecture, decision log, integrations
├── evidence/               # one real Stripe and one real PayPal sandbox run: screenshots, logs, API objects
├── .github/workflows/      # CI: backend tests, frontend type check / lint / build
├── docker-compose.yml      # local stack: db + backend + frontend
├── render.yaml             # backend deployment (Render Blueprint)
└── .env.example
```

---

## Quick start (Docker)

**Requirements:** Docker Desktop (or Docker Engine with Compose v2).

```bash
cp .env.example backend/.env      # then fill in the sandbox keys you have (all optional)
docker compose up --build -d
```

| Service | URL |
|---|---|
| App | http://localhost:3100 |
| API health | http://localhost:8100/api/health |
| API docs (development only) | http://localhost:8100/docs |
| PostgreSQL | `localhost:5433`, user / password / db `policydesk` |

**On start-up:**
- the backend container runs `alembic upgrade head`;
- it then seeds the demo data if the database is empty (`SEED_DEMO_DATA=true` in Compose);
- the seed is idempotent, so restarts never duplicate data.

**Running without credentials:** the app works with only the simulated provider. Stripe and PayPal
appear as payment options as soon as their keys are set. See [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

## Demo accounts

| Role | E-mail | Password |
|---|---|---|
| Broker: Avery Brooks | `broker@policydesk.example` | `Broker!Demo2026` |
| Broker: Jordan Reyes (second broker, for attribution) | `jordan@policydesk.example` | `Broker!Demo2026` |
| Policyholder: Juniper Lane Bakery (interview scenario) | `maya.chen@juniperlane.example` | `Customer!Demo2026` |
| Policyholder: Harbor Point Marine (balance due) | `grace@harborpointmarine.example` | `Customer!Demo2026` |
| Policyholder: Bluebird Coffee (failed payment) | `elena@bluebirdroasters.example` | `Customer!Demo2026` |
| Policyholder: Ridgeline Plumbing (paid up) | `dan@ridgelineplumbing.example` | `Customer!Demo2026` |

**Notes:**
- The login page has one-click buttons for each account.
- Passwords come from `DEMO_BROKER_PASSWORD` / `DEMO_CUSTOMER_PASSWORD`. Change them for any shared
  deployment.
- Shared demo accounts cannot change their own password, so one reviewer cannot lock out another.

**Sandbox test payments:**
- **Stripe:** card `4242 4242 4242 4242`, any future date, any CVC.
- **PayPal:** your sandbox *personal* (buyer) account.

### Seeded scenarios
All seeded payments use the **simulated** provider and are labelled "Simulated (no real money)".

| Policy | Customer | State |
|---|---|---|
| PD-2026-001001 | Juniper Lane Bakery | **Interview scenario:** $3,650 base paid; Cyber $730/yr from Sep 23, 2026 = $200, paid. Ready for the live correction |
| PD-2026-001002 | Ridgeline Plumbing | Paid; Equipment Breakdown start corrected 10 days **later** by Jordan: −$10.00, customer credit $10.00 |
| PD-2026-001003 | Harbor Point Marine | Active, partial payment, balance outstanding |
| PD-2026-001004 | Copperleaf Dental | Payment pending (checkout started, not completed) |
| PD-2026-001005 | Northwind Freight | Cancelled Aug 1, 2026 and refunded |
| PD-2026-001006 | Bluebird Coffee | Card declined, full balance outstanding |
| PD-2026-001007 | Summit Ridge Architects | EPL add-on mid-term, then two corrections: +$21.00 (Avery), −$9.00 (Jordan); the net $12.00 paid |

### Resetting the demo
**Data loss warning:** this deletes **all** data in the target database and re-seeds it. It is meant
for development and isolated demo environments only.

```bash
docker compose exec backend python -m scripts.seed --reset
```

With `ENABLE_DEMO_RESET=true`, brokers also get a **Reset demo data** button (the API endpoint is
disabled without the flag). With `ENVIRONMENT=production`, the CLI reset also refuses to run unless the
flag is set.

---

## Local development (without Docker for the app)

**Database:**
```bash
docker compose up -d db
```
This starts PostgreSQL on :5433 and creates `policydesk` and `policydesk_test`.

**Backend:**
```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp ../.env.example .env                # DATABASE_URL defaults to localhost:5433
alembic upgrade head
python -m scripts.seed                 # idempotent
uvicorn app.main:app --reload --port 8100
```

**Frontend:**
```bash
cd frontend
npm ci
echo "BACKEND_URL=http://localhost:8100" > .env.local
npm run dev -- --port 3100
```

### Environment variables
Every variable is listed and commented in [`.env.example`](.env.example). The important ones:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | SQLAlchemy URL (`postgresql+psycopg://…`) |
| `JWT_SECRET` | HS256 signing secret. **Required** in production; the app refuses to start with the dev default |
| `FRONTEND_URL`, `CORS_ORIGINS` | Checkout return URLs and allowed browser origins |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | Stripe test mode (`sk_test_` / `rk_test_` only) |
| `PAYPAL_CLIENT_ID`, `PAYPAL_CLIENT_SECRET`, `PAYPAL_WEBHOOK_ID`, `PAYPAL_BASE_URL` | PayPal sandbox |
| `ENABLE_SIMULATED_PAYMENTS` | Show the labelled simulated provider (default `true`) |
| `ENABLE_DEMO_RESET` | Allow the demo reset (default `false`) |
| `BACKEND_URL` (frontend) | Where the Next.js BFF forwards API calls. Server-side only |
| `COOKIE_SECURE` (frontend) | Defaults to `true` in production; `false` only for plain-HTTP local containers |

Secrets live only in `backend/.env` / `frontend/.env.local`, both git-ignored, or in the hosting
provider's secret store.

### Migrations
```bash
cd backend
alembic upgrade head                                   # apply
alembic revision --autogenerate -m "describe change"   # create (review the generated file)
```
- `0001` creates the schema, all constraints and the append-only triggers.
- `0002` adds the ledger `seq` column.
- `0003` adds `integration_events` and backfills it from existing payments, refunds and webhooks.

---

## Tests

**Backend** (needs PostgreSQL on :5433; uses the separate `policydesk_test` database):
```bash
cd backend && source .venv/bin/activate
pytest -q
```

**End-to-end** (needs a running stack with `ENABLE_DEMO_RESET=true` and the simulated provider; the
specs reset the demo data, so do not point them at data you want to keep):
```bash
cd frontend
npx playwright install chromium        # once
E2E_BASE_URL=http://localhost:3100 E2E_BACKEND_URL=http://localhost:8100 npx playwright test
```

**Frontend checks:**
```bash
cd frontend && npx tsc --noEmit && npx eslint src && npm run build
```

### Latest results (2026-12-23)

| Suite | Result |
|---|---|
| Backend (lint, tests) | **101 passed** (output: [evidence/test-results/](evidence/test-results/)) |
| Playwright E2E | **4 passed**: interview correction (with acknowledgment, revision history, reconciliation) → customer pays $14 → cancel with refund allocation → $372 refund split → book reconciliation and integration log; new business (create customer → issue → pay → add coverage → pay); invalid session cookie; session survives demo reset |
| TypeScript strict, ESLint | clean |
| `next build` (inside the frontend Docker image) | passes |

**Backend coverage:**
- **Financial engine:** initial and mid-term premium, ±7-day corrections, repeated and zero-value
  corrections, same-day boundaries, invalid dates, leap years, rounding, partial payments,
  overpayment credits, cancellation, refund limits, duplicate refund prevention.
- **Payments:** success, failure, pending, duplicate and concurrent webhooks, invalid signatures,
  out-of-order events, amount / currency mismatch, concurrent payment requests, PayPal capture
  idempotency.
- **Authorization:** broker vs policyholder permissions; customer data isolation.
- **Scenarios A–J** (`test_financial_scenarios.py`): repeated corrections, corrections after payment,
  partial payments, fractional cents, cancellation with debt, refund allocation, pending payments,
  payment after cancellation, zero-value corrections, stale previews, known-loss acknowledgment.
- **Reconciliation and invariants** (`test_reconciliation.py`): levels 1–3, deliberately broken
  records, the integration log, and eight random operation sequences checked after every step.

---

## Deployment

**Live** on free tiers (no card required):

| Component | Host | URL |
|---|---|---|
| Frontend | Vercel (`frontend/`, functions in `iad1`) | https://policydesk-app-omega.vercel.app |
| API | Render, Docker web service, Virginia ([`render.yaml`](render.yaml)) | https://policydesk-api-gavz.onrender.com |
| Database | Vercel Postgres (Neon), US East | private |
| CI | GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) | — |

**How a change reaches production:**
1. A push or pull request runs CI: backend tests, a production-mode start of the backend Docker image
   against an empty database, and frontend lint / build / type check.
2. Render deploys the API only after every check passes (`autoDeployTrigger: checksPass`). The new
   instance migrates the database, then must answer its health check (`/api/ping`) before it receives
   traffic.
3. Vercel builds and deploys the frontend.

**Cold starts:** the free API sleeps after 15 idle minutes. Opening any page wakes it in the
background, and a free uptime monitor on `/api/ping` keeps it awake.

First-time setup, environment variables, migrations policy, rollback and the cold-start measures:
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

**Notes:**
- Start-up refuses Stripe live keys and non-sandbox PayPal URLs, and refuses to start in production
  without a `JWT_SECRET`.
- The demo accounts and the "Reset demo data" action are intentional on this deployment: all data is
  fictional, and reviewers need to repeat the scenario. Demo accounts cannot change their passwords.

---

## Known limitations
- **Webhooks:** verified live for Stripe and PayPal. Payments are also confirmed server-side when the
  customer returns, so a missed webhook never loses a payment (see INTEGRATIONS.md).
- **Hosting:** free tiers; the API sleeps when idle (first request after a pause is slow).
- **Provider calls are synchronous** within the request; production would use a job queue for refunds
  and reconciliation.
- **Product scope:** one product, broker-entered annual premiums (no rating engine), and pro-rata
  cancellation only (no short-rate).
- **Not built:** claims, renewals, commissions, installments, taxes / fees, multi-currency, mid-term
  coverage removal or limit changes, e-mail, password reset.
- **Notifications:** read-state is stored per browser.
