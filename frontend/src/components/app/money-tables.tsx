"use client";

import { ChevronRight } from "lucide-react";
import { useState } from "react";

import { PaymentDetailsDialog, pendingHint } from "@/features/payment-details";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Button } from "@/components/ui/button";
import { formatDateTime } from "@/lib/format";
import { PROVIDER_LABEL } from "@/lib/labels";
import { scrollToFocus } from "@/hooks/use-focus";
import { useTableView } from "@/hooks/use-table-view";
import { cn } from "@/lib/utils";
import type { Payment, Refund } from "@/types/api";

import { EmptyState, Money, PaymentStatusBadge, ProviderBadge } from "./primitives";
import { TablePagination, TableToolbar } from "./table-controls";

const STATUS_FILTERS = ["all", "pending", "succeeded", "failed", "canceled"] as const;
const FILTER_LABEL: Record<(typeof STATUS_FILTERS)[number], string> = {
  all: "All", pending: "Pending", succeeded: "Succeeded", failed: "Failed", canceled: "Cancelled",
};

/**
 * Every payment attempt with its status. Click a row to see the full lifecycle, provider references
 * and, while pending, "Check status" (the backend asks Stripe/PayPal directly).
 */
export function PaymentsTable({ payments, showPolicy, audience = "broker", actions, filter, focusId }: {
  payments: Payment[]; showPolicy?: boolean; audience?: "broker" | "customer";
  actions?: (p: Payment) => React.ReactNode; filter?: boolean;
  /** Deep link from a notification: highlight this payment and open its details. */
  focusId?: string;
}) {
  const [openId, setOpenId] = useState<string | null>(focusId && payments.some((p) => p.id === focusId) ? focusId : null);
  const [status, setStatus] = useState<(typeof STATUS_FILTERS)[number]>("all");
  const shown = status === "all" ? payments : payments.filter((p) => p.status === status);
  const view = useTableView(shown, { date: (p) => p.succeeded_at ?? p.created_at, focus: (p) => p.id === focusId });
  if (payments.length === 0) return <EmptyState title="No payments yet" />;
  const opened = payments.find((p) => p.id === openId);
  const count = (s: (typeof STATUS_FILTERS)[number]) => (s === "all" ? payments.length : payments.filter((p) => p.status === s).length);
  return (
    <div>
      <TableToolbar view={view}>
        {filter ? (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by status">
          {STATUS_FILTERS.map((s) => (
            <button key={s} type="button" onClick={() => setStatus(s)} aria-pressed={status === s}
              className={cn("inline-flex h-7 items-center gap-1.5 rounded-full border px-3 text-xs font-medium transition",
                status === s ? "border-foreground bg-foreground text-background" : "bg-card text-muted-foreground hover:text-foreground")}>
              {FILTER_LABEL[s]} <span className={cn("tabular", status === s ? "text-background/70" : "text-muted-foreground/70")}>{count(s)}</span>
            </button>
          ))}
          </div>
        ) : <span className="text-sm text-muted-foreground tabular">{payments.length} {payments.length === 1 ? "payment" : "payments"}</span>}
      </TableToolbar>
      {shown.length === 0 ? <EmptyState title={`No ${FILTER_LABEL[status].toLowerCase()} payments`} /> : (
        <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead className="pl-4">Date</TableHead>
              {showPolicy && <TableHead className="hidden sm:table-cell">Policy</TableHead>}
              <TableHead className="hidden sm:table-cell">Method</TableHead>
              <TableHead>Status</TableHead>
              {audience === "broker" && <TableHead className="hidden md:table-cell">Provider reference</TableHead>}
              <TableHead className="text-right">Amount</TableHead>
              <TableHead className="pr-4 text-right print:hidden"><span className="sr-only">Actions</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {view.rows.map((p) => (
              <TableRow key={p.id} data-testid={`payment-row-${p.status}`} ref={p.id === focusId ? scrollToFocus : undefined} onClick={() => setOpenId(p.id)}
                className={cn("cursor-pointer", p.id === focusId && "bg-brand-soft/60 shadow-[inset_3px_0_0_var(--brand)] hover:bg-brand-soft/70")}>
                <TableCell className="pl-4 text-muted-foreground sm:whitespace-nowrap">{formatDateTime(p.succeeded_at ?? p.created_at)}
                  <span className="mt-0.5 block text-xs sm:hidden">{PROVIDER_LABEL[p.provider]}{showPolicy && p.policy_number ? ` · ${p.policy_number}` : ""}</span>
                </TableCell>
                {showPolicy && (
                  <TableCell className="hidden sm:table-cell whitespace-nowrap">{p.policy_number}
                    {audience === "broker" && p.customer_name && <div className="text-xs text-muted-foreground">{p.customer_name}</div>}
                  </TableCell>
                )}
                <TableCell className="hidden sm:table-cell"><ProviderBadge provider={p.provider} /></TableCell>
                <TableCell>
                  <PaymentStatusBadge status={p.status} />
                  {p.failure_reason && <div className="mt-0.5 max-w-60 text-xs whitespace-normal text-muted-foreground">{p.failure_reason}</div>}
                  {p.status === "pending" && <div className="mt-0.5 hidden max-w-60 text-xs whitespace-normal text-muted-foreground sm:block">{pendingHint(p, audience)}</div>}
                </TableCell>
                {audience === "broker" && (
                  <TableCell className="hidden max-w-40 truncate font-mono text-xs text-muted-foreground md:table-cell" title={p.provider_payment_id ?? p.provider_order_id ?? ""}>
                    {p.provider_payment_id ?? p.provider_order_id ?? "—"}
                  </TableCell>
                )}
                <TableCell className="text-right"><Money cents={p.amount_cents} className="font-medium" /></TableCell>
                <TableCell className="pr-4 text-right print:hidden" onClick={(e) => e.stopPropagation()}>
                  <div className="flex items-center justify-end gap-1">
                    {actions?.(p)}
                    <Button size="xs" variant="ghost" onClick={() => setOpenId(p.id)} aria-label={`Payment details ${p.id}`} data-testid="payment-details">
                      <span className="hidden sm:inline">Details</span> <ChevronRight />
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        </div>
      )}
      <TablePagination view={view} label="payments" />
      {opened && <PaymentDetailsDialog payment={opened} audience={audience} open onOpenChange={(v) => !v && setOpenId(null)} />}
    </div>
  );
}

export function RefundsTable({ refunds, showPolicy, audience = "broker", actions, focusId }: {
  refunds: Refund[]; showPolicy?: boolean; audience?: "broker" | "customer"; actions?: (r: Refund) => React.ReactNode;
  focusId?: string;
}) {
  const view = useTableView(refunds, { date: (r) => r.created_at, focus: (r) => r.id === focusId });
  if (refunds.length === 0) return <EmptyState title="No refunds" />;
  return (
    <div>
      <TableToolbar view={view}>
        <span className="text-sm text-muted-foreground tabular">{refunds.length} {refunds.length === 1 ? "refund" : "refunds"}</span>
      </TableToolbar>
      <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead className="pl-4">Requested</TableHead>
            {showPolicy && <TableHead className="hidden sm:table-cell">Policy</TableHead>}
            <TableHead className="hidden sm:table-cell">To</TableHead>
            <TableHead>Status</TableHead>
            <TableHead className="hidden md:table-cell">Reason</TableHead>
            {audience === "broker" && <TableHead className="hidden lg:table-cell">Provider reference</TableHead>}
            <TableHead className="text-right">Amount</TableHead>
            {actions && <TableHead className="pr-4 print:hidden"><span className="sr-only">Actions</span></TableHead>}
          </TableRow>
        </TableHeader>
        <TableBody>
          {view.rows.map((r) => (
            <TableRow key={r.id} ref={r.id === focusId ? scrollToFocus : undefined}
              className={cn(r.id === focusId && "bg-brand-soft/60 shadow-[inset_3px_0_0_var(--brand)] hover:bg-brand-soft/70")}>
              <TableCell className="pl-4 text-muted-foreground sm:whitespace-nowrap">{formatDateTime(r.created_at)}
                <span className="mt-0.5 block text-xs sm:hidden">To {PROVIDER_LABEL[r.provider]}{showPolicy && r.policy_number ? ` · ${r.policy_number}` : ""}</span>
              </TableCell>
              {showPolicy && <TableCell className="hidden sm:table-cell whitespace-nowrap">{r.policy_number}</TableCell>}
              <TableCell className="hidden sm:table-cell"><ProviderBadge provider={r.provider} /></TableCell>
              <TableCell>
                <PaymentStatusBadge status={r.status} />
                {r.status === "succeeded" && r.succeeded_at && <div className="mt-0.5 text-xs text-muted-foreground">Completed {formatDateTime(r.succeeded_at)}</div>}
                {r.failure_reason && <div className="mt-0.5 max-w-56 text-xs text-muted-foreground">{r.failure_reason}</div>}
              </TableCell>
              <TableCell className="hidden max-w-56 truncate text-muted-foreground md:table-cell" title={r.reason}>{r.reason}</TableCell>
              {audience === "broker" && <TableCell className="hidden font-mono text-xs text-muted-foreground lg:table-cell">{r.provider_refund_id ?? "—"}</TableCell>}
              <TableCell className="text-right"><Money cents={r.amount_cents} className="font-medium" /></TableCell>
              {actions && <TableCell className="pr-4 text-right print:hidden">{actions(r)}</TableCell>}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      </div>
      <TablePagination view={view} label="refunds" />
    </div>
  );
}
