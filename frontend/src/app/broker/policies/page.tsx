"use client";

import { useQuery } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useDeferredValue, useState } from "react";

import { EmptyState, ErrorState, Money, PageHeader, Panel, PolicyStatusBadge, TableSkeleton } from "@/components/app/primitives";
import { SortOrderSelect, TablePagination } from "@/components/app/table-controls";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useTableView } from "@/hooks/use-table-view";
import { api } from "@/lib/api";
import { formatDate, lastCoveredDay } from "@/lib/format";
import type { PolicySummary } from "@/types/api";

export default function PoliciesPage() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("all");
  const query = useDeferredValue(q);
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (status !== "all") params.set("status", status);
  const list = useQuery({
    queryKey: ["broker", "policies", query, status],
    queryFn: () => api.get<PolicySummary[]>(`broker/policies?${params}`),
    placeholderData: (prev) => prev,
  });
  const view = useTableView(list.data ?? [], { date: (p) => p.start_date });

  return (
    <>
      <PageHeader
        title="Policies"
        description="Coverage terms use calendar dates: start date included, end date excluded."
        actions={<Button asChild><Link href="/broker/policies/new"><Plus /> Issue policy</Link></Button>}
      />
      <Panel bodyClassName="p-0">
        <div className="flex flex-col gap-2 border-b p-3 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search policy number or customer" className="pl-8" aria-label="Search policies" />
          </div>
          <Select value={status} onValueChange={setStatus}>
            <SelectTrigger className="w-full sm:w-44" aria-label="Filter by status"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All statuses</SelectItem>
              <SelectItem value="active">Active</SelectItem>
              <SelectItem value="upcoming">Upcoming</SelectItem>
              <SelectItem value="cancelled">Cancelled</SelectItem>
              <SelectItem value="expired">Expired</SelectItem>
            </SelectContent>
          </Select>
          <SortOrderSelect value={view.order} onChange={view.setOrder} size="default" className="sm:w-44" />
        </div>
        {list.isPending ? <div className="p-4"><TableSkeleton /></div> : list.isError ? (
          <div className="p-4"><ErrorState error={list.error} onRetry={() => list.refetch()} /></div>
        ) : list.data.length === 0 ? (
          <EmptyState title="No policies found" />
        ) : (
          <>
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="pl-4">Policy</TableHead>
                <TableHead className="hidden md:table-cell">Customer</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="hidden lg:table-cell">Coverage period</TableHead>
                <TableHead className="hidden text-right lg:table-cell">Coverages</TableHead>
                <TableHead className="hidden text-right sm:table-cell">Net premium</TableHead>
                <TableHead className="pr-4 text-right">Balance</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {view.rows.map((p) => (
                <TableRow key={p.id} className="cursor-pointer" onClick={() => router.push(`/broker/policies/${p.id}`)}>
                  <TableCell className="pl-4">
                    <Link href={`/broker/policies/${p.id}`} className="font-medium hover:underline" onClick={(e) => e.stopPropagation()}>{p.policy_number}</Link>
                    <div className="text-xs text-muted-foreground">{p.product_name}</div>
                    <div className="text-xs text-muted-foreground md:hidden">{p.customer_name}</div>
                  </TableCell>
                  <TableCell className="hidden md:table-cell">{p.customer_name}</TableCell>
                  <TableCell><PolicyStatusBadge status={p.display_status} /></TableCell>
                  <TableCell className="hidden whitespace-nowrap text-muted-foreground tabular lg:table-cell">
                    {formatDate(p.start_date)} – {formatDate(lastCoveredDay(p.cancellation_effective_date ?? p.end_date))}
                  </TableCell>
                  <TableCell className="hidden text-right tabular lg:table-cell">{p.coverage_count}</TableCell>
                  <TableCell className="hidden text-right sm:table-cell"><Money cents={p.net_premium_cents} /></TableCell>
                  <TableCell className="pr-4 text-right"><Money cents={p.balance_cents} className={p.balance_cents > 0 ? "font-medium" : "text-muted-foreground"} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <TablePagination view={view} label="policies" />
          </>
        )}
      </Panel>
    </>
  );
}
