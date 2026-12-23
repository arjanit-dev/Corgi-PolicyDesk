"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CreditCard, ExternalLink, FlaskConical, Loader2, RefreshCw, Wallet } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { useCheckPaymentStatus } from "@/features/payment-details";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError, api, newIdempotencyKey } from "@/lib/api";
import { cn } from "@/lib/utils";
import { centsToInput, formatCents, parseDollarsToCents } from "@/lib/format";
import type { Payment, ProviderOption } from "@/types/api";

const ICON = { stripe: CreditCard, paypal: Wallet, simulated: FlaskConical } as const;

function PayDialogContent({ policyId, policyNumber, outstandingCents, onOpenChange }: {
  policyId: string; policyNumber: string; outstandingCents: number; open: boolean; onOpenChange: (v: boolean) => void;
}) {
  const qc = useQueryClient();
  const providers = useQuery({ queryKey: ["portal", "providers"], queryFn: () => api.get<ProviderOption[]>("portal/payment-providers") });
  const [chosen, setProvider] = useState<string>("");
  const provider = chosen || providers.data?.[0]?.name || "";
  const [mode, setMode] = useState<"full" | "partial">("full");
  const [amount, setAmount] = useState(centsToInput(outstandingCents));
  const [inProgress, setInProgress] = useState<string | null>(null);
  const idem = useRef(newIdempotencyKey());

  const cents = mode === "full" ? outstandingCents : parseDollarsToCents(amount) ?? 0;
  const valid = cents > 0 && cents <= outstandingCents && !!provider;

  const start = useMutation({
    mutationFn: () => api.post<Payment>("portal/payments", {
      policy_id: policyId, provider, ...(mode === "partial" ? { amount_cents: cents } : {}),
    }, idem.current),
    onSuccess: (p) => {
      if (p.checkout_url) window.location.assign(p.checkout_url);
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === "payment_in_progress") setInProgress(String(e.details.payment_id ?? ""));
      else toast.error(e.message);
      idem.current = newIdempotencyKey();
    },
  });
  const existing = useQuery({
    queryKey: ["portal", "payment", inProgress],
    queryFn: () => api.get<Payment>(`portal/payments/${inProgress}`),
    enabled: !!inProgress,
  });
  const check = useCheckPaymentStatus("customer");
  const cancelExisting = useMutation({
    mutationFn: () => api.post<Payment>(`portal/payments/${inProgress}/cancel`),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ["portal"] });
      if (p.status === "succeeded") { toast.success("That payment had already completed."); onOpenChange(false); }
      else { toast.success("Previous payment cancelled. No money was taken."); setInProgress(null); }
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Pay {policyNumber}</DialogTitle>
          <DialogDescription>Outstanding balance {formatCents(outstandingCents)}. You&apos;ll complete payment on the provider&apos;s secure page.</DialogDescription>
        </DialogHeader>

        {inProgress ? (
          <div className="space-y-3 rounded-lg border border-warning/30 bg-warning-soft p-3 text-sm">
            <p className="flex gap-2 font-medium text-warning"><AlertTriangle className="size-4 shrink-0" /> A payment is already in progress</p>
            {existing.data && <p className="text-foreground">{formatCents(existing.data.amount_cents)} via {existing.data.provider}, started earlier. Your balance only changes once the provider confirms it.</p>}
            <div className="flex flex-wrap gap-2">
              {existing.data?.checkout_url && <Button size="sm" asChild><a href={existing.data.checkout_url}><ExternalLink /> Resume payment</a></Button>}
              {existing.data && existing.data.provider !== "simulated" && (
                <Button size="sm" variant="outline" disabled={check.isPending} onClick={() => check.mutate(existing.data!.id, {
                  onSuccess: (p) => { if (p.status !== "pending") { setInProgress(null); if (p.status === "succeeded") onOpenChange(false); } },
                })}>
                  {check.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />} Check status
                </Button>
              )}
              <Button size="sm" variant="outline" disabled={cancelExisting.isPending} onClick={() => cancelExisting.mutate()}>
                {cancelExisting.isPending && <Loader2 className="animate-spin" />} Cancel it and start over
              </Button>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">Payment method</legend>
              {providers.isPending ? <Loader2 className="size-4 animate-spin text-muted-foreground" /> : (providers.data ?? []).map((p) => {
                const Icon = ICON[p.name];
                return (
                  <label key={p.name} className={cn("flex cursor-pointer items-center gap-3 rounded-lg border px-3 py-2.5 text-sm",
                    provider === p.name ? "border-brand bg-brand-soft/50" : "hover:bg-secondary/50")}>
                    <input type="radio" name="provider" value={p.name} checked={provider === p.name} onChange={() => setProvider(p.name)} className="accent-[var(--brand)]" />
                    <Icon className="size-4 text-muted-foreground" />
                    <span className="flex-1">{p.label}</span>
                    {p.simulated && <span className="text-xs text-muted-foreground">demo only</span>}
                  </label>
                );
              })}
              {providers.data?.length === 0 && <p className="text-sm text-muted-foreground">No payment provider is configured.</p>}
            </fieldset>
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">Amount</legend>
              <div className="flex gap-2">
                <Button type="button" size="sm" variant={mode === "full" ? "default" : "outline"} onClick={() => setMode("full")}>Full balance</Button>
                <Button type="button" size="sm" variant={mode === "partial" ? "default" : "outline"} onClick={() => setMode("partial")}>Partial payment</Button>
              </div>
              {mode === "partial" && (
                <div className="space-y-1">
                  <Label htmlFor="pay-amount" className="text-xs text-muted-foreground">Amount ($)</Label>
                  <Input id="pay-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} aria-invalid={!valid} />
                  {cents > outstandingCents && <p className="text-xs text-destructive">You can&apos;t pay more than you owe.</p>}
                </div>
              )}
            </fieldset>
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Close</Button>
          {!inProgress && (
            <Button disabled={!valid || start.isPending} onClick={() => start.mutate()} data-testid="start-payment">
              {start.isPending && <Loader2 className="animate-spin" />} Continue to pay {formatCents(cents)}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </>
  );
}

/** Content mounts only while open, so every opening starts with fresh state and a new idempotency key. */
export function PayDialog(props: { policyId: string; policyNumber: string; outstandingCents: number; open: boolean; onOpenChange: (v: boolean) => void }) {
  return <Dialog open={props.open} onOpenChange={props.onOpenChange}>{props.open && <PayDialogContent {...props} />}</Dialog>;
}
