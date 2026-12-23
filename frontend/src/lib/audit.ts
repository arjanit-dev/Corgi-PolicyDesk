// Plain-language descriptions of audit log entries. The audit table stores machine-readable
// actions and details; brokers read them as sentences.
import { formatCents, formatDate } from "@/lib/format";
import type { AuditEntry } from "@/types/api";

export type AuditTone = "green" | "orange" | "red" | "blue" | "gray" | "navy" | "brand";

const PROVIDER: Record<string, string> = { stripe: "card (Stripe)", paypal: "PayPal", simulated: "simulated payment" };

const COVERAGE: Record<string, string> = {
  general_liability: "Commercial General Liability",
  cyber_liability: "Cyber Liability",
  hired_non_owned_auto: "Hired & Non-Owned Auto",
  equipment_breakdown: "Equipment Breakdown",
  employment_practices: "Employment Practices Liability",
};

function source(value: unknown): string | null {
  if (typeof value !== "string") return null;
  if (value.startsWith("webhook:")) return "Confirmed by the provider's webhook";
  return (
    {
      return_verification: "Confirmed with the provider when the customer returned from checkout",
      broker_refresh: "Confirmed with the provider (Check status)",
      customer_cancel: "Cancelled by the customer",
      simulated_checkout: "Simulated checkout",
      refund_api: "Confirmed by the provider",
      seed: "Demo data",
    } as Record<string, string>
  )[value] ?? null;
}

const money = (v: unknown) => (typeof v === "number" ? formatCents(v) : null);
const text = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : null);
const date = (v: unknown) => (typeof v === "string" && v ? formatDate(v) : null);
// Real provider references help reconcile with Stripe / PayPal; simulated ones ("sim_…") mean nothing.
const ref = (v: unknown) =>
  typeof v === "string" && v && !v.startsWith("sim_") ? (v.length > 18 ? `${v.slice(0, 16)}…` : v) : null;

/** Title, badge tone and a one-line description built from the entry's details. */
export function describeAudit(a: AuditEntry): { title: string; tone: AuditTone; lines: string[] } {
  const d = a.details ?? {};
  const parts = (...xs: (string | null | false | undefined)[]) => xs.filter((x): x is string => !!x);
  const reason = text(d.reason) ? `Reason: ${text(d.reason)}` : null;

  switch (a.action) {
    case "policy.issued":
      return { title: "Policy issued", tone: "navy", lines: parts(money(d.total_premium_cents) && `Total premium ${money(d.total_premium_cents)}`) };
    case "coverage.added":
      return {
        title: "Coverage added", tone: "blue",
        lines: parts(
          [COVERAGE[String(d.code)] ?? text(d.code), date(d.effective_date) && `from ${date(d.effective_date)}`].filter(Boolean).join(" "),
          money(d.premium_cents) && `Premium ${money(d.premium_cents)}`, reason),
      };
    case "coverage.corrected": {
      const moved = d.original_effective_date !== d.revised_effective_date;
      return {
        title: "Coverage corrected", tone: "brand",
        lines: parts(
          moved && `Start date ${date(d.original_effective_date)} → ${date(d.revised_effective_date)}`,
          typeof d.original_days === "number" && typeof d.revised_days === "number" && `${d.original_days} → ${d.revised_days} days`,
          typeof d.adjustment_cents === "number" && `Adjustment ${formatCents(d.adjustment_cents, { signed: true })}`,
          reason),
      };
    }
    case "policy.cancelled":
      return {
        title: "Policy cancelled", tone: "red",
        lines: parts(
          date(d.cancellation_date) && `Effective ${date(d.cancellation_date)}`,
          money(d.total_credit_cents) && `Unearned premium credited ${money(d.total_credit_cents)}`,
          money(d.refundable_cents) && `Refundable ${money(d.refundable_cents)}`, reason),
      };
    case "payment.created":
      return { title: "Payment started", tone: "gray", lines: parts(money(d.amount_cents) && `${money(d.amount_cents)} by ${PROVIDER[String(d.provider)] ?? d.provider}`) };
    case "payment.succeeded":
      return {
        title: "Payment received", tone: "green",
        lines: parts(money(d.amount_cents), source(d.source), ref(d.provider_payment_id) && `Provider reference ${ref(d.provider_payment_id)}`),
      };
    case "payment.canceled":
      return { title: "Payment cancelled", tone: "gray", lines: parts(source(d.source), "No money was taken") };
    case "payment.failed":
      return { title: "Payment failed", tone: "red", lines: parts(text(d.reason), "No money was taken") };
    case "payment.mismatch":
      return { title: "Payment flagged for review", tone: "red", lines: parts(money(d.reported_amount) && `Provider reported ${money(d.reported_amount)}${d.reported_currency ? ` ${d.reported_currency}` : ""}`, "Not credited until reviewed") };
    case "refund.requested":
      return { title: "Refund started", tone: "orange", lines: parts(money(d.amount_cents), reason) };
    case "refund.succeeded":
      return { title: "Refund completed", tone: "green", lines: parts(money(d.amount_cents), source(d.source), ref(d.provider_refund_id) && `Provider reference ${ref(d.provider_refund_id)}`) };
    case "refund.failed":
      return { title: "Refund failed", tone: "red", lines: parts(text(d.reason), "The credit stays on the account and can be retried") };
    case "refund.mismatch":
      return { title: "Refund flagged for review", tone: "red", lines: parts(money(d.reported_amount) && `Provider reported ${money(d.reported_amount)}`) };
    case "customer.created":
      return { title: "Customer created", tone: "navy", lines: parts(text(d.legal_name)) };
    case "customer.updated": {
      const changes = d.changes && typeof d.changes === "object" ? Object.keys(d.changes as object) : [];
      return { title: "Customer details updated", tone: "gray", lines: parts(changes.length > 0 && `Changed: ${changes.map(humanize).join(", ")}`) };
    }
    case "customer.portal_access_granted":
      return { title: "Portal login created", tone: "blue", lines: parts(text(d.user_email)) };
    case "user.password_changed":
      return { title: "Password changed", tone: "gray", lines: [] };
    default:
      return { title: humanize(a.action.replace(".", " ")), tone: "gray", lines: genericLines(d) };
  }
}

function humanize(key: string): string {
  const s = key.replace(/_cents$/, "").replace(/[_.]/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function genericLines(d: Record<string, unknown>): string[] {
  return Object.entries(d)
    .filter(([, v]) => v !== null && typeof v !== "object")
    .slice(0, 4)
    .map(([k, v]) => `${humanize(k)}: ${k.endsWith("_cents") && typeof v === "number" ? formatCents(v) : String(v)}`);
}
