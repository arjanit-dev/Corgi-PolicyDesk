# Project structure

What every folder and file is for, and how they depend on each other. Generated UI primitives
(`frontend/src/components/ui/`) are listed once as a group.

## 1. How the parts depend on each other

Arrows point from the caller to what it uses. Nothing points back up: `finance/` knows nothing about
the database, and `integrations/` knows nothing about the ledger.

```mermaid
flowchart TD
    subgraph FE["frontend/ (Next.js)"]
        Pages["src/app/broker/* · src/app/portal/* · pages"]
        Features["src/features/* · dialogs, panels, search, notifications"]
        Comp["src/components/app/* · shell, tables, date picker, formulas"]
        Lib["src/lib/api.ts · browser API client"]
        BFF["src/app/api/backend/[...path] · BFF proxy"]
        AuthRoutes["src/app/api/auth/* · login · logout"]
        Wake["src/app/api/wake · cold-start warm-up"]
    end

    subgraph BE["backend/app (FastAPI)"]
        Main["main.py · app factory, /api/ping, /api/health"]
        Api["api/ · auth · broker · portal · webhooks · deps"]
        Services["services/ · policies · payments · refunds · webhooks · views · reconciliation · integration_log"]
        Finance["finance/ · premium · corrections · cancellation · refunds · ledger · money"]
        Integrations["integrations/ · base · stripe · paypal · simulated"]
        Models["models/ · schemas/"]
        Core["core/ · config · db · security · errors · logging · clock"]
    end

    DB[("PostgreSQL")]

    Pages --> Features --> Comp
    Features --> Lib
    Pages --> Lib
    Lib --> BFF
    BFF --> Api
    AuthRoutes --> Api
    Wake --> Main
    Main --> Api
    Api --> Services
    Services --> Finance
    Services --> Integrations
    Services --> Models
    Models --> Core
    Services --> Core
    Core --> DB
```

## 2. Repository root

| Path | Purpose |
|---|---|
| `README.md` | Overview, quick demo, setup, tests, deployment summary |
| `.env.example` | Every environment variable with a safe placeholder. Copy to `backend/.env`; real values are never committed |
| `.gitignore` | Secrets (`.env*`), build output, caches, test artifacts and local working notes (`notes/`) |
| `docker-compose.yml` | Local stack: PostgreSQL 16 (port 5433, plus the `policydesk_test` database), API (8100), web (3100) |
| `render.yaml` | Render Blueprint for the API: Docker build, region, health check, deploy-after-CI, environment variables |
| `.github/workflows/ci.yml` | CI: backend lint and tests, backend image smoke test, frontend lint / build / types. See [DEPLOYMENT.md](DEPLOYMENT.md) |
| `docs/` | Design and review documentation (table below) |
| `evidence/` | Sandbox runs, scenario exports, screenshots and test output ([evidence/README.md](../evidence/README.md)) |

### `docs/`

| File | Answers |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | How the system is built: diagrams, data model, request and payment lifecycles, concurrency |
| [FINANCIAL_LOGIC.md](FINANCIAL_LOGIC.md) | How every amount is calculated; the $14 example; scenarios A–J; reconciliation in three levels |
| [INTEGRATIONS.md](INTEGRATIONS.md) | Stripe and PayPal: setup, verification status, integration log, failure recovery |
| [DEPLOYMENT.md](DEPLOYMENT.md) | CI/CD pipeline, releasing to production, rollback, cold starts |
| [DECISIONS.md](DECISIONS.md) | Why each significant choice was made, with alternatives |
| `PROJECT_STRUCTURE.md` | This file |

## 3. Backend (`backend/`)

| Path | Purpose |
|---|---|
| `Dockerfile` | `python:3.12-slim` image; runs `scripts/start.sh` |
| `requirements.txt` / `requirements-dev.txt` | Pinned runtime / test and lint dependencies |
| `pytest.ini` | Test configuration |
| `ruff.toml` | Lint rules (pyflakes, pycodestyle, import order, bugbear, pyupgrade) |
| `.dockerignore` | Keeps tests, dev tools and local files out of the production image |
| `alembic.ini`, `alembic/env.py`, `alembic/script.py.mako` | Migration tooling |
| `alembic/versions/0001_initial_schema.py` | All tables, constraints, indexes and the append-only triggers |
| `alembic/versions/0002_ledger_seq.py` | Monotonic `seq` column for deterministic ledger order |
| `alembic/versions/0003_integration_events.py` | Integration log table, backfilled from existing records |
| `scripts/start.sh` | Container entrypoint: migrate → seed (if enabled, idempotent) → serve |
| `scripts/seed.py` | Fictional demo book, created through the real service layer; `--reset` wipes and re-seeds |
| `scripts/init-test-db.sql` | Creates the `policydesk_test` database in the local Compose PostgreSQL |

