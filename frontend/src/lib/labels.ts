import type { EntryType, Provider } from "@/types/api";

export const ENTRY_LABEL: Record<EntryType, string> = {
  charge: "Charge",
  debit_adjustment: "Debit adjustment",
  credit_adjustment: "Credit adjustment",
  cancellation_credit: "Cancellation credit",
  payment: "Payment",
  refund: "Refund",
};

/** Plain-language labels for policyholders. */
export const ENTRY_LABEL_CUSTOMER: Record<EntryType, string> = {
  charge: "Premium charge",
  debit_adjustment: "Correction — additional charge",
  credit_adjustment: "Correction — credit",
  cancellation_credit: "Unused premium credited",
  payment: "Payment received",
  refund: "Refund sent to you",
};

export const PROVIDER_LABEL: Record<Provider, string> = {
  stripe: "Stripe (test mode)",
  paypal: "PayPal (sandbox)",
  simulated: "Simulated",
};

export const ATTENTION_LABEL: Record<string, string> = {
  outstanding_balance: "Outstanding balance",
  credit_to_refund: "Credit to refund",
  payment_failed: "Payment failed",
  payment_pending: "Payment pending > 1h",
  refund_needs_attention: "Refund pending / failed",
};

export const EVENT_LABEL: Record<string, string> = {
  policy_issued: "Policy issued",
  coverage_added: "Coverage added",
  coverage_corrected: "Coverage corrected",
  policy_cancelled: "Policy cancelled",
  payment_succeeded: "Payment received",
  payment_failed: "Payment failed",
  payment_canceled: "Payment cancelled",
  refund_requested: "Refund started",
  refund_succeeded: "Refund completed",
  refund_failed: "Refund failed",
};
