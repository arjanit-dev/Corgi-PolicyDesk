"use client";

import { ProrationFormula } from "@/components/app/math";
import { useQuery } from "@tanstack/react-query";
import { Calculator, PencilLine } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { LedgerTable } from "@/components/app/ledger-table";
import { PrintButton } from "@/components/app/print";
import { PaymentsTable, RefundsTable } from "@/components/app/money-tables";
import { ErrorState, Money, PageHeader, PageSkeleton, Panel, Pill, PolicyStatusBadge } from "@/components/app/primitives";
import { Timeline } from "@/components/app/timeline";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PayDialog } from "@/features/pay-dialog";
import { useFocusParams } from "@/hooks/use-focus";
import { api, pollWhile } from "@/lib/api";
import { formatCents, formatDate, formatDateTime, lastCoveredDay } from "@/lib/format";
import type { PolicyDetail } from "@/types/api";

export default function PortalPolicyPage() {
  const { id } = useParams<{ id: string }>();
  const focus = useFocusParams();
  const q = useQuery({ queryKey: ["portal", "policy", id], queryFn: () => api.get<PolicyDetail>(`portal/policies/${id}`),
    refetchInterval: (query) => pollWhile(!!query.state.data?.payments.some((x) => x.status === "pending")) });
  const [paying, setPaying] = useState(false);
  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;
  const f = p.financials;
  const corrections = p.coverages.flatMap((c) => c.revisions.filter((r) => r.change_type === "correction").map((r) => ({ c, r })))
    .sort((a, b) => b.r.created_at.localeCompare(a.r.created_at));
  const endShown = p.cancellation_effective_date ?? p.end_date;

  return (
    <>
      <PageHeader
        eyebrow={<Link href="/portal/policies" className="hover:underline">My policies</Link>}
        title={<span className="flex flex-wrap items-center gap-2">{p.product_name} <PolicyStatusBadge status={p.display_status} /></span>}
        description={`Policy ${p.policy_number}`}
        actions={
          <>
            <PrintButton />
            {f.outstanding_cents > 0 && <Button onClick={() => setPaying(true)} data-testid="pay-policy">Pay {formatCents(f.outstanding_cents)}</Button>}
          </>
        }
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Your coverage" className="lg:col-span-2">
          <p className="text-sm text-muted-foreground">
            {p.status === "cancelled"
              ? <>This policy was cancelled. You were covered from <b className="text-foreground">{formatDate(p.start_date, true)}</b> through <b className="text-foreground">{formatDate(lastCoveredDay(endShown), true)}</b>.</>
              : <>You are covered from <b className="text-foreground">{formatDate(p.start_date, true)}</b> through <b className="text-foreground">{formatDate(lastCoveredDay(p.end_date), true)}</b>. Coverage expires at the start of {formatDate(p.end_date, true)}.</>}
          </p>
          <ul className="mt-4 divide-y rounded-lg border">
            {p.coverages.map((c) => (
              <li key={c.id} className="flex flex-col gap-1 px-3 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="flex items-center gap-2 text-sm font-medium">{c.name}
                    {c.kind === "additional" && <Pill tone="brand">Add-on</Pill>}
                    {c.in_force ? <Pill tone="green">Active</Pill> : <Pill tone="gray">Not active</Pill>}
                  </div>
                  <div className="text-xs text-muted-foreground">Limit {formatCents(c.limit_cents)} · from {formatDate(c.effective_date)}{c.covered_days > 0 ? ` through ${formatDate(lastCoveredDay(c.end_date))}` : ""}</div>
                </div>
                <div className="text-sm sm:text-right"><Money cents={c.premium_cents} className="font-semibold" /><div className="text-xs text-muted-foreground">{c.covered_days} days</div></div>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Your balance">
          <dl className="space-y-2 text-sm">
            <Row label="Premium for your coverage" cents={f.net_premium_cents} />
            <Row label="Paid" cents={-f.payments_cents} />
            {f.refunds_cents > 0 && <Row label="Refunded to you" cents={f.refunds_cents} />}
            <div className="flex justify-between border-t pt-2 font-semibold">
              <dt>{f.balance_cents > 0 ? "You owe" : f.balance_cents < 0 ? "Your credit" : "Balance"}</dt>
              <dd data-testid="portal-policy-balance"><Money cents={Math.abs(f.balance_cents)} /></dd>
            </div>
          </dl>
          {f.pending_payments_cents > 0 && <p className="mt-3 text-xs text-muted-foreground">{formatCents(f.pending_payments_cents)} payment in progress — not counted until it completes.</p>}
          {f.pending_refunds_cents > 0 && <p className="mt-3 text-xs text-muted-foreground">{formatCents(f.pending_refunds_cents)} refund on its way to you.</p>}
        </Panel>
      </div>

      {corrections.length > 0 && (
        <Panel className="mt-6" title="Changes to your coverage" description="When a mistake is corrected, your original charge stays on the statement and only the difference is added or credited.">
          <ul className="space-y-3">
            {corrections.map(({ c, r }) => (
              <li key={r.id} className="flex gap-3 rounded-lg border bg-secondary/30 p-3" data-testid="customer-correction">
                <PencilLine className="mt-0.5 size-4 shrink-0 text-brand" />
                <div className="text-sm">
                  <div className="font-medium">{c.name} corrected · {formatDateTime(r.created_at)}</div>
                  <p className="mt-0.5 text-muted-foreground">{String(r.calculation.explanation ?? "")}</p>
                </div>
              </li>
            ))}
          </ul>
        </Panel>
      )}

      <Panel className="mt-6" title={<span className="flex items-center gap-2"><Calculator className="size-4 text-brand" /> How your premium is calculated</span>}>
        <p className="text-sm text-muted-foreground">
          Each coverage has a yearly price. You pay for the days you are covered: <b className="text-foreground">yearly price × days covered ÷ 365</b>,
          rounded to the nearest cent. The first day counts; the end date does not.
        </p>
        <ul className="mt-3 space-y-1 font-mono text-xs text-muted-foreground">
          {p.coverages.map((c) => {
            const formula = c.revisions[c.revisions.length - 1]?.calculation;
            const text = String((formula?.revised_formula ?? formula?.formula ?? formula?.earned_formula) ?? "");
            return <li key={c.id} className="space-y-1"><div className="font-medium text-foreground">{c.name}</div>{text && <ProrationFormula formula={text} />}</li>;
          })}
        </ul>
      </Panel>

      <Tabs key={focus.key} defaultValue={focus.tab ?? "statement"} className="mt-6">
        <TabsList className="no-print">
          <TabsTrigger value="statement">Statement</TabsTrigger>
          <TabsTrigger value="payments">Payments & refunds</TabsTrigger>
          <TabsTrigger value="activity">Activity</TabsTrigger>
        </TabsList>
        <TabsContent value="statement" printAll>
          <Panel title="Statement" description={<>Every charge, payment, correction and refund.<span className="print:hidden"> Tap a line for a plain-language explanation.</span></>}>
            <LedgerTable key={focus.key} entries={p.ledger} audience="customer" focusAt={focus.ledgerAt} />
          </Panel>
        </TabsContent>
        <TabsContent value="payments" className="space-y-6" printAll>
          <Panel title="Payments" bodyClassName="p-0"><PaymentsTable key={focus.key} payments={p.payments} audience="customer" focusId={focus.paymentId} /></Panel>
          <Panel title="Refunds" bodyClassName="p-0"><RefundsTable refunds={p.refunds} audience="customer" focusId={focus.refundId} /></Panel>
        </TabsContent>
        <TabsContent value="activity" printAll><Panel title="Activity"><Timeline events={p.timeline} /></Panel></TabsContent>
      </Tabs>

      <PayDialog policyId={p.id} policyNumber={p.policy_number} outstandingCents={f.outstanding_cents} open={paying} onOpenChange={setPaying} />
    </>
  );
}

function Row({ label, cents }: { label: string; cents: number }) {
  return <div className="flex justify-between"><dt className="text-muted-foreground">{label}</dt><dd><Money cents={cents} /></dd></div>;
}
