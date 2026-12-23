# PolicyDesk frontend

The Next.js 16 (App Router) UI and backend-for-frontend of PolicyDesk. Setup, environment variables,
tests and architecture are documented in the [root README](../README.md) and in [docs/](../docs).

```bash
npm ci
echo "BACKEND_URL=http://localhost:8100" > .env.local
npm run dev -- --port 3100          # http://localhost:3100
npx tsc --noEmit && npx eslint src  # type-check and lint
npx playwright test                 # E2E against a running stack (resets demo data)
```

| Path | Purpose |
|---|---|
| `src/app/broker/*`, `src/app/portal/*` | Broker and policyholder pages |
| `src/app/api/auth/*` | Login / logout; stores the JWT in an httpOnly cookie |
| `src/app/api/backend/[...path]` | BFF: forwards an allow-list of API paths with the bearer token |
| `src/proxy.ts` | Role-based redirects (the backend still authorizes every call) |
| `src/components/app/` | Shell, ledger table, money tables, KaTeX formulas, date picker |
| `src/features/` | Payment, correction, cancellation, refund, search, notifications, account |
| `tests/e2e/` | Playwright specs |
