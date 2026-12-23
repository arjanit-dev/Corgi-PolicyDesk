"use client";

import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { PaymentsTable } from "@/components/app/money-tables";
import { SortOrderSelect, TablePagination } from "@/components/app/table-controls";
import { EmptyState, EntryTypeBadge, ErrorState, Money, PageHeader, Panel, TableSkeleton } from "@/components/app/primitives";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useTableView } from "@/hooks/use-table-view";
import { api, pollWhile } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import { ENTRY_LABEL } from "@/lib/labels";
import type { EntryType, LedgerEntry, Payment } from "@/types/api";

export default function TransactionsPage() {
  const [q, setQ] = useState("");
  const [type, setType] = useState("all");
  const query = useDeferredValue(q);
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (type !== "all") params.set("entry_type", type);
  const ledger = useQuery({
    queryKey: ["broker", "transactions", query, type],
    queryFn: () => api.get<LedgerEntry[]>(`broker/transactions?${params}`),
    placeholderData: (prev) => prev,
  });
  const payments = useQuery({ queryKey: ["broker", "payments"], queryFn: () => api.get<Payment[]>("broker/payments"),
    refetchInterval: (query) => pollWhile(!!query.state.data?.some((x) => x.status === "pending")) });
  const total = (ledger.data ?? []).reduce((s, e) => s + e.amount_cents, 0);
  const view = useTableView(ledger.data ?? [], { date: (e) => e.recorded_at });

  return (
    <>
      <PageHeader title="Transactions"
        description="The append-only ledger across all policies. Positive amounts increase what customers owe." />
      <Tabs defaultValue="ledger">
        <TabsList>
          <TabsTrigger value="ledger">Ledger entries</TabsTrigger>
          <TabsTrigger value="payments">Payment attempts</TabsTrigger>
        </TabsList>
        <TabsContent value="ledger">
          <Panel bodyClassName="p-0">
            <div className="flex flex-col gap-2 border-b p-3 sm:flex-row">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Policy number or customer" className="pl-8" aria-label="Search transactions" />
              </div>
              <Select value={type} onValueChange={setType}>
                <SelectTrigger className="w-full sm:w-52" aria-label="Filter by type"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All types</SelectItem>
                  {(Object.keys(ENTRY_LABEL) as EntryType[]).map((t) => <SelectItem key={t} value={t}>{ENTRY_LABEL[t]}</SelectItem>)}
                </SelectContent>
              </Select>
              <SortOrderSelect value={view.order} onChange={view.setOrder} size="default" className="sm:w-44" />
            </div>
            {ledger.isPending ? <div className="p-4"><TableSkeleton /></div> : ledger.isError ? (
              <div className="p-4"><ErrorState error={ledger.error} onRetry={() => ledger.refetch()} /></div>
            ) : ledger.data.length === 0 ? <EmptyState title="No matching transactions" /> : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead className="hidden pl-4 sm:table-cell">Recorded</TableHead><TableHead className="hidden md:table-cell">Effective</TableHead><TableHead className="pl-4 sm:pl-2">Policy</TableHead>
                      <TableHead className="hidden md:table-cell">Description</TableHead><TableHead className="hidden sm:table-cell">Type</TableHead><TableHead className="hidden lg:table-cell">By</TableHead><TableHead className="pr-4 text-right">Amount</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {view.rows.map((e) => (
                      <TableRow key={e.id}>
                        <TableCell className="hidden pl-4 whitespace-nowrap text-muted-foreground sm:table-cell">{formatDateTime(e.recorded_at)}</TableCell>
                        <TableCell className="hidden whitespace-nowrap text-muted-foreground tabular md:table-cell">{formatDate(e.effective_date)}</TableCell>
                        <TableCell className="pl-4 sm:pl-2 sm:whitespace-nowrap"><Link className="hover:underline" href={`/broker/policies/${e.policy_id}`}>{e.policy_number}</Link>
                          <div className="text-xs text-muted-foreground">{e.customer_name}</div>
                          <div className="mt-0.5 text-xs text-muted-foreground md:hidden">{e.description} · {formatDate(e.effective_date)}</div></TableCell>
                        <TableCell className="hidden max-w-72 truncate md:table-cell" title={e.customer_explanation}>{e.description}</TableCell>
                        <TableCell className="hidden sm:table-cell"><EntryTypeBadge type={e.entry_type} /></TableCell>
                        <TableCell className="hidden text-xs text-muted-foreground lg:table-cell">{e.created_by}</TableCell>
                        <TableCell className="pr-4 text-right"><Money cents={e.amount_cents} signed className="font-medium" /></TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                <div className="flex justify-between gap-4 border-t px-4 py-2.5 text-sm">
                  <span className="text-muted-foreground tabular">{ledger.data.length} matching {ledger.data.length === 1 ? "entry" : "entries"}</span>
                  <span>Net of matching entries: <Money cents={total} className="font-semibold" /></span>
                </div>
                <TablePagination view={view} label="entries" />
              </div>
            )}
          </Panel>
        </TabsContent>
        <TabsContent value="payments">
          <Panel description="Every payment attempt, including pending and failed ones (which never affect balances)." bodyClassName="p-0">
            {payments.isPending ? <div className="p-4"><TableSkeleton /></div> : payments.isError ? <div className="p-4"><ErrorState error={payments.error} /></div>
              : <PaymentsTable payments={payments.data} showPolicy filter />}
          </Panel>
        </TabsContent>
      </Tabs>
    </>
  );
}
