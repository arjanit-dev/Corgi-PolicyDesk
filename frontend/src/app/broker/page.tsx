"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Info, Plus } from "lucide-react";
import Link from "next/link";

import { BrandHero, EmptyState, EntryTypeBadge, ErrorState, Money, PageHeader, PageSkeleton, Panel, Pill, Stat } from "@/components/app/primitives";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useMe } from "@/hooks/use-me";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatCents, formatDate, formatDateTime, greeting } from "@/lib/format";
import { ATTENTION_LABEL, EVENT_LABEL } from "@/lib/labels";
import type { BrokerOverview } from "@/types/api";

export default function BrokerOverviewPage() {
  const me = useMe();
  const q = useQuery({ queryKey: ["broker", "overview"], queryFn: () => api.get<BrokerOverview>("broker/overview") });
  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const { metrics: m, definitions: d } = q.data;

  return (
    <>
      <PageHeader
        title={`${greeting()}, ${me.data?.full_name.split(" ")[0] ?? "there"}`}
        description="Here's your book of business. Every figure is computed from the ledger."
      />

      {/* Hero: what is owed right now */}
      <BrandHero>
        <div className="flex flex-col gap-6 sm:flex-row sm:items-center">
          <div className="min-w-0 flex-1">
            <span className="mb-3 inline-flex items-center gap-1.5 rounded-full border border-white/25 bg-white/15 px-2.5 py-1 text-[10px] font-semibold tracking-widest text-white uppercase">
              <span className="size-1.5 rounded-full bg-white" /> Outstanding balance
              <Tooltip>
                <TooltipTrigger asChild>
                  <button type="button" aria-label="How outstanding balance is calculated" className="text-white/80 hover:text-white"><Info className="size-3" /></button>
                </TooltipTrigger>
                <TooltipContent className="max-w-72 text-xs normal-case tracking-normal">
                  {d.outstanding_cents} Customer credits: {d.customer_credits_cents}
                </TooltipContent>
              </Tooltip>
            </span>
            <div className="text-3xl font-bold tracking-tight tabular sm:text-4xl">{formatCents(m.outstanding_cents)}</div>
            <p className="mt-2 text-sm text-white/85">
              {q.data.attention.length === 0
                ? "Every policy is settled."
                : `${q.data.attention.length} ${q.data.attention.length === 1 ? "policy needs" : "policies need"} attention`}
              {m.customer_credits_cents > 0 && ` · ${formatCents(m.customer_credits_cents)} in customer credits`}
            </p>
          </div>
          <Link href="/broker/policies/new"
            className="group inline-flex shrink-0 items-center justify-center gap-2 rounded-full bg-white px-5 py-2.5 text-sm font-semibold text-[#d94e00] shadow-lg shadow-[#b33f00]/25 transition hover:bg-white/90">
            <Plus className="size-4" /> Issue policy
            <ArrowUpRight className="size-4 transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />
          </Link>
        </div>
      </BrandHero>

      <div className="mt-4 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Active policies" value={m.active_policies} hint={`${m.total_policies} total`} definition={d.active_policies} />
        <Stat label="Net written premium" value={<Money cents={m.net_written_premium_cents} />} definition={d.net_written_premium_cents} />
        <Stat label="Payments collected" value={<Money cents={m.payments_collected_cents} />} definition={d.payments_collected_cents} />
        <Stat label="Refunds issued" value={<Money cents={m.refunds_issued_cents} />} definition={d.refunds_issued_cents} />
      </div>

      <div className="mt-4 grid items-start gap-4 lg:grid-cols-5">
        <Panel
          className="lg:col-span-3"
          title="Policies requiring attention"
          description="Unpaid balances, credits awaiting refund, failed or stuck payments."
          bodyClassName="p-0"
        >
          {q.data.attention.length === 0 ? (
            <EmptyState title="Nothing needs attention" description="All balances are settled." />
          ) : (
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead className="pl-6">Policy</TableHead>
                  <TableHead>Reason</TableHead>
                  <TableHead className="pr-6 text-right">Balance</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {q.data.attention.map((a) => (
                  <TableRow key={a.policy_id}>
                    <TableCell className="pl-6">
                      <Link href={`/broker/policies/${a.policy_id}`} className="font-medium text-foreground hover:underline">{a.policy_number}</Link>
                      <div className="text-xs text-muted-foreground">{a.customer_name}</div>
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1">
                        {a.reasons.map((r) => (
                          <Pill key={r} tone={r === "credit_to_refund" ? "blue" : r === "payment_failed" ? "red" : "orange"}>{ATTENTION_LABEL[r] ?? r}</Pill>
                        ))}
                      </div>
                    </TableCell>
                    <TableCell className="pr-6 text-right"><Money cents={a.balance_cents} className="font-medium" /></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Panel>

        <Panel className="lg:col-span-2" title="Recent policy changes" bodyClassName="p-0">
          {q.data.recent_changes.length === 0 ? <EmptyState title="No changes yet" /> : (
            <ul className="divide-y">
              {q.data.recent_changes.slice(0, 5).map((c) => (
                <li key={c.id} className="px-6 py-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium">{EVENT_LABEL[c.event_type] ?? c.event_type}</span>
                    <Link href={`/broker/policies/${c.policy_id}`} className="text-xs text-muted-foreground hover:underline">{c.policy_number}</Link>
                  </div>
                  <p className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">{c.summary}</p>
                  <p className="mt-0.5 text-[11px] text-muted-foreground/80">{formatDateTime(c.occurred_at)}</p>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <Panel
        className="mt-4"
        title="Recent transactions"
        actions={<Link href="/broker/transactions" className="flex items-center gap-1 text-sm text-muted-foreground transition hover:text-foreground">View all <ArrowUpRight className="size-3.5" /></Link>}
        bodyClassName="p-0"
      >
        {q.data.recent_transactions.length === 0 ? <EmptyState title="No transactions yet" /> : (
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="hidden pl-6 sm:table-cell">Recorded</TableHead>
                <TableHead className="pl-6 sm:pl-2">Policy</TableHead>
                <TableHead className="hidden md:table-cell">Description</TableHead>
                <TableHead className="hidden sm:table-cell">Type</TableHead>
                <TableHead className="pr-6 text-right">Amount</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {q.data.recent_transactions.map((t) => (
                <TableRow key={t.id}>
                  <TableCell className="hidden pl-6 whitespace-nowrap text-muted-foreground tabular sm:table-cell">{formatDate(t.recorded_at.slice(0, 10))}</TableCell>
                  <TableCell className="pl-6 whitespace-nowrap sm:pl-2">
                    <Link href={`/broker/policies/${t.policy_id}`} className="hover:underline">{t.policy_number}</Link>
                    <div className="text-xs text-muted-foreground">{t.customer_name}</div>
                  </TableCell>
                  <TableCell className="hidden max-w-72 truncate md:table-cell">{t.description}</TableCell>
                  <TableCell className="hidden sm:table-cell"><EntryTypeBadge type={t.entry_type} /></TableCell>
                  <TableCell className="pr-6 text-right"><Money cents={t.amount_cents} signed className="font-medium" /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Panel>
    </>
  );
}
