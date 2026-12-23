"use client";

// SIMULATED checkout — stands in for a hosted provider page when sandbox credentials are not
// configured (local demos, CI). It is clearly labelled and moves no real or test money.
import { useMutation, useQuery } from "@tanstack/react-query";
import { FlaskConical, Loader2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";

import { ErrorState, Money, PageSkeleton } from "@/components/app/primitives";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Payment } from "@/types/api";

export default function SimulatedCheckoutPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const q = useQuery({ queryKey: ["portal", "payment", id], queryFn: () => api.get<Payment>(`portal/payments/${id}`) });
  const act = useMutation({
    mutationFn: (outcome: "succeeded" | "failed") => api.post<Payment>(`portal/payments/${id}/simulate`, { outcome }),
    onSuccess: (p) => router.push(`/portal/payments/return?payment_id=${p.id}&provider=simulated`),
  });
  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ErrorState error={q.error} />;
  const p = q.data;
  return (
    <div className="mx-auto max-w-md py-10">
      <div className="rounded-xl border-2 border-dashed border-warning/40 bg-card p-6">
        <div className="flex items-center gap-2 text-sm font-semibold text-warning"><FlaskConical className="size-4" /> Simulated checkout</div>
        <p className="mt-1 text-sm text-muted-foreground">No card is charged and no money moves. Use Stripe or PayPal sandbox for a real test transaction.</p>
        <div className="mt-5 rounded-lg bg-secondary/60 p-4">
          <div className="text-xs text-muted-foreground">Amount</div>
          <div className="text-2xl font-semibold"><Money cents={p.amount_cents} /></div>
          <div className="mt-1 font-mono text-xs text-muted-foreground">{p.provider_order_id}</div>
        </div>
        {p.status !== "pending" ? (
          <p className="mt-4 text-sm">This payment is already <b>{p.status}</b>.</p>
        ) : (
          <div className="mt-5 grid grid-cols-2 gap-2">
            <Button variant="outline" disabled={act.isPending} onClick={() => act.mutate("failed")}>Simulate decline</Button>
            <Button disabled={act.isPending} onClick={() => act.mutate("succeeded")} data-testid="simulate-approve">
              {act.isPending && <Loader2 className="animate-spin" />} Approve payment
            </Button>
          </div>
        )}
        {act.isError && <p className="mt-3 text-sm text-destructive">{act.error.message}</p>}
        <Button variant="link" className="mt-3 px-0" onClick={() => router.push(`/portal/payments/return?payment_id=${p.id}&provider=simulated&canceled=1`)}>
          Cancel and return
        </Button>
      </div>
    </div>
  );
}
