"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2, ChevronDown, CircleAlert, Loader2, RefreshCw, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { EmptyState, ErrorState, Money, Panel, Pill, ProviderBadge, TableSkeleton } from "@/components/app/primitives";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatCents, formatDateTime } from "@/lib/format";
import type { PolicyReconciliation, ReconCheck, ReconProviderRow, ReconStatus } from "@/types/api";

const STATUS: Record<ReconStatus, { label: string; tone: "green" | "red" | "orange" | "gray" | "blue" | "navy" }> = {
  reconciled: { label: "Reconciled", tone: "green" },
  discrepancy: { label: "Discrepancy detected", tone: "red" },
  pending_verification: { label: "Pending verification", tone: "orange" },
  provider_unavailable: { label: "Provider unavailable", tone: "orange" },
  not_configured: { label: "Not configured", tone: "gray" },
  simulated: { label: "Simulated", tone: "blue" },
  not_run: { label: "Not checked yet", tone: "gray" },
  nothing_to_verify: { label: "Nothing to verify", tone: "gray" },
};

export function ReconStatusPill({ status }: { status: ReconStatus }) {
  const s = STATUS[status];
  return <Pill tone={s.tone}>{s.label}</Pill>;
}

function Amount({ cents }: { cents: number | null }) {
  return cents === null ? <span className="text-muted-foreground">—</span> : <Money cents={cents} />;
}

function CheckRow({ c }: { c: ReconCheck }) {
  const [open, setOpen] = useState(c.status !== "reconciled");
  return (
    <li className="px-4 py-2.5">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className="flex w-full items-center gap-3 text-left text-sm">
        {c.status === "reconciled"
          ? <CheckCircle2 className="size-4 shrink-0 text-success" aria-hidden />
          : <CircleAlert className="size-4 shrink-0 text-destructive" aria-hidden />}
        <span className="min-w-0 flex-1 font-medium text-foreground">{c.label}</span>
        {c.expected_cents !== null && (
          <span className="hidden shrink-0 text-xs text-muted-foreground tabular sm:inline">
            expected {formatCents(c.expected_cents)} · actual {formatCents(c.actual_cents ?? 0)}
            {c.difference_cents ? <> · <span className="font-medium text-destructive">diff {formatCents(c.difference_cents, { signed: true })}</span></> : null}
          </span>
        )}
        <ChevronDown className={`size-4 shrink-0 text-muted-foreground transition ${open ? "rotate-180" : ""}`} aria-hidden />
      </button>
      {open && (
        <div className="mt-1.5 space-y-1 pl-7 text-xs text-muted-foreground">
          {c.expected_cents !== null && (
            <p className="tabular sm:hidden">Expected {formatCents(c.expected_cents)} · actual {formatCents(c.actual_cents ?? 0)}
              {c.difference_cents ? ` · difference ${formatCents(c.difference_cents, { signed: true })}` : ""}</p>
          )}
          <p>{c.explanation}</p>
          {c.related.length > 0 && <ul className="list-disc pl-4">{c.related.map((r) => <li key={r.id + r.label}>{r.label}</li>)}</ul>}
        </div>
      )}
    </li>
  );
}

