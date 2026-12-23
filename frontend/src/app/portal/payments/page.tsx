"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, X } from "lucide-react";
import { toast } from "sonner";

import { PaymentsTable, RefundsTable } from "@/components/app/money-tables";
import { ErrorState, Money, PageHeader, PageSkeleton, Panel, Stat } from "@/components/app/primitives";
import { PrintButton } from "@/components/app/print";
import { Button } from "@/components/ui/button";
import { api, pollWhile } from "@/lib/api";
import type { Payment, Refund } from "@/types/api";

export default function PaymentsPage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["portal", "payments"], queryFn: () => api.get<{ payments: Payment[]; refunds: Refund[] }>("portal/payments"),
    refetchInterval: (query) => pollWhile(!!query.state.data?.payments.some((x) => x.status === "pending")) });
  const cancel = useMutation({
    mutationFn: (id: string) => api.post<Payment>(`portal/payments/${id}/cancel`),
    onSuccess: (p) => { qc.invalidateQueries({ queryKey: ["portal"] }); toast.success(p.status === "succeeded" ? "That payment had already completed." : "Payment cancelled. No money was taken."); },
    onError: (e) => toast.error(e.message),
  });
  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const paid = q.data.payments.filter((p) => p.status === "succeeded").reduce((s, p) => s + p.amount_cents, 0);
  const refunded = q.data.refunds.filter((r) => r.status === "succeeded").reduce((s, r) => s + r.amount_cents, 0);
  const pendingRefunds = q.data.refunds.filter((r) => r.status === "pending").reduce((s, r) => s + r.amount_cents, 0);
  return (
    <>
      <PageHeader title="Payments" description="Only completed payments reduce what you owe. Failed or cancelled attempts never take money."
        actions={<PrintButton />} />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Stat label="Total paid" value={<Money cents={paid} />} />
        <Stat label="Refunded to you" value={<Money cents={refunded} />} />
        <Stat label="Refunds on the way" value={<Money cents={pendingRefunds} />} />
      </div>
      <Panel className="mt-6" title="Payment history" bodyClassName="p-0">
        <PaymentsTable payments={q.data.payments} showPolicy audience="customer" actions={(p) => p.status === "pending" ? (
          <div className="flex justify-end gap-1">
            {p.checkout_url && <Button size="xs" variant="outline" asChild><a href={p.checkout_url}><ExternalLink /> Resume</a></Button>}
            <Button size="xs" variant="ghost" disabled={cancel.isPending} onClick={() => cancel.mutate(p.id)}><X /> Cancel</Button>
          </div>
        ) : null} />
      </Panel>
      <Panel className="mt-6" title="Refunds" description="Refunds go back to the card or PayPal account you paid with." bodyClassName="p-0">
        <RefundsTable refunds={q.data.refunds} showPolicy audience="customer" />
      </Panel>
    </>
  );
}
