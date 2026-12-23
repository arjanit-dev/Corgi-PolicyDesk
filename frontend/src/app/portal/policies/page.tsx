"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { EmptyState, ErrorState, Money, PageHeader, Panel, PolicyStatusBadge, TableSkeleton } from "@/components/app/primitives";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatDate, lastCoveredDay } from "@/lib/format";
import type { PolicySummary } from "@/types/api";

export default function MyPoliciesPage() {
  const q = useQuery({ queryKey: ["portal", "policies"], queryFn: () => api.get<PolicySummary[]>("portal/policies") });
  return (
    <>
      <PageHeader title="My policies" description="Dates show the first and last day you are covered." />
      <Panel bodyClassName="p-0">
        {q.isPending ? <div className="p-4"><TableSkeleton /></div> : q.isError ? <div className="p-4"><ErrorState error={q.error} onRetry={() => q.refetch()} /></div>
          : q.data.length === 0 ? <EmptyState title="No policies yet" description="Your broker will issue your policy here." /> : (
          <Table>
            <TableHeader><TableRow className="hover:bg-transparent">
              <TableHead className="pl-4">Policy</TableHead><TableHead>Status</TableHead><TableHead className="hidden md:table-cell">Covered</TableHead>
              <TableHead className="hidden text-right sm:table-cell">Premium</TableHead><TableHead className="pr-4 text-right">Balance</TableHead>
            </TableRow></TableHeader>
            <TableBody>
              {q.data.map((p) => (
                <TableRow key={p.id}>
                  <TableCell className="pl-4"><Link href={`/portal/policies/${p.id}`} className="font-medium hover:underline">{p.product_name}</Link>
                    <div className="text-xs text-muted-foreground">{p.policy_number}</div>
                    <div className="text-xs text-muted-foreground md:hidden">{formatDate(p.start_date)} – {formatDate(lastCoveredDay(p.cancellation_effective_date ?? p.end_date))}</div></TableCell>
                  <TableCell><PolicyStatusBadge status={p.display_status} /></TableCell>
                  <TableCell className="hidden text-muted-foreground tabular md:table-cell">{formatDate(p.start_date)} – {formatDate(lastCoveredDay(p.cancellation_effective_date ?? p.end_date))}</TableCell>
                  <TableCell className="hidden text-right sm:table-cell"><Money cents={p.net_premium_cents} /></TableCell>
                  <TableCell className="pr-4 text-right">
                    <Money cents={Math.abs(p.balance_cents)} className="font-medium" />
                    <div className="text-xs text-muted-foreground">{p.balance_cents > 0 ? "due" : p.balance_cents < 0 ? "credit" : "paid"}</div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Panel>
    </>
  );
}
