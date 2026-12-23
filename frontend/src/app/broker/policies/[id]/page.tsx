"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, ChevronDown, History, PencilLine, Plus, RotateCw, Undo2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { LedgerTable } from "@/components/app/ledger-table";
import { PrintButton } from "@/components/app/print";
import { PaymentsTable, RefundsTable } from "@/components/app/money-tables";
import {
  DefinitionList, ErrorState, Money, PageHeader, PageSkeleton, Panel, Pill, PolicyStatusBadge, Stat,
} from "@/components/app/primitives";
import { TablePagination, TableToolbar } from "@/components/app/table-controls";
import { Timeline } from "@/components/app/timeline";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PolicyReconciliationPanel } from "@/features/reconciliation";
import { AddCoverageDialog } from "@/features/policy/add-coverage-dialog";
import { CancelDialog } from "@/features/policy/cancel-dialog";
import { CorrectionDialog } from "@/features/policy/correction-dialog";
import { RefundDialog } from "@/features/policy/refund-dialog";
import { useFocusParams } from "@/hooks/use-focus";
import { useTableView } from "@/hooks/use-table-view";
import { api, pollWhile } from "@/lib/api";
import { cn } from "@/lib/utils";
import { formatCents, formatDate, formatDateTime, lastCoveredDay } from "@/lib/format";
import { describeAudit } from "@/lib/audit";
import type { AuditEntry, Coverage, PolicyDetail, Refund } from "@/types/api";

