"use client";

import { useQuery } from "@tanstack/react-query";
import { KeyRound, Pencil, Plus } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { LedgerTable } from "@/components/app/ledger-table";
import { PaymentsTable } from "@/components/app/money-tables";
import { PrintButton } from "@/components/app/print";
import {
  DefinitionList, EmptyState, ErrorState, Money, PageHeader, PageSkeleton, Panel, PolicyStatusBadge, Stat,
} from "@/components/app/primitives";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { CustomerDialog, PortalAccessDialog } from "@/features/customer-form";
import { api } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import type { CustomerDetail } from "@/types/api";

export default function CustomerDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [editing, setEditing] = useState(false);
  const [granting, setGranting] = useState(false);
  const q = useQuery({ queryKey: ["broker", "customer", id], queryFn: () => api.get<CustomerDetail>(`broker/customers/${id}`) });
  const logins = useQuery({
    queryKey: ["broker", "customer", id, "logins"],
    queryFn: () => api.get<{ id: string; email: string; full_name: string }[]>(`broker/customers/${id}/portal-access`),
  });
  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const c = q.data;
  const succeeded = c.payments.filter((p) => p.status === "succeeded").reduce((s, p) => s + p.amount_cents, 0);

  return (
    <>
      <PageHeader
        eyebrow={<Link href="/broker/customers" className="hover:underline">Customers</Link>}
        title={c.legal_name}
        description={`${c.industry} · ${[c.city, c.state].filter(Boolean).join(", ")}`}
        actions={
          <>
            <PrintButton />
            <Button variant="outline" onClick={() => setGranting(true)}><KeyRound /> Portal login</Button>
            <Button variant="outline" onClick={() => setEditing(true)}><Pencil /> Edit</Button>
            <Button asChild><Link href={`/broker/policies/new?customer=${c.id}`}><Plus /> Issue policy</Link></Button>
          </>
        }
      />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Policies" value={c.policies.length} />
        <Stat label="Payments received" value={<Money cents={succeeded} />} />
        <Stat label={c.balance_cents < 0 ? "Credit balance" : "Outstanding balance"} value={<Money cents={Math.abs(c.balance_cents)} />}
          emphasis={c.balance_cents > 0} />
        <Stat label="Portal logins" value={logins.data?.length ?? "—"} hint={logins.data?.map((l) => l.email).join(", ")} />
      </div>

      <Panel className="mt-6" title="Customer details">
        <DefinitionList items={[
          ["Primary contact", c.contact_name], ["E-mail", c.email], ["Phone", c.phone || "—"],
          ["Address", [c.address_line1, c.city, c.state, c.postal_code].filter(Boolean).join(", ") || "—"],
          ["Customer since", formatDateTime(c.created_at)], ["Customer ID", <span key="id" className="font-mono text-xs">{c.id}</span>],
        ]} />
      </Panel>

      <Tabs defaultValue="policies" className="mt-6">
        <TabsList className="no-print">
          <TabsTrigger value="policies">Policies</TabsTrigger>
          <TabsTrigger value="ledger">Financial history</TabsTrigger>
          <TabsTrigger value="payments">Payments</TabsTrigger>
        </TabsList>
        <TabsContent value="policies" printAll>
          <Panel title="Policies" bodyClassName="p-0">
            {c.policies.length === 0 ? (
              <EmptyState title="No policies yet" action={<Button size="sm" asChild><Link href={`/broker/policies/new?customer=${c.id}`}>Issue policy</Link></Button>} />
            ) : (
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="pl-4">Policy</TableHead><TableHead>Status</TableHead><TableHead className="hidden md:table-cell">Term</TableHead>
                    <TableHead className="hidden text-right sm:table-cell">Net premium</TableHead><TableHead className="pr-4 text-right">Balance</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {c.policies.map((p) => (
                    <TableRow key={p.id}>
                      <TableCell className="pl-4"><Link href={`/broker/policies/${p.id}`} className="font-medium hover:underline">{p.policy_number}</Link>
                        <div className="text-xs text-muted-foreground">{p.product_name}</div></TableCell>
                      <TableCell><PolicyStatusBadge status={p.display_status} /></TableCell>
                      <TableCell className="hidden text-muted-foreground tabular md:table-cell">{formatDate(p.start_date)} – {formatDate(p.end_date)}</TableCell>
                      <TableCell className="hidden text-right sm:table-cell"><Money cents={p.net_premium_cents} /></TableCell>
                      <TableCell className="pr-4 text-right"><Money cents={p.balance_cents} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </Panel>
        </TabsContent>
        <TabsContent value="ledger" printAll>
          <Panel title="Financial history" description="All ledger entries for this customer across policies.">
            <LedgerTable entries={c.ledger} audience="broker" showPolicy />
          </Panel>
        </TabsContent>
        <TabsContent value="payments" printAll>
          <Panel title="Payments" bodyClassName="p-0">
            <PaymentsTable payments={c.payments} showPolicy filter />
          </Panel>
        </TabsContent>
      </Tabs>
      <CustomerDialog open={editing} onOpenChange={setEditing} customer={c} />
      <PortalAccessDialog open={granting} onOpenChange={setGranting} customer={c} />
    </>
  );
}
