"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { EmptyState, ErrorState, Money, PageHeader, Panel, Stat, TableSkeleton } from "@/components/app/primitives";
import { TablePagination } from "@/components/app/table-controls";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ReconStatusPill } from "@/features/reconciliation";
import { useTableView } from "@/hooks/use-table-view";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { BookReconciliation } from "@/types/api";

export default function ReconciliationPage() {
  const [filter, setFilter] = useState<"all" | "discrepancy" | "pending">("all");
  const q = useQuery({ queryKey: ["broker", "reconciliation"], queryFn: () => api.get<BookReconciliation>("broker/reconciliation") });
  const rows = (q.data?.policies ?? []).filter((p) =>
    filter === "all" ? true : filter === "discrepancy" ? p.status === "discrepancy" : p.pending_payments + p.pending_refunds > 0);
  const view = useTableView(rows, { date: () => "", defaultPageSize: 25 }); // API order: newest policy first
  const t = q.data?.totals;
  return (
    <>
      <PageHeader title="Reconciliation"
        description="Levels 1 and 2 for the whole book: the ledger against the coverage revisions, and every payment and refund record against the ledger. Open a policy to verify its transactions with Stripe and PayPal."
        actions={<Button variant="outline" onClick={() => q.refetch()} disabled={q.isFetching}>Re-run checks</Button>} />
      {q.isPending ? <TableSkeleton /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : t && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Status" value={<ReconStatusPill status={q.data.status} />} hint={`Checked ${formatDateTime(q.data.checked_at)}`} />
            <Stat label="Policies with discrepancies" value={t.policies_with_discrepancies} hint={`of ${t.policies} policies · ${t.ledger_entries} ledger entries`} emphasis={t.policies_with_discrepancies > 0} />
            <Stat label="Net written premium" value={<Money cents={t.net_written_premium_cents} />}
              definition="Charges + debit adjustments − credit adjustments − cancellation credits, across all policies." />
            <Stat label="Ledger balance" value={<Money cents={t.ledger_balance_cents} />}
              hint={<>Payments <Money cents={t.succeeded_payments_cents} /> · refunds <Money cents={t.succeeded_refunds_cents} /></>}
              definition="Sum of every posted ledger entry. Positive: customers owe; negative: credits owed to customers." />
          </div>
          <Panel className="mt-6" bodyClassName="p-0">
            <div className="flex flex-col gap-2 border-b p-3 sm:flex-row sm:items-center sm:justify-between">
              <Select value={filter} onValueChange={(v) => setFilter(v as typeof filter)}>
                <SelectTrigger className="w-full sm:w-56" aria-label="Filter policies"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All policies</SelectItem>
                  <SelectItem value="discrepancy">Discrepancies only</SelectItem>
                  <SelectItem value="pending">With pending money</SelectItem>
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">Read-only: these checks never change a record.</p>
            </div>
            {rows.length === 0 ? <EmptyState title="Nothing to show" description="No policy matches this filter." /> : (
              <>
                <Table>
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead>Policy</TableHead><TableHead>Customer</TableHead><TableHead>Result</TableHead>
                      <TableHead className="text-right">Net written premium</TableHead><TableHead className="text-right">Balance</TableHead>
                      <TableHead className="hidden md:table-cell">In flight</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {view.rows.map((p) => (
                      <TableRow key={p.policy_id} className="align-top">
                        <TableCell><Link className="font-medium hover:underline" href={`/broker/policies/${p.policy_id}?tab=reconciliation`}>{p.policy_number}</Link>
                          <div className="text-xs text-muted-foreground capitalize">{p.policy_status}</div></TableCell>
                        <TableCell><Link className="hover:underline" href={`/broker/customers/${p.customer_id}`}>{p.customer_name}</Link></TableCell>
                        <TableCell><ReconStatusPill status={p.status} />
                          {p.discrepancy_labels.length > 0 && <ul className="mt-1 text-xs text-destructive">{p.discrepancy_labels.map((l) => <li key={l}>{l}</li>)}</ul>}</TableCell>
                        <TableCell className="text-right tabular"><Money cents={p.net_written_premium_cents} /></TableCell>
                        <TableCell className="text-right tabular"><Money cents={p.balance_cents} /></TableCell>
                        <TableCell className="hidden text-xs text-muted-foreground md:table-cell">
                          {p.pending_payments + p.pending_refunds === 0 ? "—" : `${p.pending_payments} payment(s), ${p.pending_refunds} refund(s)`}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                <TablePagination view={view} label="policies" />
              </>
            )}
          </Panel>
        </>
      )}
    </>
  );
}
