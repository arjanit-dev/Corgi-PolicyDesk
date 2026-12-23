# Payment integrations

PolicyDesk collects premiums and issues refunds through two real sandbox providers, plus one clearly
labelled simulated provider. Everything here runs in **test / sandbox mode only**. The backend refuses to
start with live Stripe keys or a non-sandbox PayPal URL.

| Provider | Used for | Mode |
|---|---|---|
| **Stripe** | Card payments (hosted Checkout), refunds, webhooks | Test mode (`rk_test_` / `sk_test_` keys) |
| **PayPal** | PayPal wallet payments (Orders v2), capture, refunds, webhooks | Sandbox (`api-m.sandbox.paypal.com`) |
| **Simulated** | Seeded history, CI, offline demos | Local fake; every record has `is_simulated = true` and is labelled in the UI |

All three implement the same protocol (`backend/app/integrations/base.py`), and all state changes go
through one state machine (`services/payments.py::apply_payment_state`). The guarantees are in
[ARCHITECTURE.md §4](ARCHITECTURE.md#4-payment-processing).

---

## 1. Verification status

> **Honesty rule:** a capability is marked *Verified* only after a real sandbox transaction succeeded
> end-to-end through PolicyDesk.

| Capability | Stripe | PayPal |
|---|---|---|
| Create checkout / order | ✅ Verified | ✅ Verified |
| Customer pays / approves on hosted page | ✅ Verified | ✅ Verified |
| Server-side confirmation after redirect | ✅ Verified | ✅ Verified (capture) |
| Status shown to customer and broker (pending → succeeded / canceled) | ✅ Verified | ✅ Verified |
| Refund through the original provider | ✅ Verified | ✅ Verified |
| Webhook signature verification | ✅ Verified (live) | ✅ Verified (live) |
| Webhook delivery from the provider | ✅ Verified (live) | ✅ Verified (live) |
| Duplicate webhook has no effect | 🧪 Automated tests | ✅ Verified (live) |
| Read-only lookup for reconciliation (level 3) | 🧪 Automated tests (mocked provider) | 🧪 Automated tests only |

**Live webhooks, 2026-12-23, on the deployed site** ([evidence/webhooks/](../evidence/webhooks/)).
The deployed `FRONTEND_URL` pointed to a wrong host at the time, so the customer never returned to
PolicyDesk after paying. The webhooks alone confirmed the payments:
- Stripe: two partial payments ($100.00, $101.00), each credited by a signed
  `checkout.session.completed` (actor `system:stripe-webhook`).
- PayPal: $50.00. `CHECKOUT.ORDER.APPROVED` made the backend capture the order server-side
  (capture `44N06647JC630591L`). The later `PAYMENT.CAPTURE.COMPLETED` was recorded as a duplicate
  and changed nothing.

**Real sandbox transactions, 2026-12-23**, initiated through the PolicyDesk UI:

| Provider | What was verified | Reference |
|---|---|---|
| Stripe | $14.00 payment and $14.00 refund (the interview correction) | refund `re_3Upoi…` |
| Stripe | $17.50 partial payment by a policyholder | PaymentIntent `pi_3UppjL…` |
| PayPal | $14.00 capture and $14.00 refund | refund `28L554…` |
| PayPal | $23.00 capture by a policyholder | — |
| Stripe | New customer, $1,460.00 premium paid, $1,340.00 refunded on cancellation (`evidence/stripe/`) | `pi_3UprNbJcQwXlbqX01BpQnT8m` / `re_3UprNbJcQwXlbqX01oFvTNgm` |
| PayPal | New customer, $1,460.00 premium paid, $1,340.00 refunded on cancellation (`evidence/paypal/`) | capture `3YR77852JH359571A` / refund `7NE60849RA518581K` |
| Both | Abandoned checkouts, correctly recorded as `canceled` with no ledger effect | — |

The first $14 payment and refund records were later removed by a demo reset (`--reset` wipes the
demo database). The provider dashboards keep them.

**Evidence in the repository (`evidence/`):** each folder follows **one** real sandbox payment from a
clean start: the broker onboards a new customer and issues a policy, the policyholder pays the full
premium with the provider, the confirmation comes back into PolicyDesk, and the broker cancels so that
the unearned premium is refunded through the same provider.

| Step | Screenshots (both folders) |
|---|---|
| Broker signs in, creates the customer, creates the customer's portal login | 01–04 |
| Broker issues the policy: Dec 1, 2026 to Dec 1, 2027, $1,460.00/yr, 365 days = $1,460.00 | 05–06 |
| Policyholder signs in, sees $1,460.00 due and how the premium was calculated | 07–09 |
| Policyholder picks the provider and completes the hosted checkout | 10–12 |
| PolicyDesk shows "Payment received", confirmed server-side with the provider | 13 |
| Policyholder payment history and statement (balance $0.00) | 14–15 |
| Broker sees the payment attempt and its provider references | 16–17 |
| Broker cancels on Dec 31, 2026: 30 days earned ($120.00), $1,340.00 refunded to the provider | 18–19 |
| Broker activity log: every step above as an append-only audit entry | 20 |
| PayPal business dashboard: the payment, partially refunded (`paypal/` only) | 21–22 |

Each folder also contains:
- `backend-log.jsonl`: the backend's structured log for the run, filtered to that payment. It shows the
  outbound provider calls (Stripe Checkout Session, retrieve, refund; PayPal order, capture, refund) and
  the `payment created` / `payment succeeded` / `refund succeeded` events. The logger writes only
  allow-listed fields: no tokens, passwords, card data or personal data.
- `provider-api.json`: the same objects fetched back from the provider sandbox API after the run.

| | Stripe | PayPal |
|---|---|---|
| Payment | Checkout Session `paid`, PaymentIntent `pi_3UprNbJcQwXlbqX01BpQnT8m` `succeeded`, $1,460.00 | Order `3S115172B3499744S` `COMPLETED`, capture `3YR77852JH359571A`, $1,460.00 |
| Refund | `re_3UprNbJcQwXlbqX01oFvTNgm` `succeeded`, $1,340.00 | `7NE60849RA518581K` `COMPLETED`, $1,340.00; capture now `PARTIALLY_REFUNDED` |
| Link to PolicyDesk | PolicyDesk payment / refund IDs in `metadata` | PolicyDesk payment ID as `custom_id` and `invoice_id` |

The Stripe dashboard (and the Stripe Events API, which the restricted key deliberately cannot read)
needs the account owner's login, so Stripe-side dashboard screenshots are taken manually:
Payments → the $1,460.00 payment above → "Partially refunded".

All screenshots show fictional demo customers and sandbox accounts only.

**Webhook status:**
- **What is tested:** signature verification, deduplication, concurrent duplicates, out-of-order events
  and amount mismatches are covered by automated tests with correctly signed fixtures (Stripe) and a
  mocked PayPal verification endpoint (`test_payments_stripe.py`, `test_payments_paypal.py`).
- **Why live delivery is unverified:**
  - Stripe needs `STRIPE_WEBHOOK_SECRET` from `stripe listen`.
  - PayPal needs a public HTTPS URL, which exists only after deployment.

Payments do **not** depend on webhooks: the redirect confirmation and the "Check status" action query
the provider directly.

---

## 2. Credentials: what, where, and where to put them

Never paste credentials into chat, tickets or commits. Put them only in `backend/.env` (git-ignored)
or in the hosting provider's secret settings. See [`.env.example`](../.env.example) for every variable.

| Variable | Where to get it | Notes |
|---|---|---|
| `STRIPE_SECRET_KEY` | Stripe Dashboard → **Test mode** → Developers → API keys | Prefer a **restricted key** (`rk_test_…`) with *Checkout Sessions: Write* and *Refunds: Write*. `sk_test_…` also works |
| `STRIPE_WEBHOOK_SECRET` | Local: output of `stripe listen` (`whsec_…`). Deployed: Developers → Webhooks → your endpoint → *Signing secret* | Required to accept Stripe webhooks |
| `PAYPAL_CLIENT_ID`, `PAYPAL_CLIENT_SECRET` | developer.paypal.com → Apps & Credentials → **Sandbox** → your app | The sandbox *account* e-mail and password are **not** API credentials |
| `PAYPAL_WEBHOOK_ID` | developer.paypal.com → your sandbox app → Webhooks → add webhook → copy its **ID** | Required for PayPal webhook signature verification |
| `PAYPAL_BASE_URL` | Leave as `https://api-m.sandbox.paypal.com` | Anything else is rejected |

After changing `backend/.env`, recreate the backend container (a plain `restart` does not re-read
`env_file`):

```bash
docker compose up -d backend
```

---

## 3. Stripe

### How it is used
| Step | API call | Details |
|---|---|---|
| Create | `POST /v1/checkout/sessions` | Idempotency key `checkout-<payment id>`. `mode=payment`, one line item for the exact amount in USD. `client_reference_id`, `metadata.payment_id` and `payment_intent_data.metadata.payment_id` carry our payment id |
| Restrict | same call | `allowed_payment_method_types=["card"]` and `adaptive_pricing.enabled=false`, so the customer is always charged exactly the USD amount we verify |
| Confirm | `GET /v1/checkout/sessions/{id}` | Called when the customer returns, or when "Check status" is pressed. The session's `payment_status`, `amount_total`, `currency` and `metadata.payment_id` are checked against our record |
| Cancel | `POST /v1/checkout/sessions/{id}/expire` | When the customer cancels an open checkout. If it was already paid, the payment is recorded instead |
| Refund | `POST /v1/refunds` | `payment_intent`, partial `amount`, idempotency key `refund-<refund id>` |
| Webhooks | `stripe.construct_event(raw body, Stripe-Signature, whsec)` | Invalid signature → HTTP 400 |

### Handled webhook events
`checkout.session.completed`, `checkout.session.async_payment_succeeded`,
`checkout.session.async_payment_failed`, `checkout.session.expired`,
`payment_intent.payment_failed` (records the decline reason; the checkout stays open for a retry),
`refund.created`, `refund.updated`, `refund.failed`.

### Local webhook setup
```bash
stripe login                                   # once, opens the browser
stripe listen --forward-to localhost:8100/api/webhooks/stripe \
  --events checkout.session.completed,checkout.session.async_payment_succeeded,checkout.session.async_payment_failed,checkout.session.expired,payment_intent.payment_failed,refund.created,refund.updated,refund.failed
# copy the printed whsec_... into STRIPE_WEBHOOK_SECRET in backend/.env, then:
docker compose up -d backend
```

### Deployed webhook setup
1. Stripe Dashboard (test mode) → **Developers → Webhooks → Add destination**.
2. Events: the eight listed above. Destination type: **Webhook endpoint**.
3. URL: `https://policydesk-api-gavz.onrender.com/api/webhooks/stripe`.
4. Open the new destination, reveal the **Signing secret** (`whsec_…`) and set it as
   `STRIPE_WEBHOOK_SECRET` on Render (Environment → Save, rebuild and deploy).
5. Check: pay once on the live site. **Broker → Integration Log** shows an inbound
   `checkout.session.completed` row, and Stripe shows the delivery as `200`.

### Test cards
| Card | Result |
|---|---|
| `4242 4242 4242 4242` | Succeeds |
| `4000 0000 0000 9995` | Declined (insufficient funds) |
| `4000 0025 0000 3155` | Requires 3-D Secure authentication |

Use any future expiry, any CVC and any postal code.

---

## 4. PayPal

### How it is used
| Step | API call | Details |
|---|---|---|
| Auth | `POST /v1/oauth2/token` | Client credentials; the token is cached until shortly before expiry |
| Create | `POST /v2/checkout/orders` | `intent=CAPTURE`, `custom_id = <payment id>`, return and cancel URLs in `payment_source.paypal.experience_context`. `PayPal-Request-Id: order-<payment id>` |
| Approve | PayPal hosted page | The customer logs in with a **sandbox personal (buyer) account** |
| Capture | `POST /v2/checkout/orders/{id}/capture` | `PayPal-Request-Id: capture-<payment id>`. Safe to repeat: a second call returns the original capture, so money is never captured twice |
| Status | `GET /v2/checkout/orders/{id}` | Used by "Check status"; an approved but uncaptured order is captured at that point |
| Refund | `POST /v2/payments/captures/{capture id}/refund` | Partial amount, `custom_id = <refund id>`, `PayPal-Request-Id: refund-<refund id>` |
| Webhooks | `POST /v1/notifications/verify-webhook-signature` | Uses the `PAYPAL-*` transmission headers and `PAYPAL_WEBHOOK_ID`; anything other than `SUCCESS` → HTTP 400 |

### Handled webhook events
`CHECKOUT.ORDER.APPROVED` (the buyer approved but never returned: the backend captures
server-side), `PAYMENT.CAPTURE.COMPLETED`, `PAYMENT.CAPTURE.PENDING`, `PAYMENT.CAPTURE.DECLINED`,
`PAYMENT.CAPTURE.REFUNDED`, `PAYMENT.REFUND.PENDING`, `PAYMENT.REFUND.FAILED`.

### Webhook setup (requires a public HTTPS URL)
1. Deploy the backend, or expose it temporarily with a tunnel such as `cloudflared` or `ngrok`.
2. developer.paypal.com → Apps & Credentials → Sandbox → your app → **Add Webhook**.
3. URL: `https://<backend-host>/api/webhooks/paypal` (deployed: `https://policydesk-api-gavz.onrender.com/api/webhooks/paypal`). Select the events listed above.
4. Copy the webhook **ID** into `PAYPAL_WEBHOOK_ID` and redeploy or recreate the backend.

### Sandbox accounts
- **Business (merchant) account:** receives the money. Log in at `sandbox.paypal.com` to see received
  payments. If a payment stays *pending* because the merchant account does not auto-accept USD,
  accept it there.
- **Personal (buyer) account:** used on the PayPal approval page during checkout.

Both accounts are created and shown at developer.paypal.com → Testing tools → Sandbox accounts.

---

## 5. Simulated provider

- **Purpose:** seeded historical payments and refunds, the Playwright E2E suite, and demos without
  credentials.
- **Labelling:** every simulated payment and refund is stored with `is_simulated = true`, shown as
  "Simulated (no real money)" in the UI, and its provider ids start with `sim_`.
- **Behaviour:** the simulated checkout page lets the user choose *succeed* or *decline*. Both outcomes
  go through the same state machine as Stripe and PayPal.
- **Switch:** `ENABLE_SIMULATED_PAYMENTS=false` removes it from the customer's payment options.

---

## 6. Integration log

**Broker → Audit → Integration Log** (`GET /api/broker/integration-log`) lists every interaction with a
payment provider. It is separate from the Activity Log: the Activity Log says *what a person did*; the
Integration Log says *what PolicyDesk sent to, and received from, Stripe and PayPal*.

| Direction | Operations |
|---|---|
| Outbound | `checkout.create`, `checkout.retrieve` (Stripe), `order.capture` (PayPal), `checkout.cancel`, `refund.create`, `reconcile.payment_lookup`, `reconcile.refund_lookup` |
| Inbound | `webhook.<event type>`, and `webhook.rejected` for an invalid signature |

**Each row records:** time, provider, direction, operation, status (succeeded / failed / pending /
duplicate / ignored), provider result, policy, customer, amount and currency, external reference,
provider event ID, related payment / refund ID, correlation ID (the request's `X-Request-ID`), attempt
number, duration in milliseconds, and a sanitized error.

**Filters:** provider, operation, status, policy number, customer, external reference, date range.
**Summary:** total, succeeded, failed and pending operations, and the last successful provider
interaction (simulated calls excluded).

**How it is written** (D-33):
- Provider calls go through `InstrumentedProvider`, a wrapper returned by `get_provider()`, so no
  call site can forget to log.
- Rows are written in their **own** database session, so a call made inside a transaction that later
  rolls back (for example a provider error that returns 502) is still logged.
- Errors pass through `sanitize()`: API keys (`sk_` / `rk_` / `pk_`), `whsec_` secrets, bearer tokens
  and 13–19 digit numbers are replaced, and the text is capped at 300 characters. Request and response
  bodies are never stored.
- Rows created by migration 0003 from older payments, refunds and webhooks are labelled
  **Reconstructed**; they carry no timings.

## 7. Payment and refund failure recovery

| Situation | What happens |
|---|---|
| Two "Pay" clicks, or two tabs | A partial unique index allows one pending payment per policy; the second request gets `409 payment_in_progress` |
| Provider down when creating the checkout | The reserved payment is marked `failed` ("No money was taken"); the customer can retry. Nothing reaches the ledger |
| Provider accepts but PolicyDesk times out creating the checkout | The customer never received the checkout URL, so they cannot pay it; the session or order expires unpaid. The next attempt is a new payment |
| Customer pays, then closes the browser before the redirect | The webhook confirms it; otherwise **Check status** (customer or broker) asks the provider directly |
| Webhook arrives before the redirect, or after | Both paths call the same idempotent state machine under a row lock. The second one finds `succeeded` and does nothing |
| The same webhook delivered twice | `(provider, external_event_id)` is unique; the duplicate is recorded as `duplicate` and has no effect |
| Events out of order (e.g. "expired" after "completed") | `succeeded` is terminal; a later failure / expiry is ignored |
| Provider confirms payment, but the database commit fails | The payment stays `pending`. The next webhook retry or Check status replays the provider state. PayPal capture uses `PayPal-Request-Id: capture-{payment_id}`, so it is never captured twice |
| Amount or currency differs from what was reserved | The payment is not marked paid; it is flagged `payment_mismatch` for review |
| Payment pending for a long time | Stripe Checkout Sessions expire after 24 hours (`checkout.session.expired` → `canceled`); brokers see pending payments under *Policies requiring attention* and on the Reconciliation page |
| Provider down when refunding | The refund stays `pending` with the reason; **Retry** re-sends with the same idempotency key (`refund-{refund_id}`), so the provider pays out once at most |
| Refund succeeds at the provider, but the local update fails | The refund stays `pending`; Retry returns the existing provider refund (same idempotency key), and level-3 reconciliation reports the mismatch until it is resolved |

**Rule:** money is only ever marked as received or returned after a server-side answer from the
provider. A browser redirect alone never changes a balance.

## 8. Collecting evidence

The submission asks for sandbox evidence. Collect it like this, and **redact before sharing**.

### What to capture
1. **Stripe Dashboard (Test mode) → Payments:**
   - the payment with its amount, status *Succeeded*, and *Metadata → payment_id*;
   - the same payment's *Refunds* section.
2. **Stripe → Developers → Events** (or `stripe listen` output): `checkout.session.completed` delivered
   with **HTTP 200** from `/api/webhooks/stripe`.
3. **PayPal sandbox** (`sandbox.paypal.com`, business account) → Activity: the captured payment and the
   refund.
4. **PayPal developer dashboard** → your app → Webhooks → *Webhook events*: delivered events with
   status *Success*.
5. **PolicyDesk:**
   - the policy *Payments & refunds* tab with provider references;
   - the payment details panel (lifecycle and references);
   - the *Statement* tab showing the payment and refund lines.
6. **Backend log lines** for the same events:
   ```bash
   docker compose logs backend | grep -E '"logger": "policydesk.(webhooks|payments)"'
   ```
   The logs are JSON and contain the provider, event type, event id, outcome and request id. They never
   contain tokens, card data or request bodies.

### Redaction checklist
- Blur API keys, webhook secrets, client secrets and `whsec_` values. They should never be on screen;
  if one is, rotate it.
- Blur e-mail addresses of real people. Demo data is fictional, but your own dashboard e-mail may be
  visible.
- Truncate provider ids to their first characters (`pi_3UppjL…`).
- Keep amounts, statuses, timestamps and event types visible: they are the evidence.

### Where to store it
- **Raw screenshots:** keep them outside the repository, because they may contain unredacted data.
- **Reviewed copies:** `evidence/stripe/`, `evidence/paypal/` and `evidence/` itself, committed only after
  checking that nothing but sandbox data and fictional customers is visible.
