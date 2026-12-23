// Types mirror the backend read models (backend/app/services/views.py).
// All money fields are integer cents; dates are ISO "YYYY-MM-DD"; timestamps are ISO UTC.

export type Role = "broker" | "policyholder";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  customer_id: string | null;
  customer_name: string | null;
  is_shared_demo_account: boolean;
}

export type EntryType =
  | "charge"
  | "debit_adjustment"
  | "credit_adjustment"
  | "cancellation_credit"
  | "payment"
  | "refund";

export type PaymentStatus = "pending" | "succeeded" | "failed" | "canceled";
export type RefundStatus = "pending" | "succeeded" | "failed";
export type Provider = "stripe" | "paypal" | "simulated";
export type DisplayStatus = "active" | "cancelled" | "upcoming" | "expired";

export interface Customer {
  id: string;
  legal_name: string;
  industry: string;
  contact_name: string;
  email: string;
  phone: string;
  address_line1: string;
  city: string;
  state: string;
  postal_code: string;
  created_at: string;
  policy_count?: number;
  balance_cents?: number;
}

export interface CoverageOption {
  code: string;
  kind: "base" | "additional";
  name: string;
  description: string;
  default_limit_cents: number;
  default_annual_premium_cents: number;
}

export interface Product {
  code: string;
  name: string;
  description: string;
  coverage_options: CoverageOption[];
}

export interface Revision {
  id: string;
  revision_number: number;
  change_type: "initial" | "correction" | "cancellation";
  effective_date: string;
  end_date: string;
  annual_premium_cents: number;
  covered_days: number;
  premium_cents: number;
  reason: string;
  calculation: Record<string, unknown>;
  created_at: string;
  created_by: string;
}

export interface Coverage {
  id: string;
  kind: "base" | "additional";
  code: string;
  name: string;
  limit_cents: number;
  effective_date: string;
  end_date: string;
  annual_premium_cents: number;
  covered_days: number;
  premium_cents: number;
  daily_rate: string | null;
  in_force: boolean;
  revisions: Revision[];
}

export interface LedgerEntry {
  id: string;
  entry_type: EntryType;
  amount_cents: number;
  running_balance_cents: number;
  effective_date: string;
  recorded_at: string;
  description: string;
  customer_explanation: string;
  calculation: Record<string, unknown>;
  coverage_id: string | null;
  coverage_revision_id: string | null;
  related_entry_id: string | null;
  payment_id: string | null;
  refund_id: string | null;
  created_by: string | null;
  policy_id: string;
  policy_number?: string;
  customer_name?: string;
}

export interface Payment {
  id: string;
  policy_id: string;
  provider: Provider;
  status: PaymentStatus;
  amount_cents: number;
  currency: string;
  provider_order_id: string | null;
  provider_payment_id: string | null;
  checkout_url: string | null;
  failure_reason: string | null;
  is_simulated: boolean;
  created_at: string;
  succeeded_at: string | null;
  policy_number?: string;
  customer_name?: string;
}

export interface Refund {
  id: string;
  policy_id: string;
  payment_id: string;
  provider: Provider;
  status: RefundStatus;
  amount_cents: number;
  currency: string;
  provider_refund_id: string | null;
  reason: string;
  failure_reason: string | null;
  is_simulated: boolean;
  created_at: string;
  succeeded_at: string | null;
  policy_number?: string;
  customer_name?: string;
}

export interface TimelineEvent {
  id: string;
  policy_id: string;
  event_type: string;
  effective_date: string | null;
  occurred_at: string;
  summary: string;
  customer_summary: string;
  actor: string;
  actor_email?: string | null;
  details?: Record<string, unknown>;
  policy_number?: string;
  customer_name?: string | null;
  target?: { tab: string; focus: string };
}

export interface AuditEntry {
  id: string;
  actor: string;
  actor_name?: string;
  action: string;
  entity_type: string;
  entity_id: string;
  policy_id: string | null;
  policy_number?: string | null;
  details: Record<string, unknown>;
  request_id: string | null;
  created_at: string;
}

export interface Financials {
  charges_cents: number;
  debit_adjustments_cents: number;
  credit_adjustments_cents: number;
  cancellation_credits_cents: number;
  payments_cents: number;
  refunds_cents: number;
  net_premium_cents: number;
  net_paid_cents: number;
  balance_cents: number;
  outstanding_cents: number;
  credit_cents: number;
  pending_payments_cents: number;
  pending_refunds_cents: number;
}

