"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCw, Undo2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { RefundsTable } from "@/components/app/money-tables";
import { EmptyState, ErrorState, Money, PageHeader, PageSkeleton, Panel, Stat } from "@/components/app/primitives";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { RefundDialog } from "@/features/policy/refund-dialog";
import { api } from "@/lib/api";
import type { Refund, RefundPreview } from "@/types/api";

type RefundsResponse = {
  refunds: Refund[];
  eligible: (RefundPreview & { policy_id: string; policy_number: string; customer_name: string })[];
};

export default function RefundsPage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["broker", "refunds"], queryFn: () => api.get<RefundsResponse>("broker/refunds") });
  const [target, setTarget] = useState<{ id: string; number: string } | null>(null);
  const retry = useMutation({
    mutationFn: (r: Refund) => api.post<Refund>(`broker/refunds/${r.id}/retry`),
    onSuccess: (r) => { toast.success(`Refund ${r.status}`); qc.invalidateQueries({ queryKey: ["broker"] }); },
    onError: (e) => toast.error(e.message),
  });
  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const done = q.data.refunds.filter((r) => r.status === "succeeded").reduce((s, r) => s + r.amount_cents, 0);
  const pending = q.data.refunds.filter((r) => r.status === "pending").reduce((s, r) => s + r.amount_cents, 0);
  const eligible = q.data.eligible.reduce((s, e) => s + e.refundable_cents, 0);

  return (
    <>
      <PageHeader title="Refunds" description="Credits are refunded through the provider that took the original payment, never above what was paid." />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Stat label="Refunded" value={<Money cents={done} />} definition="Total of all refunds that succeeded." />
        <Stat label="Pending at provider" value={<Money cents={pending} />} definition="Submitted refunds awaiting provider confirmation. Not yet on the ledger." />
        <Stat label="Eligible to refund" value={<Money cents={eligible} />} emphasis={eligible > 0}
          definition="For each policy: the smaller of its credit balance (after pending refunds) and the money it actually paid us, added up across policies." />
      </div>
      <Panel className="mt-6" title="Credits awaiting refund" bodyClassName="p-0">
        {q.data.eligible.length === 0 ? <EmptyState title="No refundable credits" description="Credits appear after cancellations or credit corrections." /> : (
          <Table>
            <TableHeader><TableRow className="hover:bg-transparent">
              <TableHead className="pl-4">Policy</TableHead><TableHead className="hidden text-right sm:table-cell">Credit balance</TableHead>
              <TableHead className="text-right">Refundable</TableHead><TableHead className="pr-4"><span className="sr-only">Action</span></TableHead>
            </TableRow></TableHeader>
            <TableBody>
              {q.data.eligible.map((e) => (
                <TableRow key={e.policy_id}>
                  <TableCell className="pl-4"><Link href={`/broker/policies/${e.policy_id}`} className="font-medium hover:underline">{e.policy_number}</Link>
                    <div className="text-xs text-muted-foreground">{e.customer_name}</div></TableCell>
                  <TableCell className="hidden text-right sm:table-cell"><Money cents={e.credit_available_cents} /></TableCell>
                  <TableCell className="text-right font-medium"><Money cents={e.refundable_cents} /></TableCell>
                  <TableCell className="pr-4 text-right">
                    <Button size="sm" variant="outline" onClick={() => setTarget({ id: e.policy_id, number: e.policy_number })}><Undo2 /> Refund</Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Panel>
      <Panel className="mt-6" title="Refund history" bodyClassName="p-0">
        <RefundsTable refunds={q.data.refunds} showPolicy actions={(r) => r.status === "pending" ? (
          <Button size="xs" variant="outline" disabled={retry.isPending} onClick={() => retry.mutate(r)}><RotateCw /> Retry</Button>
        ) : null} />
      </Panel>
      {target && <RefundDialog policyId={target.id} policyNumber={target.number} open={!!target} onOpenChange={(v) => !v && setTarget(null)} />}
    </>
  );
}
