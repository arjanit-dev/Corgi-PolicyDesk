# Evidence

Everything here was produced by running PolicyDesk. No numbers were typed by hand, and nothing shows a
secret, token or card number. All customers are fictional; all payments are sandbox or simulated.

| Kind | Meaning |
|---|---|
| **Real sandbox** | A real Stripe test-mode or PayPal sandbox transaction, initiated through the PolicyDesk UI |
| **Simulated** | A demo payment through PolicyDesk's simulated provider; labelled "Simulated (no real money)" in the app |
| **Automated test** | Output of the test suites; providers are mocked there |

## Contents

| Folder | Kind | What it shows |
|---|---|---|
| [stripe/](stripe/) | Real sandbox | One full run from scratch: broker creates a customer and policy, the policyholder pays $1,460.00 by Stripe Checkout, PolicyDesk confirms it server-side, the broker cancels and $1,340.00 is refunded to the card. Screenshots 01–20, `backend-log.jsonl` (structured log of that run), `provider-api.json` (the same objects read back from Stripe) |
| [paypal/](paypal/) | Real sandbox | The same run with PayPal (order, approval, capture, refund), plus the PayPal business dashboard (21–22) |
| [reconciliation/](reconciliation/) | Real sandbox | Level-3 reconciliation of PD-2026-001003: a Stripe $17.50 and a PayPal $23.00 payment looked up read-only at each provider and matched on status, amount and currency; the simulated $1,500.00 payment is reported as *Simulated*, not as verified. Includes the integration-log rows for those lookups |
| [financial-scenarios/](financial-scenarios/) | Simulated | `SCENARIOS.md`: the ledger, balance, revision history and reconciliation status of every seeded policy, exported from the API right after a demo reset, and the live correction preview for several dates. `book-reconciliation.json`: book-wide totals |
| [screenshots/](screenshots/) | Simulated | The final-review features: demo accounts, correction preview with the known-loss confirmation, the three reconciliation levels, refund allocation in the cancellation preview, revision history by two brokers, book reconciliation, integration log |
| [webhooks/](webhooks/) | Real sandbox | Live webhook delivery on the deployed site: two Stripe payments credited by `checkout.session.completed`, a PayPal payment captured after `CHECKOUT.ORDER.APPROVED`, and the later `PAYMENT.CAPTURE.COMPLETED` recorded as a duplicate. Integration log, payments, audit trail (actor `system:stripe-webhook` / `system:paypal-webhook`) and the customer's view; `live-webhooks.json` holds the same records. Rows marked *Reconstructed* arrived just before the integration-log release and were rebuilt from the stored webhook records |
| [test-results/](test-results/) | Automated test | `backend-pytest.txt` (101 passed), `backend-tests-per-file.txt`, `e2e-playwright.txt` (4 passed), `frontend-checks.txt` (TypeScript, ESLint, production build) |

## Provider references

| Provider | Payment | Refund |
|---|---|---|
| Stripe | PaymentIntent `pi_3UprNbJcQwXlbqX01BpQnT8m`, $1,460.00 | `re_3UprNbJcQwXlbqX01oFvTNgm`, $1,340.00 |
| PayPal | Order `3S115172B3499744S`, capture `3YR77852JH359571A`, $1,460.00 | `7NE60849RA518581K`, $1,340.00 |

Each is linked back to PolicyDesk: Stripe carries the PolicyDesk payment / refund ID in `metadata`;
PayPal carries the payment ID as `custom_id` and `invoice_id`.

## Not covered here

- **Out-of-order webhooks** in a live run. They are covered by automated tests.
- **Stripe dashboard screenshots** need the account owner's login.
- **A real declined sandbox card.** Failed payments are shown with the simulated provider and covered
  by tests.

How to collect more evidence safely: [docs/INTEGRATIONS.md](../docs/INTEGRATIONS.md) §8.
