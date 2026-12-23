"use client";

import { useQuery } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useDeferredValue, useState } from "react";

import { EmptyState, ErrorState, Money, PageHeader, Panel, TableSkeleton } from "@/components/app/primitives";
import { SortOrderSelect, TablePagination } from "@/components/app/table-controls";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { CustomerDialog } from "@/features/customer-form";
import { useTableView } from "@/hooks/use-table-view";
import { api } from "@/lib/api";
import type { Customer } from "@/types/api";

export default function CustomersPage() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [state, setState] = useState("all");
  const [creating, setCreating] = useState(false);
  const query = useDeferredValue(q);
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (state !== "all") params.set("state", state);
  const list = useQuery({
    queryKey: ["broker", "customers", query, state],
    queryFn: () => api.get<Customer[]>(`broker/customers?${params}`),
    placeholderData: (prev) => prev,
  });
  const all = useQuery({ queryKey: ["broker", "customers", "", "all"], queryFn: () => api.get<Customer[]>("broker/customers") });
  const states = [...new Set((all.data ?? []).map((c) => c.state))].sort();
  const view = useTableView(list.data ?? [], { date: (c) => c.created_at });

  return (
    <>
      <PageHeader
        title="Customers"
        description="Commercial insureds you manage. Balances are the sum of each customer's ledger across all policies."
        actions={<Button onClick={() => setCreating(true)}><Plus /> New customer</Button>}
      />
      <Panel bodyClassName="p-0">
        <div className="flex flex-col gap-2 border-b p-3 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, contact, e-mail or industry" className="pl-8" aria-label="Search customers" />
          </div>
          <Select value={state} onValueChange={setState}>
            <SelectTrigger className="w-full sm:w-40" aria-label="Filter by state"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All states</SelectItem>
              {states.map((s) => <SelectItem key={s} value={s}>{s}</SelectItem>)}
            </SelectContent>
          </Select>
          <SortOrderSelect value={view.order} onChange={view.setOrder} size="default" className="sm:w-44" />
        </div>
        {list.isPending ? <div className="p-4"><TableSkeleton /></div> : list.isError ? (
          <div className="p-4"><ErrorState error={list.error} onRetry={() => list.refetch()} /></div>
        ) : list.data.length === 0 ? (
          <EmptyState title="No customers found" description={q || state !== "all" ? "Try a different search." : "Create your first customer."} />
        ) : (
          <>
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="pl-4">Customer</TableHead>
                <TableHead className="hidden md:table-cell">Industry</TableHead>
                <TableHead className="hidden lg:table-cell">Contact</TableHead>
                <TableHead className="hidden md:table-cell">Location</TableHead>
                <TableHead className="hidden text-right sm:table-cell">Policies</TableHead>
                <TableHead className="pr-4 text-right">Balance</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {view.rows.map((c) => (
                <TableRow key={c.id} className="cursor-pointer" onClick={() => router.push(`/broker/customers/${c.id}`)}>
                  <TableCell className="pl-4">
                    <Link href={`/broker/customers/${c.id}`} className="font-medium text-foreground hover:underline" onClick={(e) => e.stopPropagation()}>{c.legal_name}</Link>
                  </TableCell>
                  <TableCell className="hidden text-muted-foreground md:table-cell">{c.industry}</TableCell>
                  <TableCell className="hidden lg:table-cell">
                    <div>{c.contact_name}</div>
                    <div className="text-xs text-muted-foreground">{c.email}</div>
                  </TableCell>
                  <TableCell className="hidden text-muted-foreground md:table-cell">{[c.city, c.state].filter(Boolean).join(", ")}</TableCell>
                  <TableCell className="hidden text-right tabular sm:table-cell">{c.policy_count}</TableCell>
                  <TableCell className="pr-4 text-right"><Money cents={c.balance_cents ?? 0} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <TablePagination view={view} label="customers" />
          </>
        )}
      </Panel>
      <CustomerDialog open={creating} onOpenChange={setCreating} onSaved={(c) => router.push(`/broker/customers/${c.id}`)} />
    </>
  );
}
