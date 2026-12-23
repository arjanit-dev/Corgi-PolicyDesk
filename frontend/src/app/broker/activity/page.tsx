"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { EmptyState, ErrorState, PageHeader, Panel, Pill, TableSkeleton } from "@/components/app/primitives";
import { SortOrderSelect, TablePagination } from "@/components/app/table-controls";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useTableView } from "@/hooks/use-table-view";
import { api } from "@/lib/api";
import { describeAudit } from "@/lib/audit";
import { formatDateTime } from "@/lib/format";
import type { AuditEntry } from "@/types/api";

const FILTERS = [
  ["all", "All actions"], ["policy", "Policies"], ["coverage", "Coverage changes"], ["payment", "Payments"],
  ["refund", "Refunds"], ["customer", "Customers"],
] as const;

export default function ActivityPage() {
  const [filter, setFilter] = useState("all");
  const q = useQuery({
    queryKey: ["broker", "activity", filter],
    queryFn: () => api.get<AuditEntry[]>(`broker/activity${filter === "all" ? "" : `?action=${filter}.`}`),
    placeholderData: (prev) => prev,
  });
  const view = useTableView(q.data ?? [], { date: (a) => a.created_at, defaultPageSize: 25 });
  return (
    <>
      <PageHeader title="Activity log" description="Every action taken by brokers, customers and payment providers. Entries can never be edited or deleted." />
      <Panel bodyClassName="p-0">
        <div className="flex flex-col gap-2 border-b p-3 sm:flex-row sm:items-center sm:justify-between">
          <Select value={filter} onValueChange={setFilter}>
            <SelectTrigger className="w-full sm:w-56" aria-label="Filter actions"><SelectValue /></SelectTrigger>
            <SelectContent>{FILTERS.map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}</SelectContent>
          </Select>
          <SortOrderSelect value={view.order} onChange={view.setOrder} size="default" className="sm:w-44" />
        </div>
        {q.isPending ? <div className="p-4"><TableSkeleton /></div> : q.isError ? <div className="p-4"><ErrorState error={q.error} onRetry={() => q.refetch()} /></div>
          : q.data.length === 0 ? <EmptyState title="No activity" /> : (
          <>
            <ul className="divide-y">
              {view.rows.map((a) => <ActivityRow key={a.id} a={a} />)}
            </ul>
            <TablePagination view={view} label="actions" />
          </>
        )}
      </Panel>
    </>
  );
}

function ActivityRow({ a }: { a: AuditEntry }) {
  const { title, tone, lines } = describeAudit(a);
  return (
    <li className="flex flex-col gap-1.5 px-4 py-3 sm:flex-row sm:items-start sm:gap-4">
      <div className="w-full shrink-0 sm:w-44">
        <Pill tone={tone}>{title}</Pill>
      </div>
      <div className="min-w-0 flex-1 text-sm">
        {lines.length > 0 ? (
          <p className="text-foreground">{lines.join(" · ")}</p>
        ) : <p className="text-muted-foreground">—</p>}
        <p className="mt-0.5 text-xs text-muted-foreground">
          {a.actor_name ?? a.actor}
          {a.policy_id && a.policy_number && <> · <Link className="font-medium text-foreground hover:underline" href={`/broker/policies/${a.policy_id}`}>{a.policy_number}</Link></>}
        </p>
      </div>
      <time className="shrink-0 text-xs text-muted-foreground sm:pt-0.5 sm:text-right" dateTime={a.created_at}>{formatDateTime(a.created_at)}</time>
    </li>
  );
}
