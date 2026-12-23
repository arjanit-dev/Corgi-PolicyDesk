"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CircleCheck, Clock, ExternalLink, RefreshCw, ShieldCheck, Undo2, Wallet, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { BrandHero, ErrorState, Money, PageHeader, PageSkeleton, Panel, PolicyStatusBadge } from "@/components/app/primitives";
import { Timeline } from "@/components/app/timeline";
import { Button } from "@/components/ui/button";
import { PayDialog } from "@/features/pay-dialog";
import { useCheckPaymentStatus } from "@/features/payment-details";
import { useMe } from "@/hooks/use-me";
import { api, pollWhile } from "@/lib/api";
import { formatCents, formatDate, formatDateTime, greeting, lastCoveredDay } from "@/lib/format";
import { PROVIDER_LABEL } from "@/lib/labels";
import type { PolicySummary, PortalOverview } from "@/types/api";

export default function PortalOverviewPage() {
  const me = useMe();
  const q = useQuery({ queryKey: ["portal", "overview"], queryFn: () => api.get<PortalOverview>("portal/overview"),
    refetchInterval: (query) => pollWhile(!!query.state.data?.pending_payments.length) });
  const [paying, setPaying] = useState<PolicySummary | null>(null);
  const check = useCheckPaymentStatus("customer");
  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;
  const firstName = me.data?.full_name.split(" ")[0];
  const owing = d.policies.filter((p) => p.outstanding_cents > 0);
  const active = d.policies.filter((p) => p.display_status === "active");

  return (
    <>
      <PageHeader title={`${greeting()}, ${firstName ?? "there"}`} description={me.data?.customer_name ?? undefined} />

      <BrandHero>
        <div className="flex flex-col gap-6 md:flex-row md:items-end md:justify-between">
          {owing.length > 0 ? (
            <>
              <div>
                <span className="mb-3 inline-flex items-center gap-1.5 rounded-full border border-white/25 bg-white/15 px-2.5 py-1 text-[10px] font-semibold tracking-widest text-white uppercase"><span className="size-1.5 rounded-full bg-white" /> Amount due</span>
                <div className="mt-1 text-3xl font-semibold tracking-tight sm:text-4xl" data-testid="portal-outstanding"><Money cents={d.total_outstanding_cents} /></div>
                <p className="mt-2 max-w-md text-sm text-white/85">
                  Across {owing.length} {owing.length === 1 ? "policy" : "policies"}. Open a policy to see exactly what each charge is for.
                </p>
              </div>
              <div className="flex flex-wrap gap-2 md:justify-end">
                {owing.map((p) => (
                  <Button key={p.id} onClick={() => setPaying(p)} data-testid={`pay-${p.policy_number}`}
                    className="h-auto min-h-10 max-w-full rounded-full bg-white px-5 py-2 whitespace-normal font-semibold text-[#d94e00] shadow-lg shadow-[#b33f00]/25 hover:bg-white/90">
                    Pay {formatCents(p.outstanding_cents)} · {p.policy_number}
                  </Button>
                ))}
              </div>
            </>
          ) : (
            <div>
              <span className="mb-3 inline-flex items-center gap-1.5 rounded-full border border-white/25 bg-white/15 px-2.5 py-1 text-[10px] font-semibold tracking-widest text-white uppercase"><CircleCheck className="size-3 text-white" /> Balance</span>
              <div className="mt-1 text-3xl font-semibold tracking-tight sm:text-4xl"><Money cents={0} /></div>
              <div className="mt-2 text-base font-medium">You&apos;re all paid up</div>
              <p className="mt-0.5 text-sm text-white/85">
                {d.total_credit_cents > 0 ? `You have a credit of ${formatCents(d.total_credit_cents)}, which will be refunded to your original payment method.` : "Nothing is due right now."}
              </p>
            </div>
          )}
        </div>
      </BrandHero>

      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <SummaryCard icon={ShieldCheck} label="Active coverage" value={active.length}
          hint={active.length === 0 ? "No active policies" : `${active.length === 1 ? "Policy" : "Policies"} with ${active.reduce((n, p) => n + p.coverage_count, 0)} coverages in force`} />
        <SummaryCard icon={Wallet} label="Total premium" value={<Money cents={d.policies.reduce((n, p) => n + p.net_premium_cents, 0)} />}
          hint="Your premiums after corrections and cancellation credits" />
        <SummaryCard icon={Clock} label="Payments in progress" value={d.pending_payments.length}
          hint={d.pending_payments.length === 0 ? "Nothing waiting on a provider" : "Not counted against your balance until the provider confirms"}>
          {d.pending_payments.map((p) => (
            <li key={p.id} className="flex items-center justify-between gap-2">
              <span><Money cents={p.amount_cents} /> <span className="text-muted-foreground">· {PROVIDER_LABEL[p.provider]}</span>
                <span className="block text-xs text-muted-foreground">Started {formatDateTime(p.created_at)}</span></span>
              <span className="flex gap-1">
                {p.provider !== "simulated" && (
                  <Button size="xs" variant="ghost" disabled={check.isPending} onClick={() => check.mutate(p.id)} aria-label="Check payment status">
                    <RefreshCw className={check.isPending && check.variables === p.id ? "animate-spin" : undefined} /> Check
                  </Button>
                )}
                {p.checkout_url && <Button size="xs" variant="outline" asChild><a href={p.checkout_url}><ExternalLink /> Resume</a></Button>}
              </span>
            </li>
          ))}
        </SummaryCard>
        <SummaryCard icon={Undo2} label="Refunds on the way" value={d.pending_refunds.length}
          hint={d.pending_refunds.length === 0 ? (d.total_credit_cents > 0 ? `Credit of ${formatCents(d.total_credit_cents)} on file` : "No refunds pending") : undefined}>
          {d.pending_refunds.map((r) => (
            <li key={r.id}><Money cents={r.amount_cents} /> <span className="text-muted-foreground">· to your original payment method</span></li>
          ))}
        </SummaryCard>
      </div>

      <h2 className="mt-8 mb-3 text-sm font-semibold text-foreground">Your policies</h2>
      <div className="grid gap-4 md:grid-cols-2">
        {d.policies.map((p) => (
          <Link key={p.id} href={`/portal/policies/${p.id}`} className="group flex flex-col rounded-2xl border bg-card p-5 transition hover:border-foreground/20 hover:shadow-md">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold">{p.product_name}</div>
                <div className="text-xs text-muted-foreground">{p.policy_number}</div>
              </div>
              <PolicyStatusBadge status={p.display_status} />
            </div>
            <div className="mt-3 mb-4 text-sm text-muted-foreground tabular">
              Covered {formatDate(p.start_date)} – {formatDate(lastCoveredDay(p.cancellation_effective_date ?? p.end_date))}
            </div>
            <div className="mt-auto flex items-end justify-between border-t pt-3">
              <div className="text-xs text-muted-foreground">
                {p.coverage_count} coverage{p.coverage_count === 1 ? "" : "s"}
                <span className="ml-2 inline-flex items-center gap-1 font-medium text-brand opacity-0 transition-opacity group-hover:opacity-100">View <ArrowRight className="size-3" /></span>
              </div>
              <div className="text-right">
                <div className="text-xs text-muted-foreground">{p.balance_cents > 0 ? "Due" : p.balance_cents < 0 ? "Credit" : "Balance"}</div>
                <Money cents={Math.abs(p.balance_cents)} className="font-semibold" />
              </div>
            </div>
          </Link>
        ))}
      </div>

      <Panel className="mt-8" title="Recent activity" actions={<Button variant="ghost" size="sm" asChild><Link href="/portal/activity">All activity <ArrowRight /></Link></Button>}>
        <Timeline events={d.recent_activity} />
      </Panel>

      {paying && <PayDialog policyId={paying.id} policyNumber={paying.policy_number} outstandingCents={paying.outstanding_cents} open={!!paying} onOpenChange={(v) => !v && setPaying(null)} />}
    </>
  );
}

function SummaryCard({ icon: Icon, label, value, hint, children }: {
  icon: LucideIcon; label: string; value: React.ReactNode; hint?: string; children?: React.ReactNode;
}) {
  const hasItems = Array.isArray(children) ? children.length > 0 : !!children;
  return (
    <div className="rounded-2xl border bg-card p-5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-muted-foreground">{label}</span>
        <span className="flex size-8 items-center justify-center rounded-full bg-accent"><Icon className="size-4 text-foreground" /></span>
      </div>
      <div className="mt-1 text-2xl leading-none font-bold tracking-tight tabular">{value}</div>
      {hint && <div className="mt-2 text-xs text-muted-foreground">{hint}</div>}
      {hasItems && <ul className="mt-3 space-y-2 border-t pt-3 text-sm">{children}</ul>}
    </div>
  );
}