export default function BrokerPolicyPage() {
  const { id } = useParams<{ id: string }>();
  const focus = useFocusParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["broker", "policy", id], queryFn: () => api.get<PolicyDetail>(`broker/policies/${id}`),
    refetchInterval: (query) => pollWhile(!!query.state.data?.payments.some((x) => x.status === "pending")) });
  const [correcting, setCorrecting] = useState<Coverage | null>(null);
  const [adding, setAdding] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [refunding, setRefunding] = useState(false);
  const retry = useMutation({
    mutationFn: (r: Refund) => api.post<Refund>(`broker/refunds/${r.id}/retry`),
    onSuccess: (r) => { toast.success(`Refund ${r.status}`); qc.invalidateQueries({ queryKey: ["broker"] }); },
    onError: (e) => toast.error(e.message),
  });

  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;
  const f = p.financials;
  const active = p.status === "active";

  return (
    <>
      <PageHeader
        eyebrow={<Link href="/broker/policies" className="hover:underline">Policies</Link>}
        title={<span className="flex flex-wrap items-center gap-2">{p.policy_number} <PolicyStatusBadge status={p.display_status} /></span>}
        description={<><Link href={`/broker/customers/${p.customer_id}`} className="hover:underline">{p.customer_name}</Link> · {p.product_name}</>}
        actions={
          <>
            <PrintButton />
            {f.credit_cents > 0 && <Button variant="outline" onClick={() => setRefunding(true)}><Undo2 /> Refund credit</Button>}
            {active && <Button variant="outline" onClick={() => setAdding(true)}><Plus /> Add coverage</Button>}
            {active && <Button variant="destructive" onClick={() => setCancelling(true)}><Ban /> Cancel policy</Button>}
          </>
        }
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Net premium" value={<Money cents={f.net_premium_cents} />}
          definition="Charges + debit adjustments − credit adjustments − cancellation credits." />
        <Stat label="Paid (net of refunds)" value={<Money cents={f.net_paid_cents} />}
          definition="Successful payments − successful refunds. Pending and failed payments are excluded." />
        <Stat label={f.balance_cents < 0 ? "Customer credit" : "Outstanding balance"} value={<span data-testid="policy-balance"><Money cents={Math.abs(f.balance_cents)} /></span>}
          emphasis={f.balance_cents !== 0} definition="Balance = net premium − net paid. Positive: customer owes. Negative: credit." />
        <Stat label="In flight" value={<Money cents={f.pending_payments_cents + f.pending_refunds_cents} />}
          hint={`${formatCents(f.pending_payments_cents)} payments · ${formatCents(f.pending_refunds_cents)} refunds pending`} />
      </div>

      <Tabs key={focus.key} defaultValue={focus.tab ?? "overview"} className="mt-6">
        <TabsList className="no-print">
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="statement">Statement</TabsTrigger>
          <TabsTrigger value="payments">Payments & refunds</TabsTrigger>
          <TabsTrigger value="timeline">Timeline</TabsTrigger>
          <TabsTrigger value="audit">Audit trail</TabsTrigger>
          <TabsTrigger value="reconciliation" data-testid="tab-reconciliation">Reconciliation</TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="space-y-6" printAll>
          <div className="grid gap-6 lg:grid-cols-2">
            <Panel title="Policy summary">
              <DefinitionList items={[
                ["Policy number", p.policy_number], ["Product", p.product_name],
                ["Start date (inclusive)", formatDate(p.start_date)],
                ["End date (exclusive)", `${formatDate(p.end_date)} · last day ${formatDate(lastCoveredDay(p.end_date))}`],
                ["Status", p.status === "cancelled" ? `Cancelled effective ${formatDate(p.cancellation_effective_date)}` : "In force"],
                ["Cancellation reason", p.cancellation_reason ?? "—"],
              ]} />
            </Panel>
            <Panel title="Customer" actions={<Button variant="ghost" size="sm" asChild><Link href={`/broker/customers/${p.customer_id}`}>View</Link></Button>}>
              <DefinitionList items={[
                ["Business", p.customer.legal_name], ["Industry", p.customer.industry], ["Contact", p.customer.contact_name],
                ["E-mail", p.customer.email], ["Phone", p.customer.phone || "—"], ["State", p.customer.state],
              ]} />
            </Panel>
          </div>

          <Panel title="Coverages" description="Current terms per coverage. Corrections create a new revision; earlier revisions remain below." bodyClassName="p-0">
            <div className="divide-y">
              {p.coverages.map((c) => (
                <CoverageRow key={c.id} coverage={c} canCorrect={active} onCorrect={() => setCorrecting(c)} />
              ))}
            </div>
          </Panel>

          <Panel title="Financial overview">
            <dl className="grid gap-x-8 gap-y-2 text-sm sm:grid-cols-2">
              <Line label="Charges" cents={f.charges_cents} />
              <Line label="Debit adjustments" cents={f.debit_adjustments_cents} />
              <Line label="Credit adjustments" cents={-f.credit_adjustments_cents} />
              <Line label="Cancellation credits" cents={-f.cancellation_credits_cents} />
              <Line label="Successful payments" cents={-f.payments_cents} />
              <Line label="Successful refunds" cents={f.refunds_cents} />
              <div className="col-span-full mt-1 flex justify-between border-t pt-2 font-semibold">
                <dt>Balance {f.balance_cents > 0 ? "(owed by customer)" : f.balance_cents < 0 ? "(credit to customer)" : ""}</dt>
                <dd><Money cents={f.balance_cents} /></dd>
              </div>
            </dl>
          </Panel>
        </TabsContent>

        <TabsContent value="statement" printAll>
          <Panel title="Statement" description={<>Every ledger line with its calculation, reason and author.<span className="print:hidden"> Click a line to expand it.</span></>}>
            <LedgerTable key={focus.key} entries={p.ledger} audience="broker" focusAt={focus.ledgerAt} />
          </Panel>
        </TabsContent>

        <TabsContent value="payments" className="space-y-6" printAll>
          <Panel title="Payments" bodyClassName="p-0"><PaymentsTable key={focus.key} payments={p.payments} focusId={focus.paymentId} /></Panel>
          <Panel title="Refunds" bodyClassName="p-0">
            <RefundsTable refunds={p.refunds} focusId={focus.refundId} actions={(r) => r.status === "pending" ? (
              <Button size="xs" variant="outline" onClick={() => retry.mutate(r)} disabled={retry.isPending}><RotateCw /> Retry</Button>
            ) : null} />
          </Panel>
        </TabsContent>

        <TabsContent value="timeline" printAll>
          <Panel title="Policy timeline"><Timeline events={p.timeline} /></Panel>
        </TabsContent>

        <TabsContent value="reconciliation">
          <PolicyReconciliationPanel policyId={p.id} />
        </TabsContent>

        <TabsContent value="audit" printAll>
          <Panel title="Audit trail" description="Who did what and when, including confirmations from Stripe and PayPal." bodyClassName="p-0">
            <AuditList entries={p.audit ?? []} />
          </Panel>
        </TabsContent>
      </Tabs>

      {correcting && <CorrectionDialog policy={p} coverage={correcting} open={!!correcting} onOpenChange={(v) => !v && setCorrecting(null)} />}
      {active && <AddCoverageDialog policy={p} open={adding} onOpenChange={setAdding} />}
      {active && <CancelDialog policy={p} open={cancelling} onOpenChange={setCancelling} />}
      <RefundDialog policyId={p.id} policyNumber={p.policy_number} open={refunding} onOpenChange={setRefunding} />
    </>
  );
}

function Line({ label, cents }: { label: string; cents: number }) {
  return (
    <div className="flex justify-between"><dt className="text-muted-foreground">{label}</dt><dd><Money cents={cents} signed={cents !== 0} /></dd></div>
  );
}