export interface PolicySummary {
  id: string;
  policy_number: string;
  customer_id: string;
  customer_name: string;
  product_name: string;
  start_date: string;
  end_date: string;
  status: "active" | "cancelled";
  display_status: DisplayStatus;
  cancellation_effective_date: string | null;
  coverage_count: number;
  net_premium_cents: number;
  balance_cents: number;
  outstanding_cents: number;
  credit_cents: number;
}

export interface PolicyDetail extends PolicySummary {
  lock_version: number;
  cancellation_reason: string | null;
  cancelled_at: string | null;
  customer: Customer;
  product: Product;
  coverages: Coverage[];
  financials: Financials;
  ledger: LedgerEntry[];
  payments: Payment[];
  refunds: Refund[];
  timeline: TimelineEvent[];
  audit?: AuditEntry[];
  refunds_issued?: Refund[];
}

export interface CorrectionPreview {
  policy_id: string;
  coverage_id: string;
  coverage_name: string;
  expected_version: number;
  original_effective_date: string;
  revised_effective_date: string;
  end_date: string;
  original_annual_premium_cents: number;
  revised_annual_premium_cents: number;
  original_days: number;
  revised_days: number;
  day_difference: number;
  original_premium_cents: number;
  revised_premium_cents: number;
  premium_position_cents: number;
  adjustment_cents: number;
  entry_type: EntryType | null;
  original_formula: string;
  revised_formula: string;
  daily_rate: string;
  balance_before_cents: number;
  balance_after_cents: number;
  explanation: string;
}

export interface CancellationLine {
  coverage_id: string;
  name: string;
  effective_date: string;
  original_end_date: string;
  new_end_date: string;
  used_days: number;
  unused_days: number;
  annual_premium_cents: number;
  premium_position_cents: number;
  earned_premium_cents: number;
  unearned_premium_cents: number;
  earned_formula: string;
}

export interface RefundAvailability {
  balance_cents: number;
  pending_refunds_cents: number;
  credit_available_cents: number;
  payment_capacity_cents: number;
  refundable_cents: number;
}

export interface CancellationPreview {
  policy_id: string;
  expected_version: number;
  cancellation_date: string;
  lines: CancellationLine[];
  total_earned_cents: number;
  total_unearned_cents: number;
  balance_before_cents: number;
  balance_after_cents: number;
  refund: RefundAvailability;
  explanation: string;
  pending_payments: number;
  warnings: string[];
}

export interface RefundPreview extends RefundAvailability {
  payments: {
    payment_id: string;
    provider: Provider;
    amount_cents: number;
    already_refunded_cents: number;
    remaining_cents: number;
  }[];
}

export interface BrokerOverview {
  metrics: {
    active_policies: number;
    total_policies: number;
    net_written_premium_cents: number;
    gross_charges_cents: number;
    payments_collected_cents: number;
    outstanding_cents: number;
    customer_credits_cents: number;
    refunds_issued_cents: number;
  };
  definitions: Record<string, string>;
  recent_transactions: (Pick<LedgerEntry, "id" | "policy_id" | "entry_type" | "amount_cents" | "description" | "effective_date" | "recorded_at"> & {
    policy_number: string;
    customer_name: string;
  })[];
  recent_changes: { id: string; policy_id: string; policy_number: string; event_type: string; summary: string; occurred_at: string }[];
  attention: { policy_id: string; policy_number: string; customer_name: string; balance_cents: number; reasons: string[] }[];
}

export interface CustomerDetail extends Customer {
  policies: PolicySummary[];
  ledger: LedgerEntry[];
  payments: Payment[];
  balance_cents: number;
}

export interface PortalOverview {
  policies: PolicySummary[];
  total_outstanding_cents: number;
  total_credit_cents: number;
  pending_payments: Payment[];
  pending_refunds: Refund[];
  recent_activity: TimelineEvent[];
}

export interface ProviderOption {
  name: Provider;
  label: string;
  simulated: boolean;
}

export interface ApiErrorBody {
  error: { code: string; message: string; details?: Record<string, unknown> };
  detail?: { loc: (string | number)[]; msg: string }[];
}
