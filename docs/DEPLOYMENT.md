# Deployment and CI/CD

How code gets from a commit to production, how to release and roll back safely, and how cold starts
on the free tiers are kept short.

| Environment | Frontend | API | Database | Purpose |
|---|---|---|---|---|
| Local | http://localhost:3100 (Compose) | http://localhost:8100 | Compose PostgreSQL, `policydesk` | Development |
| Local, isolated | :3200 | :8200 | `policydesk_e2e` | Playwright E2E (resets its own data) |
| CI | built only | Docker image started in the job | Fresh PostgreSQL service per job | Gate before deploy |
| Production | https://policydesk-app-omega.vercel.app (Vercel) | https://policydesk-api-gavz.onrender.com (Render, Docker, free) | Vercel Postgres / Neon, US East | Public demo |

All three production parts run in the US East region (Vercel `iad1`, Render Virginia, Neon
`us-east-1`), so every hop between them stays inside one region.

## 1. Pipeline

```mermaid
flowchart TD
    Dev["Commit on a branch"] --> PR["Pull request"]
    PR --> CI1{"CI: three jobs"}
    CI1 -- "any job fails" --> Fix["Fix and push again"]
    Fix --> CI1
    CI1 -- "all pass" --> Merge["Merge to main"]
    Merge --> CI2{"CI on main"}

    subgraph Jobs["ci.yml (each job on a fresh runner)"]
        J1["Backend (lint, tests) · ruff, 101 tests vs PostgreSQL"]
        J2["Backend image · docker build → migrate empty DB → seed → /api/ping, /api/health, login"]
        J3["Frontend · npm ci → eslint → next build → tsc"]
    end
    CI2 --- Jobs

    CI2 -- "all pass" --> Render["Render builds backend/Dockerfile · autoDeployTrigger: checksPass"]
    CI2 -- "any job fails" --> Stop["No API deploy"]
    Render --> Start["New instance: alembic upgrade head → idempotent seed → uvicorn"]
    Start --> HC{"Health check: GET /api/ping"}
    HC -- "200" --> Live["Traffic switches to the new instance, old one stops"]
    HC -- "fails" --> Keep["Old instance keeps serving, deploy marked failed"]

    Merge --> Vercel["Vercel builds frontend/ · next build (type-checked)"]
    Vercel --> VLive["Production alias updated"]
```

**What each gate catches:**
- **Backend (lint, tests):** `ruff check`, then financial, payment, authorization and reconciliation regressions.
- **Backend image:** a broken Dockerfile, dependency, migration on an empty database, seed, or
  production start-up check (for example a missing `JWT_SECRET`). This is the same image Render
  builds, started with `ENVIRONMENT=production`.
- **Frontend:** lint errors, build failures and type errors.

**Workflow settings:**
- `permissions: contents: read`: the workflow cannot write to the repository.
- Each job has a 15-minute timeout.
- Superseded pull-request runs are cancelled. Runs on `main` always finish, because Render waits for
  them.

**Vercel and CI:** Vercel builds on every push to `main`, independently of GitHub Actions. Its build
runs the same `next build`, including the type check, so a frontend that fails CI also fails there.
To make the frontend wait for CI as well, add the GitHub check *Frontend (types, lint, build)* as a
required check in Vercel's project settings (*Deployment Checks*), where the plan offers it.

**Branch protection (recommended):** GitHub → Settings → Branches → add a rule for `main` that
requires the three CI checks to pass before merging.

## 2. Releasing to production

1. Work on a branch and open a pull request. CI runs.
2. When CI is green, merge to `main`. CI runs again on `main`.
3. **Render** deploys the API once all checks pass. **Vercel** deploys the frontend.
4. Smoke-test production:
   ```bash
   curl -fsS https://policydesk-api-gavz.onrender.com/api/ping
   curl -fsS https://policydesk-api-gavz.onrender.com/api/health   # also proves the database answers
   ```
   Then sign in on the frontend as Avery and as Maya.