### `backend/app/`

| Path | Purpose |
|---|---|
| `main.py` | App factory: middleware, CORS, routers, `/api/ping` (liveness, no DB) and `/api/health` (DB check) |
| **core/** | |
| `core/config.py` | Settings from environment; refuses Stripe live keys, non-sandbox PayPal, and production without `JWT_SECRET` |
| `core/db.py` | SQLAlchemy engine (pre-ping, recycle, connect timeout) and per-request sessions |
| `core/security.py` | bcrypt password hashing and JWT signing / verification |
| `core/errors.py` | Typed business errors mapped to one JSON error envelope |
| `core/logging.py` | Structured JSON logs with request IDs; allow-listed fields only |
| `core/clock.py` | Single source of "now", so tests and the seed control time |
| **api/** | HTTP only: validation, authentication, role checks |
| `api/deps.py` | Current-user and role dependencies |
| `api/auth.py` | Login, current user, notifications, password change |
| `api/broker/routes.py` | Broker endpoints: customers, policies, corrections, cancellation, refunds, payments, overview, activity, reconciliation, integration log, demo reset |
| `api/portal/routes.py` | Policyholder endpoints, always scoped to the signed-in customer |
| `api/webhooks.py` | Stripe and PayPal webhook receivers |
| **finance/** | Pure calculation engine: no database, network or clock |
| `finance/money.py` | Integer cents, `Decimal`, `ROUND_HALF_UP`, formatting |
| `finance/premium.py` | Actual/365 Fixed pro-rata premium with its formula |
| `finance/corrections.py` | Correction = revised premium − premium already recognised |
| `finance/cancellation.py` | Earned / unearned premium per coverage |
| `finance/refunds.py` | Refundable amount and newest-first allocation across payments |
| `finance/ledger.py` | Entry types, sign convention, balance arithmetic |
| **services/** | Transactions, locking, idempotency, ledger posting |
| `services/common.py` | Actors, row locks, ledger posting, events, audit, policy summary |
| `services/policies.py` | Issue, add coverage, preview / apply corrections, preview / apply cancellation |
| `services/payments.py` | One payment state machine for all providers; confirmation and cancellation |
| `services/refunds.py` | Refund requests, provider calls, retries |
| `services/webhooks.py` | Verify → deduplicate → apply → record, for both providers |
| `services/views.py` | Read models for the API (statements, overview metrics, timelines) |
| `services/reconciliation.py` | Read-only reconciliation, levels 1–3 |
| `services/integration_log.py` | Records provider calls and webhooks; sanitizes errors |
| **integrations/** | Provider adapters behind one protocol; no database access |
| `integrations/base.py` | `PaymentProvider` protocol and neutral value objects |
| `integrations/__init__.py` | Registry: only configured providers are available; wraps each in the integration log |
| `integrations/stripe_provider.py` | Stripe Checkout Sessions, refunds, signature verification, lookups |
| `integrations/paypal_provider.py` | PayPal Orders v2 / Payments v2, webhook verification, lookups |
| `integrations/simulated.py` | Simulated provider for demos; no external calls |
| `models/__init__.py` | SQLAlchemy models for every table |
| `schemas/__init__.py` | Pydantic request models (strict integers for money) |

### `backend/tests/`

| File | Covers |
|---|---|
| `conftest.py` | Test database lifecycle, API client, fake Stripe / PayPal, the `world` helper |
| `test_finance_engine.py` | Premiums, days, leap years, rounding, corrections, cancellation, refund limits |
| `test_interview_scenario.py` | The $14 correction end to end, repeated corrections, full lifecycle |
| `test_financial_scenarios.py` | Scenarios A–J, stale previews, acknowledgment, post-term corrections |
| `test_payments_stripe.py` | Webhooks, signatures, duplicates, ordering, mismatches, concurrency |
| `test_payments_paypal.py` | Orders, capture, refunds, webhook verification, outages |
| `test_refunds_and_seed.py` | Refund caps and idempotency; the seed and its scenarios |
| `test_reconciliation.py` | Reconciliation, integration log, invariants over random sequences, concurrency |
| `test_authorization.py` | Roles, data isolation, tokens, passwords, the public ping |

## 4. Frontend (`frontend/`)

| Path | Purpose |
|---|---|
| `Dockerfile`, `.dockerignore` | Standalone Next.js image for the local Compose stack (Vercel builds from source) |
| `vercel.json` | Pins serverless functions to `iad1`, next to the API and database |
| `package.json`, `package-lock.json` | Dependencies and scripts |
| `next.config.ts`, `tsconfig.json`, `eslint.config.mjs`, `components.json` | Next.js, TypeScript (strict), lint and shadcn/ui configuration |
| `playwright.config.ts`, `tests/e2e/*` | End-to-end tests (`helpers.ts`, interview scenario, new business, session) |
| `public/brand/corgi-logo.svg` | Logo |
| `.vercelignore` | Keeps tests and Docker files out of the Vercel upload |

### `frontend/src/`

| Path | Purpose |
|---|---|
| `proxy.ts` | Role-based redirects before a page renders (the API still authorizes every call) |
| `app/layout.tsx` | Root layout: fonts, providers, cold-start warm-up |
| `app/login/page.tsx` | Sign-in with one-click demo accounts |
| `app/broker/*` | Broker pages: overview, customers, policies (list, new, detail), transactions, refunds, activity, integration log, reconciliation, account |
| `app/portal/*` | Policyholder pages: overview, policies, payments (and return page), statements, activity, account, simulated checkout |
| `app/api/auth/login`, `logout` | Exchange credentials for a JWT and keep it in an httpOnly cookie |
| `app/api/backend/[...path]` | BFF: forwards an allow-list of API paths with the bearer token |
| `app/api/wake` | Calls the API's `/api/health` so a sleeping API and database start waking on page load |
| `components/providers.tsx` | TanStack Query, tooltips, toasts |
| `components/app/shell.tsx` | Sidebar, top bar, navigation per role |
| `components/app/ledger-table.tsx` | Statement with running balance and expandable explanations |
| `components/app/money-tables.tsx` | Payments and refunds tables |
| `components/app/primitives.tsx` | Page header, panels, stats, badges, empty / error / loading states |
| `components/app/date-picker.tsx` | Calendar date input that never shifts by time zone |
| `components/app/math.tsx` | KaTeX rendering of server formulas |
| `components/app/table-controls.tsx`, `timeline.tsx`, `print.tsx`, `brand.tsx`, `wake-backend.tsx` | Table toolbar and pagination, policy timeline, print button, logo, warm-up trigger |
| `components/ui/*` | shadcn/ui primitives (button, dialog, select, table, tabs, …) |
| `features/policy/*` | Add coverage, correction, cancellation and refund panels; calculation explainer |
| `features/reconciliation.tsx` | Policy reconciliation panel and status badges |
| `features/pay-dialog.tsx`, `payment-details.tsx` | Start a payment; inspect a payment's lifecycle |
| `features/search.tsx`, `notifications.tsx` | ⌘K search; notification bell |
| `features/customer-form.tsx`, `account.tsx`, `demo-reset.tsx` | Customer form, account page, demo reset |
| `hooks/*` | Current user, deep-link focus, print detection, table sorting and pagination |
| `lib/api.ts` | Browser API client (only talks to the Next.js origin) |
| `lib/session.ts` | Server-only cookie helpers, backend URL and timeout |
| `lib/format.ts`, `labels.ts`, `audit.ts` | Money and date formatting, plain-language labels, audit descriptions |
| `lib/premium.ts` | Indicative premium in forms only; the server is the source of truth |
| `types/api.ts` | TypeScript types for every API response |

## 5. A request through the files

What happens when a broker confirms a correction:

```mermaid
flowchart TD
    A["correction-dialog.tsx · broker clicks Confirm"] --> B["lib/api.ts · POST /api/backend/broker/.../corrections · Idempotency-Key"]
    B --> C["app/api/backend/[...path]/route.ts · cookie → Bearer JWT, allow-list"]
    C --> D["api/broker/routes.py · validate body, require broker"]
    D --> E["services/policies.py · apply_correction · lock policy row, check expected_version"]
    E --> F["finance/corrections.py · revised premium − current position"]
    F --> E
    E --> G["services/common.py · append revision, ledger entry, event, audit"]
    G --> H[("PostgreSQL · one transaction")]
    H --> I["services/views.py · updated statement"]
    I --> A
```
