"use client";

// One place to see a payment's full lifecycle and, while it is pending, ask the provider for its
// real status. "Check status" never trusts the browser: the backend calls Stripe/PayPal itself.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, CircleDashed, Copy, ExternalLink, Loader2, RefreshCw, X, XCircle } from "lucide-react";
import { toast } from "sonner";

import { Money, PaymentStatusBadge, ProviderBadge } from "@/components/app/primitives";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { PROVIDER_LABEL } from "@/lib/labels";
import { cn } from "@/lib/utils";
import type { Payment } from "@/types/api";

type Audience = "broker" | "customer";

/** Plain-language meaning of a pending payment, per provider. */
export function pendingHint(p: Payment, audience: Audience): string {
  const who = audience === "customer" ? "you" : "the customer";
  if (p.provider === "paypal") return `Waiting for ${who} to approve it in PayPal. The balance is unchanged until PayPal confirms.`;
  if (p.provider === "stripe") return `Waiting for ${who} to finish card checkout. The balance is unchanged until Stripe confirms.`;
  return `Waiting for ${who} to finish the demo checkout. The balance is unchanged until it completes.`;
}

function outcome(p: Payment, audience: Audience): { title: string; text: string } {
  const owed = audience === "customer" ? "what you owe" : "the customer's balance";
  switch (p.status) {
    case "succeeded": return { title: "Payment received", text: `Confirmed by ${PROVIDER_LABEL[p.provider]} and applied: it reduced ${owed}.` };
    case "failed": return { title: "Payment failed", text: `${p.failure_reason ?? "The provider declined the payment."} No money was taken and ${owed} did not change.` };
    case "canceled": return { title: "Payment cancelled", text: `The checkout was abandoned or cancelled. No money was taken and ${owed} did not change.` };
    default: return { title: "Processing", text: pendingHint(p, audience) };
  }
}

function Step({ done, failed, active, title, time, children }: {
  done?: boolean; failed?: boolean; active?: boolean; title: string; time?: string | null; children?: React.ReactNode;
}) {
  const Icon = failed ? XCircle : done ? CircleCheck : active ? Loader2 : CircleDashed;
  return (
    <li className="relative flex gap-3 pb-4 last:pb-0">
      <Icon className={cn("mt-0.5 size-4 shrink-0", failed ? "text-destructive" : done ? "text-success" : active ? "animate-spin text-warning" : "text-muted-foreground/50")} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm font-medium">
          {title}
          {time && <span className="text-xs font-normal text-muted-foreground">{formatDateTime(time)}</span>}
        </div>
        {children && <div className="mt-0.5 text-xs text-muted-foreground">{children}</div>}
      </div>
    </li>
  );
}

function Reference({ label, value }: { label: string; value: string | null }) {
  if (!value) return null;
  return (
    <div className="flex items-center justify-between gap-2 py-1.5 text-xs">
      <span className="text-muted-foreground">{label}</span>
      <span className="flex min-w-0 items-center gap-1">
        <code className="truncate font-mono">{value}</code>
        <button type="button" aria-label={`Copy ${label}`} className="rounded p-0.5 text-muted-foreground hover:text-foreground"
          onClick={() => navigator.clipboard.writeText(value).then(() => toast.success("Copied"))}>
          <Copy className="size-3" />
        </button>
      </span>
    </div>
  );
}

/** Ask the provider (via our backend) for the current status of a payment. */
export function useCheckPaymentStatus(audience: Audience) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => audience === "broker"
      ? api.post<Payment>(`broker/payments/${id}/refresh`)
      : api.post<Payment>(`portal/payments/${id}/confirm`),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: [audience === "broker" ? "broker" : "portal"] });
      if (p.status === "succeeded") toast.success(`Payment confirmed by ${PROVIDER_LABEL[p.provider]}.`);
      else if (p.status === "pending") toast.info(`Still pending. ${pendingHint(p, audience)}`);
      else toast.message(outcome(p, audience).title);
    },
    onError: (e) => toast.error(e.message),
  });
}

export function PaymentDetailsDialog({ payment, audience, open, onOpenChange }: {
  payment: Payment; audience: Audience; open: boolean; onOpenChange: (v: boolean) => void;
}) {
  const qc = useQueryClient();
  const check = useCheckPaymentStatus(audience);
  const cancel = useMutation({
    mutationFn: () => api.post<Payment>(`portal/payments/${payment.id}/cancel`),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["portal"] });
      toast.success(p.status === "succeeded" ? "That payment had already completed." : "Payment cancelled. No money was taken.");
    },
    onError: (e) => toast.error(e.message),
  });
  // Show the freshest copy returned by a status check, if any.
  const fresh = check.data?.id === payment.id ? check.data : cancel.data?.id === payment.id ? cancel.data : null;
  const p: Payment = fresh ? { ...payment, ...fresh, policy_number: payment.policy_number, customer_name: payment.customer_name } : payment;
  const pending = p.status === "pending";
  const result = outcome(p, audience);
  const busy = check.isPending || cancel.isPending;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">Payment <Money cents={p.amount_cents} /> <PaymentStatusBadge status={p.status} /></DialogTitle>
          <DialogDescription>
            {p.policy_number ? `Policy ${p.policy_number}` : "Policy payment"}{p.customer_name && audience === "broker" ? ` · ${p.customer_name}` : ""} · {p.currency}
          </DialogDescription>
        </DialogHeader>

        <ol className="rounded-xl border p-4">
          <Step done title="Payment started" time={p.created_at}>
            Checkout created with <ProviderBadge provider={p.provider} />
          </Step>
          <Step done={!pending && p.status === "succeeded"} failed={p.status === "failed" || p.status === "canceled"} active={pending}
            title={result.title} time={p.succeeded_at}>
            {result.text}
          </Step>
        </ol>

        {(p.provider_order_id || p.provider_payment_id) && (
          <div className="divide-y rounded-xl border px-4 py-1">
            <Reference label={p.provider === "stripe" ? "Checkout session" : p.provider === "paypal" ? "PayPal order" : "Demo order"} value={p.provider_order_id} />
            <Reference label={p.provider === "stripe" ? "Payment intent" : p.provider === "paypal" ? "PayPal capture" : "Demo payment"} value={p.provider_payment_id} />
            {audience === "broker" && <Reference label="PolicyDesk ID" value={p.id} />}
          </div>
        )}

        <DialogFooter className="flex-wrap gap-2 sm:justify-between">
          <div className="flex flex-wrap gap-2">
            {pending && p.provider !== "simulated" && (
              <Button variant="outline" disabled={busy} onClick={() => check.mutate(p.id)} data-testid="check-payment-status">
                {check.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />} Check status with {PROVIDER_LABEL[p.provider]}
              </Button>
            )}
            {pending && audience === "customer" && (
              <Button variant="ghost" disabled={busy} onClick={() => cancel.mutate()}><X /> Cancel</Button>
            )}
          </div>
          {pending && audience === "customer" && p.checkout_url ? (
            <Button asChild><a href={p.checkout_url}><ExternalLink /> Resume payment</a></Button>
          ) : (
            <Button variant="outline" onClick={() => onOpenChange(false)}>Close</Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