function ProviderTable({ rows }: { rows: ReconProviderRow[] }) {
  if (rows.length === 0) return <p className="px-4 py-3 text-sm text-muted-foreground">No payments or refunds on this policy.</p>;
  return (
    <Table>
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead>Transaction</TableHead><TableHead>Reference</TableHead><TableHead>PolicyDesk</TableHead>
          <TableHead>Provider</TableHead><TableHead className="text-right">Expected</TableHead>
          <TableHead className="text-right">Provider amount</TableHead><TableHead>Result</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((r) => (
          <TableRow key={r.kind + r.id} className="align-top">
            <TableCell><div className="flex items-center gap-2"><ProviderBadge provider={r.provider} /><span className="capitalize">{r.kind}</span></div></TableCell>
            <TableCell className="max-w-44 truncate font-mono text-xs" title={r.reference ?? ""}>{r.reference ?? "—"}</TableCell>
            <TableCell className="capitalize">{r.local_status}</TableCell>
            <TableCell className="capitalize">{r.provider_status ?? "—"}</TableCell>
            <TableCell className="text-right tabular"><Money cents={r.expected_cents} /></TableCell>
            <TableCell className="text-right tabular"><Amount cents={r.actual_cents} /></TableCell>
            <TableCell className="min-w-52"><ReconStatusPill status={r.status} /><p className="mt-1 text-xs text-muted-foreground">{r.explanation}</p></TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

/** Broker policy page: the three reconciliation levels. Levels 1–2 load automatically (database
 * only); level 3 calls Stripe / PayPal read-only lookups and runs only when the broker asks. */
export function PolicyReconciliationPanel({ policyId }: { policyId: string }) {
  const q = useQuery({
    queryKey: ["broker", "reconciliation", policyId],
    queryFn: () => api.get<PolicyReconciliation>(`broker/policies/${policyId}/reconciliation`),
  });
  const providerCheck = useMutation({
    mutationFn: () => api.post<PolicyReconciliation>(`broker/policies/${policyId}/reconciliation/provider-check`, {}),
  });
  const data = providerCheck.data ?? q.data;

  if (q.isPending) return <Panel><TableSkeleton rows={4} cols={3} /></Panel>;
  if (q.isError) return <Panel><ErrorState error={q.error} onRetry={() => q.refetch()} /></Panel>;
  if (!data) return <EmptyState title="No reconciliation data" />;
  const [l1, l2, l3] = data.levels;
  const t = data.totals;
  return (
    <div className="space-y-4" data-testid="reconciliation">
      <Panel
        title={<span className="flex flex-wrap items-center gap-2"><ShieldCheck className="size-4 text-muted-foreground" />Financial reconciliation <ReconStatusPill status={data.status} /></span>}
        description={`Read-only. Last checked ${formatDateTime(data.checked_at)}. Nothing on this page changes financial history.`}
        actions={
          <Button variant="outline" size="sm" className="no-print" onClick={() => { providerCheck.reset(); q.refetch(); }} disabled={q.isFetching}>
            <RefreshCw className={q.isFetching ? "animate-spin" : ""} /> Re-run
          </Button>
        }
      >
        <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-4">
          {([
            ["Charges", t.charges_cents], ["Debit adjustments", t.debit_adjustments_cents],
            ["Credit adjustments", -t.credit_adjustments_cents], ["Cancellation credits", -t.cancellation_credits_cents],
            ["Successful payments", -t.payments_cents], ["Successful refunds", t.refunds_cents],
            ["Net written premium", t.net_written_premium_cents], ["Ledger balance", t.ledger_balance_cents],
          ] as [string, number][]).map(([label, cents]) => (
            <div key={label}><dt className="text-xs text-muted-foreground">{label}</dt><dd className="font-medium tabular"><Money cents={cents} signed={label !== "Net written premium" && label !== "Ledger balance"} /></dd></div>
          ))}
        </dl>
        <p className="mt-3 text-xs text-muted-foreground">
          Balance = charges + debit adjustments − credit adjustments − cancellation credits − successful payments + successful refunds.
          Not in the balance: {t.pending_payments} pending payment(s) ({formatCents(t.pending_payments_cents)}), {t.pending_refunds} pending refund(s) ({formatCents(t.pending_refunds_cents)}), {t.failed_payments} failed payment(s).
        </p>
      </Panel>

      {[l1, l2].map((level) => (
        <Panel key={level.level} bodyClassName="p-0"
          title={<span className="flex flex-wrap items-center gap-2">Level {level.level} · {level.name} <ReconStatusPill status={level.status} /></span>}
          description={level.level === 1 ? "The ledger agrees with itself and with every coverage revision."
            : "Every successful payment and refund has exactly one matching ledger entry."}>
          <ul className="divide-y">{level.checks.map((c) => <CheckRow key={c.id} c={c} />)}</ul>
        </Panel>
      ))}

      <Panel bodyClassName="p-0"
        title={<span className="flex flex-wrap items-center gap-2">Level 3 · External provider <ReconStatusPill status={l3.status} /></span>}
        description="Compares each Stripe / PayPal transaction with the provider's own record, using read-only lookups."
        actions={
          <Button size="sm" className="no-print" onClick={() => providerCheck.mutate()} disabled={providerCheck.isPending} data-testid="run-provider-check">
            {providerCheck.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />} {l3.checked ? "Check again" : "Verify with providers"}
          </Button>
        }>
        {providerCheck.isError ? <div className="p-4"><ErrorState error={providerCheck.error} /></div>
          : l3.checked ? <ProviderTable rows={l3.transactions} />
            : <p className="px-4 py-3 text-sm text-muted-foreground">Not checked yet. Verification calls the providers&apos; APIs and changes nothing.</p>}
      </Panel>
    </div>
  );
}
