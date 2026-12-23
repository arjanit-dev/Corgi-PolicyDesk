"use client";

import { DifferenceFormula, ProrationFormula, RefundFormula } from "@/components/app/math";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Loader2 } from "lucide-react";
import { useDeferredValue, useRef, useState } from "react";
import { toast } from "sonner";

import { Money } from "@/components/app/primitives";
import { DatePicker } from "@/components/app/date-picker";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, api, newIdempotencyKey } from "@/lib/api";
import { formatCents, formatDate, todayIso } from "@/lib/format";
import { PROVIDER_LABEL } from "@/lib/labels";
import type { CancellationPreview, PolicyDetail } from "@/types/api";

function CancelDialogContent({ policy, open, onOpenChange }: { policy: PolicyDetail; open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const initial = todayIso() >= policy.start_date && todayIso() < policy.end_date ? todayIso() : policy.start_date;
  const [date, setDate] = useState(initial);
  const [reason, setReason] = useState("");
  const [refund, setRefund] = useState(true);
  const idem = useRef(newIdempotencyKey());

  const d = useDeferredValue(date);
  const preview = useQuery({
    queryKey: ["cancel-preview", policy.id, d, policy.lock_version],
    queryFn: () => api.post<CancellationPreview>(`broker/policies/${policy.id}/cancellation/preview`, { cancellation_date: d }),
    enabled: open && !!d,
    retry: false,
  });
  const p = preview.data;

  const cancel = useMutation({
    mutationFn: () => api.post<PolicyDetail>(`broker/policies/${policy.id}/cancellation`, {
      cancellation_date: p!.cancellation_date, reason: reason.trim(), expected_version: p!.expected_version,
      issue_refund: refund,
    }, idem.current),
    onSuccess: (updated) => {
      qc.setQueryData(["broker", "policy", policy.id], updated);
      qc.invalidateQueries({ queryKey: ["broker"] });
      const refunded = (updated.refunds_issued ?? []).filter((r) => r.status === "succeeded").reduce((s, r) => s + r.amount_cents, 0);
      const pending = (updated.refunds_issued ?? []).filter((r) => r.status === "pending").length;
      toast.success(`Policy cancelled${refunded ? ` · ${formatCents(refunded)} refunded` : ""}${pending ? ` · ${pending} refund(s) pending` : ""}`);
      onOpenChange(false);
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === "stale_preview") {
        qc.invalidateQueries({ queryKey: ["broker", "policy", policy.id] });
        idem.current = newIdempotencyKey();
      }
      toast.error(e.message);
    },
  });

  return (
    <>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Cancel {policy.policy_number}</DialogTitle>
          <DialogDescription>
            Pro-rata: the customer keeps paying for days used before the cancellation date; unused premium is credited back.
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="cancel-date">Cancellation effective date</Label>
            <DatePicker id="cancel-date" value={date} min={policy.start_date} max={policy.end_date} onChange={setDate} />
            <p className="text-xs text-muted-foreground">Coverage stops at the start of this day.</p>
          </div>
        </div>
        <div className="min-h-32" aria-live="polite">
          {preview.isPending ? (
            <div className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Calculating…</div>
          ) : preview.isError ? (
            <p role="alert" className="flex gap-2 rounded-lg bg-destructive/8 px-3 py-3 text-sm text-destructive"><AlertTriangle className="size-4" /> {preview.error.message}</p>
          ) : p && (
            <div className="space-y-3" data-testid="cancel-preview">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Coverage</TableHead><TableHead className="hidden text-right sm:table-cell">Charged</TableHead>
                    <TableHead className="hidden text-right sm:table-cell">Days used</TableHead><TableHead className="text-right">Earned</TableHead>
                    <TableHead className="text-right">Unearned (credit)</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody className="tabular">
                  {p.lines.map((l) => (
                    <TableRow key={l.coverage_id} className="hover:bg-transparent">
                      <TableCell><div className="font-medium">{l.name}</div><div className="text-xs text-muted-foreground">from {formatDate(l.effective_date)}</div><div className="text-xs text-muted-foreground sm:hidden">{l.used_days} of {l.used_days + l.unused_days} days used</div></TableCell>
                      <TableCell className="hidden text-right sm:table-cell"><Money cents={l.premium_position_cents} /></TableCell>
                      <TableCell className="hidden text-right sm:table-cell">{l.used_days} / {l.used_days + l.unused_days}</TableCell>
                      <TableCell className="text-right"><Money cents={l.earned_premium_cents} /></TableCell>
                      <TableCell className="text-right"><Money cents={l.unearned_premium_cents} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
                <TableFooter>
                  <TableRow className="hover:bg-transparent">
                    <TableCell className="font-semibold sm:hidden">Total</TableCell>
                    <TableCell colSpan={3} className="hidden font-semibold sm:table-cell">Total</TableCell>
                    <TableCell className="text-right"><Money cents={p.total_earned_cents} /></TableCell>
                    <TableCell className="text-right"><Money cents={p.total_unearned_cents} /></TableCell>
                  </TableRow>
                </TableFooter>
              </Table>
              <div className="grid gap-2 rounded-lg border bg-card p-3 text-sm sm:grid-cols-3">
                <div><div className="text-xs text-muted-foreground">Balance before</div><Money cents={p.balance_before_cents} className="font-medium" /></div>
                <div><div className="text-xs text-muted-foreground">Balance after credits</div><Money cents={p.balance_after_cents} className="font-medium" /></div>
                <div><div className="text-xs text-muted-foreground">Refund due</div><span data-testid="refund-due"><Money cents={p.refund.refundable_cents} className="text-lg font-semibold" /></span>
                  {p.refund.credit_available_cents > p.refund.refundable_cents && (
                    <div className="text-xs text-muted-foreground">limited to successful payments</div>)}</div>
              </div>
              <details className="rounded-lg border bg-secondary/40 px-3 py-2 text-sm">
                <summary className="cursor-pointer font-medium">How was this calculated?</summary>
                <div className="mt-2 space-y-2">
                  {p.lines.map((l) => (
                    <div key={l.coverage_id} className="space-y-1 rounded-lg border bg-card px-3 py-2">
                      <div className="text-xs font-semibold text-foreground">{l.name}</div>
                      <ProrationFormula label="Earned" formula={l.earned_formula} />
                      <div className="flex flex-wrap items-center gap-x-3"><span className="w-20 shrink-0 text-xs font-medium text-muted-foreground">Credit</span>
                        <DifferenceFormula a={formatCents(l.premium_position_cents)} b={formatCents(l.earned_premium_cents)} result={formatCents(l.unearned_premium_cents)} resultLabel="unearned" /></div>
                    </div>
                  ))}
                  <div className="rounded-lg border bg-card px-3 py-2">
                    <RefundFormula credit={p.refund.credit_available_cents} capacity={p.refund.payment_capacity_cents} refund={p.refund.refundable_cents} />
                  </div>
                </div>
                <p className="mt-2 text-xs text-muted-foreground">{p.explanation}</p>
              </details>
              {p.refund_allocation.length > 0 && (
                <div className="rounded-lg border bg-card px-3 py-2 text-sm" data-testid="refund-allocation">
                  <div className="mb-1.5 text-xs font-medium text-muted-foreground">Refund allocation · newest payment first, back to the original provider</div>
                  <ul className="space-y-1">
                    {p.refund_allocation.map((a) => (
                      <li key={a.payment_id} className="flex flex-wrap items-baseline justify-between gap-x-3 tabular">
                        <span>{PROVIDER_LABEL[a.provider]} payment of {formatCents(a.payment_amount_cents)}
                          {a.paid_at && <span className="text-muted-foreground"> · {formatDate(a.paid_at.slice(0, 10))}</span>}
                          {a.already_refunded_cents > 0 && <span className="text-muted-foreground"> · {formatCents(a.already_refunded_cents)} already refunded</span>}
                        </span>
                        <span className="font-medium">{formatCents(a.amount_cents)}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {p.warnings.map((w) => <p key={w} className="flex gap-2 rounded-lg bg-warning-soft px-3 py-2 text-sm text-warning"><AlertTriangle className="size-4 shrink-0" />{w}</p>)}
            </div>
          )}
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="cancel-reason">Reason</Label>
          <Textarea id="cancel-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Insured sold the business" />
        </div>
        {p && p.refund.refundable_cents > 0 && (
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={refund} onCheckedChange={(v) => setRefund(v === true)} />
            Refund {formatCents(p.refund.refundable_cents)} to the original payment method(s) now
          </label>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Keep policy</Button>
          <Button variant="destructive" onClick={() => cancel.mutate()} disabled={!p || preview.isFetching || reason.trim().length < 3 || cancel.isPending} data-testid="confirm-cancel">
            {cancel.isPending && <Loader2 className="animate-spin" />} Cancel policy
          </Button>
        </DialogFooter>
      </DialogContent>
    </>
  );
}

/** Content mounts only while open, so every opening starts with fresh state and a new idempotency key. */
export function CancelDialog(props: { policy: PolicyDetail; open: boolean; onOpenChange: (v: boolean) => void }) {
  return <Dialog open={props.open} onOpenChange={props.onOpenChange}>{props.open && <CancelDialogContent {...props} />}</Dialog>;
}
