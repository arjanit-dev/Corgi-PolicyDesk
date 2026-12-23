"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { LedgerTable } from "@/components/app/ledger-table";
import { PrintButton } from "@/components/app/print";
import { EmptyState, ErrorState, Money, PageHeader, PageSkeleton, Panel } from "@/components/app/primitives";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useMe } from "@/hooks/use-me";
import { api } from "@/lib/api";
import { formatDate, formatDateTime, lastCoveredDay } from "@/lib/format";
import type { PolicyDetail, PolicySummary } from "@/types/api";

export default function StatementsPage() {
  const me = useMe();
  const list = useQuery({ queryKey: ["portal", "policies"], queryFn: () => api.get<PolicySummary[]>("portal/policies") });
  const [selected, setSelected] = useState<string | null>(null);
  const policyId = selected ?? list.data?.[0]?.id ?? null;
  const detail = useQuery({
    queryKey: ["portal", "policy", policyId],
    queryFn: () => api.get<PolicyDetail>(`portal/policies/${policyId}`),
    enabled: !!policyId,
  });
  if (list.isPending) return <PageSkeleton />;
  if (list.isError) return <ErrorState error={list.error} onRetry={() => list.refetch()} />;
  if (list.data.length === 0) return <EmptyState title="No statements yet" />;
  const p = detail.data;
  const f = p?.financials;

  return (
    <>
      <PageHeader
        title="Statements"
        description="A complete, printable record of every charge, payment, correction and refund."
        actions={
          <>
            <Select value={policyId ?? undefined} onValueChange={setSelected}>
              <SelectTrigger className="w-64" aria-label="Choose policy"><SelectValue /></SelectTrigger>
              <SelectContent>{list.data.map((x) => <SelectItem key={x.id} value={x.id}>{x.policy_number} · {x.product_name}</SelectItem>)}</SelectContent>
            </Select>
            <PrintButton disabled={!p} />
          </>
        }
      />
      {detail.isPending ? <PageSkeleton /> : detail.isError ? <ErrorState error={detail.error} onRetry={() => detail.refetch()} /> : p && f && (
        <Panel>
          <div className="flex flex-col justify-between gap-4 border-b pb-4 sm:flex-row">
            <div>
              <div className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Statement of account</div>
              <div className="mt-1 text-lg font-semibold">{me.data?.customer_name}</div>
              <div className="text-sm text-muted-foreground">{p.customer.address_line1}{p.customer.city ? `, ${p.customer.city}` : ""} {p.customer.state} {p.customer.postal_code}</div>
            </div>
            <div className="text-sm sm:text-right">
              <div><span className="text-muted-foreground">Policy</span> {p.policy_number}</div>
              <div><span className="text-muted-foreground">Coverage</span> {formatDate(p.start_date)} – {formatDate(lastCoveredDay(p.cancellation_effective_date ?? p.end_date))}</div>
              <div><span className="text-muted-foreground">Generated</span> {formatDateTime(new Date().toISOString())}</div>
            </div>
          </div>
          <dl className="grid grid-cols-2 gap-3 border-b py-4 text-sm sm:grid-cols-4">
            <Sum label="Charges" cents={f.charges_cents} />
            <Sum label="Corrections (net)" cents={f.debit_adjustments_cents - f.credit_adjustments_cents} />
            <Sum label="Payments" cents={-f.payments_cents} />
            <Sum label={f.balance_cents < 0 ? "Credit balance" : "Amount due"} cents={f.balance_cents} strong />
            {f.cancellation_credits_cents > 0 && <Sum label="Cancellation credits" cents={-f.cancellation_credits_cents} />}
            {f.refunds_cents > 0 && <Sum label="Refunds" cents={f.refunds_cents} />}
          </dl>
          <div className="pt-2"><LedgerTable entries={p.ledger} audience="customer" /></div>
          <p className="mt-4 text-xs text-muted-foreground">
            Positive amounts increase what you owe; negative amounts (payments, credits) reduce it. A refund returns money to you,
            so it offsets your credit. Pending payments are not included until they complete. Test environment — no real money.
          </p>
        </Panel>
      )}
    </>
  );
}

function Sum({ label, cents, strong }: { label: string; cents: number; strong?: boolean }) {
  return <div><dt className="text-xs text-muted-foreground">{label}</dt><dd className={strong ? "text-base font-semibold" : "font-medium"}><Money cents={cents} /></dd></div>;
}