5. If the release changed seed data, press **Reset demo data** as the broker. The start-up seed only
   runs on an empty database, so new demo records do not appear until a reset.

Pushing straight to `main` is also safe: the API still deploys only after CI passes.

### Database migrations

- Migrations run in the container entrypoint (`scripts/start.sh`), **before** the server starts. A
  failing migration stops the new instance; the old instance keeps serving.
- During a deploy, the old instance still serves traffic while the new one migrates. Every migration
  must therefore work with **both** the old and the new code: add tables and columns first, start
  using them in a later release, and remove old ones only after nothing reads them. Migration 0003
  (a new table) follows this.
- Migrations are forward-only in production. A bad migration is fixed with a new migration, not a
  downgrade, because the ledger is append-only and money history must not be rewritten.
- Render's free plan has no separate pre-deploy step. On a paid plan, `alembic upgrade head` would move
  to `preDeployCommand`.

### Rollback

| Part | How |
|---|---|
| API | Render → `policydesk-api` → Events / Deploys → **Rollback** to the previous deploy |
| Frontend | Vercel → Deployments → previous production deployment → **Instant Rollback** |
| Database | No downgrade. The previous API version keeps working because migrations are additive |

## 3. Configuration

**Render (`policydesk-api`, from `render.yaml`):**

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production` (set by the Blueprint) |
| `DATABASE_URL` | Neon `DATABASE_URL_UNPOOLED` (direct connection; `postgres://` is accepted) |
| `JWT_SECRET` | Generated by Render |
| `FRONTEND_URL`, `CORS_ORIGINS` | `https://policydesk-app-omega.vercel.app` |
| `STRIPE_SECRET_KEY` | Stripe test-mode key (`sk_test_…` / `rk_test_…`); live keys are refused at start-up |
| `PAYPAL_CLIENT_ID`, `PAYPAL_CLIENT_SECRET` | PayPal sandbox app |
| `STRIPE_WEBHOOK_SECRET`, `PAYPAL_WEBHOOK_ID` | Optional, for live webhook delivery |
| `SEED_DEMO_DATA`, `ENABLE_DEMO_RESET`, `ENABLE_SIMULATED_PAYMENTS` | `true` (public demo) |

**Vercel (`policydesk-app`, root directory `frontend`):** `BACKEND_URL` =
`https://policydesk-api-gavz.onrender.com`. `frontend/vercel.json` pins functions to `iad1`.

Secrets live only in the Render and Vercel dashboards and in the local, git-ignored `backend/.env`.
Rotate any credential that was ever shared outside those places.

### First-time setup

```mermaid
flowchart TD
    GH["1 · Push the repository to GitHub"] --> DBs["2 · Vercel → Storage → Neon (Free) · region Washington, D.C. (iad1) · copy DATABASE_URL_UNPOOLED"]
    DBs --> RB["3 · Render → New → Blueprint → this repository · enter the sync: false values"]
    RB --> RLive["Render builds, migrates, seeds, note the API URL"]
    RLive --> VP["4 · Vercel → New Project → root directory frontend · BACKEND_URL = the Render URL"]
    VP --> Back["5 · Render: FRONTEND_URL and CORS_ORIGINS = the Vercel URL → save (redeploys)"]
    Back --> Smoke["6 · Smoke test: /api/health, sign in as Avery and Maya"]
    Smoke --> Opt["7 · Optional: webhooks, uptime monitor, branch protection"]
```

1. **GitHub:** push the repository.
2. **Database:** Vercel → Storage → Create Database → Neon (Free), region Washington, D.C. (iad1).
   Turn connection pooling off (or use `DATABASE_URL_UNPOOLED`) and copy the URL. The host must not
   contain `-pooler`: the API holds row locks inside transactions, which a transaction pooler does not
   guarantee.
3. **API:** Render → New → Blueprint → select the repository. Enter the `sync: false` values (see the
   table above). `JWT_SECRET` is generated. Leave the webhook values empty for now.
4. **Frontend:** Vercel → New Project → import the repository → Root Directory `frontend` →
   `BACKEND_URL` = the Render URL → Deploy.
