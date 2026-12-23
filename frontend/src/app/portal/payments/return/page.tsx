"use client";

// Landing page after Stripe/PayPal checkout. The URL alone proves nothing: we ask OUR backend,
// which asks the provider server-side (Stripe: retrieve session; PayPal: capture order).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CircleCheck, Clock, Loader2, XCircle } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { Money, PaymentStatusBadge } from "@/components/app/primitives";
import { PrintButton } from "@/components/app/print";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { PROVIDER_LABEL } from "@/lib/labels";
import { cn } from "@/lib/utils";
import type { Payment, PolicyDetail } from "@/types/api";

function ReturnInner() {
  const params = useSearchParams();
  const qc = useQueryClient();
  const paymentId = params.get("payment_id");
  const canceled = params.get("canceled") === "1";
  const [payment, setPayment] = useState<Payment | null>(null);
  const [error, setError] = useState<string | null>(null);
  const attempts = useRef(0);

  useEffect(() => {
    if (!paymentId) return;
    let stop = false;
    async function run() {
      try {
        const p = canceled
          ? await api.post<Payment>(`portal/payments/${paymentId}/cancel`)
          : await api.post<Payment>(`portal/payments/${paymentId}/confirm`);
        if (stop) return;
        setPayment(p);
        qc.invalidateQueries({ queryKey: ["portal"] });
        // Webhooks/async methods may lag a few seconds: poll a little while pending.
        if (p.status === "pending" && attempts.current++ < 8) setTimeout(run, 2500);
      } catch (e) {
        if (!stop) setError(e instanceof Error ? e.message : "Could not confirm payment");
      }
    }
    run();
    return () => { stop = true; };
  }, [paymentId, canceled, qc]);

  const status = payment?.status;
  const policy = useQuery({
    queryKey: ["portal", "policy", payment?.policy_id],
    queryFn: () => api.get<PolicyDetail>(`portal/policies/${payment!.policy_id}`),
    enabled: !!payment && status !== "pending",
  });

  const tone = !payment && !error ? "loading" : error ? "error" : status === "succeeded" ? "success" : status === "pending" ? "pending" : "failed";
  const head = {
    loading: { icon: Loader2, ring: "bg-muted text-muted-foreground", title: "Confirming your payment…", text: "We're checking with the payment provider. Please don't close this page." },
    error: { icon: XCircle, ring: "bg-destructive/10 text-destructive", title: "We couldn't confirm this payment yet", text: `${error ?? ""} If money was taken, it will appear automatically once the provider notifies us.` },
    success: { icon: CircleCheck, ring: "bg-success/10 text-success", title: "Payment received", text: "Thank you. Your payment has been applied to your balance." },
    pending: { icon: Clock, ring: "bg-warning/10 text-warning", title: "Payment processing", text: "The provider hasn't confirmed it yet. Your balance will update automatically once it does." },
    failed: { icon: XCircle, ring: "bg-muted text-muted-foreground", title: status === "canceled" ? "Payment cancelled" : "Payment failed", text: `${payment?.failure_reason ?? "No money was taken."} Your balance is unchanged.` },
  }[tone];
  const Icon = head.icon;
  const reference = payment?.provider_payment_id ?? payment?.provider_order_id;

  return (
    <div className="mx-auto max-w-lg py-6 sm:py-10" aria-live="polite">
      <div className="overflow-hidden rounded-2xl border bg-card shadow-sm">
        <div className="flex flex-col items-center px-6 pt-8 pb-6 text-center">
          <span className={cn("flex size-14 items-center justify-center rounded-full", head.ring)}>
            <Icon className={cn("size-7", tone === "loading" && "animate-spin")} />
          </span>
          <h1 className="mt-4 text-xl font-semibold tracking-tight" data-testid={tone === "success" ? "payment-success" : undefined}>{head.title}</h1>
          {payment && <div className="mt-2 text-4xl font-bold tracking-tight tabular"><Money cents={payment.amount_cents} /></div>}
          <p className="mt-2 max-w-sm text-sm text-muted-foreground">{head.text}</p>
        </div>

        {payment && (
          <dl className="divide-y border-t px-6 text-sm">
            <Row label="Status"><PaymentStatusBadge status={payment.status} /></Row>
            <Row label="Paid with">{PROVIDER_LABEL[payment.provider]}</Row>
            {policy.data && <Row label="Policy">{policy.data.product_name} · {policy.data.policy_number}</Row>}
            <Row label="Date">{formatDateTime(payment.succeeded_at ?? payment.created_at)}</Row>
            {reference && <Row label="Reference"><code className="max-w-56 truncate font-mono text-xs print:max-w-none print:whitespace-normal print:break-all" title={reference}>{reference}</code></Row>}
            {policy.data && status === "succeeded" && (
              <Row label={policy.data.financials.balance_cents < 0 ? "Credit on your policy" : "Remaining balance"}>
                <Money cents={Math.abs(policy.data.financials.balance_cents)} className="font-semibold" />
              </Row>
            )}
          </dl>
        )}

        <div className="no-print flex flex-col-reverse gap-2 border-t bg-surface/60 px-6 py-4 sm:flex-row sm:items-center">
          {payment?.status === "succeeded" && <div className="sm:mr-auto"><PrintButton label="Print receipt" /></div>}
          <div className="flex flex-col-reverse gap-2 sm:ml-auto sm:flex-row">
            {payment && <Button asChild variant="outline"><Link href={`/portal/policies/${payment.policy_id}`}>View policy</Link></Button>}
            <Button asChild><Link href="/portal">Back to overview <ArrowRight /></Link></Button>
          </div>
        </div>
      </div>
      {payment?.is_simulated && <p className="mt-3 text-center text-xs text-muted-foreground">Simulated payment for the demo. No real money moved.</p>}
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 py-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="flex min-w-0 items-center text-right font-medium">{children}</dd>
    </div>
  );
}

export default function PaymentReturnPage() {
  return <Suspense fallback={null}><ReturnInner /></Suspense>;
}