function CoverageRow({ coverage: c, canCorrect, onCorrect }: { coverage: Coverage; canCorrect: boolean; onCorrect: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <Collapsible open={open} onOpenChange={setOpen}>
      <div className="flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center" data-testid={`coverage-${c.code}`}>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">{c.name}</span>
            <Pill tone={c.kind === "base" ? "navy" : "brand"}>{c.kind === "base" ? "Base" : "Additional"}</Pill>
            {c.in_force ? <Pill tone="green">In force</Pill> : <Pill tone="gray">Not in force</Pill>}
          </div>
          <div className="mt-1 text-xs text-muted-foreground tabular">
            {formatDate(c.effective_date)} → {formatDate(c.end_date)} (excl.) · {c.covered_days} days · {formatCents(c.annual_premium_cents)}/yr
            {c.daily_rate && <> ({c.daily_rate}/day)</>} · limit {formatCents(c.limit_cents)}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <div className="text-right"><div className="text-xs text-muted-foreground">Premium</div><Money cents={c.premium_cents} className="font-semibold" /></div>
          <CollapsibleTrigger asChild>
            <Button variant="ghost" size="sm" className="no-print" aria-label="Show revision history"><History /> {c.revisions.length}
              <ChevronDown className={cn("transition-transform", open && "rotate-180")} /></Button>
          </CollapsibleTrigger>
          {canCorrect && <Button variant="outline" size="sm" className="no-print" onClick={onCorrect} data-testid={`correct-${c.code}`}><PencilLine /> Correct</Button>}
        </div>
      </div>
      <CollapsibleContent>
        <div className="border-t bg-secondary/30 px-4 py-3">
          <Table>
            <TableHeader><TableRow className="hover:bg-transparent">
              <TableHead className="hidden sm:table-cell">Rev.</TableHead><TableHead>Type</TableHead><TableHead>Effective</TableHead><TableHead className="hidden text-right md:table-cell">Days</TableHead>
              <TableHead className="hidden text-right md:table-cell">Annual</TableHead><TableHead className="text-right">Premium</TableHead><TableHead className="text-right">Difference</TableHead><TableHead className="hidden lg:table-cell">Reason</TableHead><TableHead className="hidden lg:table-cell">By / when</TableHead>
            </TableRow></TableHeader>
            <TableBody className="tabular">
              {c.revisions.map((r, i) => (
                <TableRow key={r.id} className="hover:bg-transparent" data-testid={`revision-${c.code}-${r.revision_number}`}>
                  <TableCell className="hidden sm:table-cell">#{r.revision_number}</TableCell>
                  <TableCell className="capitalize">{r.change_type}</TableCell>
                  <TableCell className="whitespace-normal sm:whitespace-nowrap">{formatDate(r.effective_date)} → {formatDate(r.end_date)}<span className="block text-xs text-muted-foreground md:hidden">{r.covered_days} days</span></TableCell>
                  <TableCell className="hidden text-right md:table-cell">{r.covered_days}</TableCell>
                  <TableCell className="hidden text-right md:table-cell"><Money cents={r.annual_premium_cents} /></TableCell>
                  <TableCell className="text-right"><Money cents={r.premium_cents} /></TableCell>
                  <TableCell className="text-right">{i === 0 ? <span className="text-xs text-muted-foreground">charge</span>
                    : <Money cents={r.premium_cents - c.revisions[i - 1].premium_cents} signed />}</TableCell>
                  <TableCell className="hidden max-w-56 truncate lg:table-cell" title={r.reason}>{r.reason}</TableCell>
                  <TableCell className="hidden text-xs whitespace-nowrap text-muted-foreground lg:table-cell">{r.created_by} · {formatDateTime(r.created_at)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}


function AuditList({ entries }: { entries: AuditEntry[] }) {
  const view = useTableView(entries, { date: (a) => a.created_at });
  if (entries.length === 0) return <p className="px-4 py-6 text-sm text-muted-foreground">No activity yet.</p>;
  return (
    <div>
    <TableToolbar view={view}>
      <span className="text-sm text-muted-foreground tabular">{entries.length} {entries.length === 1 ? "action" : "actions"}</span>
    </TableToolbar>
    <ul className="divide-y">
      {view.rows.map((a) => {
        const { title, tone, lines } = describeAudit(a);
        return (
          <li key={a.id} className="flex flex-col gap-1.5 px-4 py-3 sm:flex-row sm:items-start sm:gap-4">
            <div className="w-full shrink-0 sm:w-44"><Pill tone={tone}>{title}</Pill></div>
            <div className="min-w-0 flex-1 text-sm">
              <p className={lines.length ? "text-foreground" : "text-muted-foreground"}>{lines.length ? lines.join(" · ") : "—"}</p>
              <p className="mt-0.5 text-xs text-muted-foreground">{a.actor_name ?? a.actor}</p>
            </div>
            <time className="shrink-0 text-xs text-muted-foreground sm:pt-0.5 sm:text-right" dateTime={a.created_at}>{formatDateTime(a.created_at)}</time>
          </li>
        );
      })}
    </ul>
    <TablePagination view={view} label="actions" />
    </div>
  );
}
