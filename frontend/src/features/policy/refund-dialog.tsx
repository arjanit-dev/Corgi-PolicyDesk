"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { Money, ProviderBadge } from "@/components/app/primitives";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api, newIdempotencyKey } from "@/lib/api";
import { centsToInput, formatCents, parseDollarsToCents } from "@/lib/format";
import type { Refund, RefundPreview } from "@/types/api";

function RefundDialogContent({ policyId, policyNumber, open, onOpenChange }: {
  policyId: string; policyNumber: string; open: boolean; onOpenChange: (v: boolean) => void;
}) {
  const qc = useQueryClient();
  const preview = useQuery({
    queryKey: ["broker", "refund-preview", policyId],
    queryFn: () => api.get<RefundPreview>(`broker/policies/${policyId}/refunds/preview`),
    enabled: open,
  });
  const [typed, setAmount] = useState<string | null>(null);
  const amount = typed ?? (preview.data ? centsToInput(preview.data.refundable_cents) : "");
  const [reason, setReason] = useState("Refund of credit balance");
  const idem = useRef(newIdempotencyKey());

  const cents = parseDollarsToCents(amount) ?? 0;
  const max = preview.data?.refundable_cents ?? 0;
  const submit = useMutation({
    mutationFn: () => api.post<Refund[]>(`broker/policies/${policyId}/refunds`, { amount_cents: cents, reason: reason.trim() }, idem.current),
    onSuccess: (refunds) => {
      qc.invalidateQueries({ queryKey: ["broker"] });
      const pending = refunds.filter((r) => r.status === "pending").length;
      toast.success(pending ? `${pending} refund(s) submitted and pending at the provider` : `Refunded ${formatCents(cents)}`);
      onOpenChange(false);
    },
    onError: (e) => toast.error(e.message),
  });
  return (
    <>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Refund credit · {policyNumber}</DialogTitle>
          <DialogDescription>Refunds go back to the original payment(s), newest first, and never exceed what was paid.</DialogDescription>
        </DialogHeader>
        {preview.isPending ? <Loader2 className="mx-auto size-5 animate-spin text-muted-foreground" /> : preview.data && (
          <div className="space-y-3">
            <dl className="grid grid-cols-2 gap-2 rounded-lg border p-3 text-sm">
              <div><dt className="text-xs text-muted-foreground">Credit balance</dt><dd><Money cents={preview.data.credit_available_cents} /></dd></div>
              <div><dt className="text-xs text-muted-foreground">Refundable now</dt><dd className="font-semibold"><Money cents={max} /></dd></div>
            </dl>
            <ul className="space-y-1 text-xs text-muted-foreground">
              {preview.data.payments.map((p) => (
                <li key={p.payment_id} className="flex justify-between gap-2"><ProviderBadge provider={p.provider} />
                  <span className="tabular">{formatCents(p.remaining_cents)} of {formatCents(p.amount_cents)} refundable</span></li>
              ))}
            </ul>
            <div className="space-y-1.5">
              <Label htmlFor="refund-amount">Amount ($)</Label>
              <Input id="refund-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} aria-invalid={cents <= 0 || cents > max} />
              {cents > max && <p className="text-xs text-destructive">At most {formatCents(max)} can be refunded.</p>}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="refund-reason">Reason</Label>
              <Textarea id="refund-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
            </div>
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button disabled={!preview.data || cents <= 0 || cents > max || reason.trim().length < 3 || submit.isPending} onClick={() => submit.mutate()}>
            {submit.isPending && <Loader2 className="animate-spin" />} Refund {formatCents(cents)}
          </Button>
        </DialogFooter>
      </DialogContent>
    </>
  );
}

/** Content mounts only while open, so every opening starts with fresh state and a new idempotency key. */
export function RefundDialog(props: { policyId: string; policyNumber: string; open: boolean; onOpenChange: (v: boolean) => void }) {
  return <Dialog open={props.open} onOpenChange={props.onOpenChange}>{props.open && <RefundDialogContent {...props} />}</Dialog>;
}