5. **Link them:** set `FRONTEND_URL` and `CORS_ORIGINS` on Render to the Vercel production URL (not a
   per-deployment preview URL). Saving redeploys the API.
6. **Smoke test:** `/api/health` lists `stripe`, `paypal` and `simulated`; sign in as Avery and as Maya.
7. **Optional:**
   - **Stripe webhooks:** Dashboard → Developers → Webhooks → endpoint
     `https://<api>/api/webhooks/stripe`, events `checkout.session.completed`,
     `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`,
     `checkout.session.expired`, `payment_intent.payment_failed`, `refund.created`, `refund.updated`,
     `refund.failed`. Put the signing secret in `STRIPE_WEBHOOK_SECRET`.
   - **PayPal webhooks:** developer app → Webhooks → `https://<api>/api/webhooks/paypal`. Put the
     webhook ID in `PAYPAL_WEBHOOK_ID`.
   - The uptime monitor (§4) and branch protection (§1).

## 4. Cold starts

On free tiers, both the API and the database stop when idle:
- **Render:** the free web service sleeps after 15 minutes without traffic. Waking it takes roughly
  30–60 seconds.
- **Neon:** the database scales to zero after 5 idle minutes. Waking it takes well under a second.

Measured locally, the API container itself is ready about 2 seconds after start (migrations checked,
seed skipped), and the slowest API call is under 15 ms. **The delay is the platform waking up, not the
application.**

```mermaid
flowchart TD
    Visit["User opens any page"] --> Wake["WakeBackend component, once per tab: GET /api/wake"]
    Wake --> Route["Next.js /api/wake · GET API /api/health"]
    Route --> Asleep{"API asleep?"}
    Asleep -- "no" --> Ready["Answer in milliseconds"]
    Asleep -- "yes" --> Boot["Render starts the instance ~30–60 s"]
    Boot --> DBWake["/api/health runs SELECT 1 · Neon wakes in < 1 s"]
    DBWake --> Ready
    Visit --> Typing["Meanwhile the user reads the page, or types a password"]
    Typing --> Login["Sign in"]
    Ready --> Login
    Login --> Slow{"Still waiting after 4 s?"}
    Slow -- "yes" --> Msg["Login page explains: 'Waking up the server…'"]
    Slow -- "no" --> Dash["Dashboard"]
    Msg --> Dash

    Monitor["Optional uptime monitor, GET /api/ping every 5 min"] -. "keeps Render awake, never touches the DB" .-> Asleep
```

**What is in place:**
1. **Warm-up on page load.** `WakeBackend` (in the root layout) calls `/api/wake` once per browser
   tab. That route calls the API's `/api/health`, which wakes both the API and the database while the
   user is still on the login page.
2. **Liveness without the database.** Render's health check and uptime monitors use `/api/ping`, which
   never opens a database connection (covered by a test). Keeping the API awake therefore does not
   keep Neon awake, which protects the free database compute quota.
3. **Resilient connections.** The connection pool pre-pings, recycles connections after 5 minutes and
   has a 15-second connect timeout, so the first query after Neon scaled to zero reconnects cleanly
   instead of failing.
4. **One region.** Vercel functions, the API and the database are all in US East.
5. **Feedback.** After 4 seconds, the login page explains that the server is waking up.

**To remove the API cold start entirely (free, about 2 minutes):**
1. Create a free monitor at [cron-job.org](https://cron-job.org) or [UptimeRobot](https://uptimerobot.com).
2. Use `GET https://policydesk-api-gavz.onrender.com/api/ping`, every 5 minutes.

Render's free plan includes 750 instance hours a month, enough for one service running all month.
The hours are shared by all free services in the Render workspace.

A GitHub Actions schedule is deliberately **not** used for this. On a private repository, a run every
few minutes would use more than the 2,000 free Actions minutes a month.

**Before a live demo:** open `https://policydesk-api-gavz.onrender.com/api/health` a minute earlier.
