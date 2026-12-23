"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { DatePicker } from "@/components/app/date-picker";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { api, newIdempotencyKey } from "@/lib/api";
import { centsToInput, daysBetween, formatCents, formatDate, parseDollarsToCents, todayIso } from "@/lib/format";
import { previewPremiumCents } from "@/lib/premium";
import type { PolicyDetail } from "@/types/api";

function AddCoverageDialogContent({ policy, onOpenChange }: { policy: PolicyDetail; open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const existing = new Set(policy.coverages.map((c) => c.code));
  const options = policy.product.coverage_options.filter((o) => o.kind === "additional" && !existing.has(o.code));
  const defaultDate = todayIso() < policy.start_date ? policy.start_date : todayIso() >= policy.end_date ? policy.start_date : todayIso();
  const [code, setCode] = useState(options[0]?.code ?? "");
  const [date, setDate] = useState(defaultDate);
  const [annual, setAnnual] = useState(options[0] ? centsToInput(options[0].default_annual_premium_cents) : "");
  const [reason, setReason] = useState("Coverage added at customer request");
  const idem = useRef(newIdempotencyKey());
  const opt = options.find((o) => o.code === code);


  const annualCents = parseDollarsToCents(annual) ?? 0;
  const days = date ? daysBetween(date, policy.end_date) : 0;
  const outOfTerm = !date || date < policy.start_date || date >= policy.end_date;

  const add = useMutation({
    mutationFn: () => api.post<PolicyDetail>(`broker/policies/${policy.id}/coverages`, {
      coverage: { code, annual_premium_cents: annualCents }, effective_date: date, reason: reason.trim(),
    }, idem.current),
    onSuccess: (updated) => {
      qc.setQueryData(["broker", "policy", policy.id], updated);
      qc.invalidateQueries({ queryKey: ["broker"] });
      toast.success(`${opt?.name} added`);
      onOpenChange(false);
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Add coverage</DialogTitle>
          <DialogDescription>Charged pro-rata from the effective date to the policy end ({formatDate(policy.end_date)}, exclusive).</DialogDescription>
        </DialogHeader>
        {options.length === 0 ? <p className="text-sm text-muted-foreground">All available coverages are already on this policy.</p> : (
          <div className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="cov-code">Coverage</Label>
              <Select value={code} onValueChange={(v) => {
                setCode(v);
                const next = options.find((o) => o.code === v);
                if (next) setAnnual(centsToInput(next.default_annual_premium_cents));
              }}>
                <SelectTrigger id="cov-code" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>{options.map((o) => <SelectItem key={o.code} value={o.code}>{o.name}</SelectItem>)}</SelectContent>
              </Select>
              {opt && <p className="text-xs text-muted-foreground">{opt.description}</p>}
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="cov-date">Effective date</Label>
                <DatePicker id="cov-date" value={date} min={policy.start_date} max={policy.end_date} onChange={setDate} invalid={outOfTerm} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="cov-annual">Annual premium ($)</Label>
                <Input id="cov-annual" inputMode="decimal" value={annual} onChange={(e) => setAnnual(e.target.value)} aria-invalid={annualCents < 10_000} />
              </div>
            </div>
            <div className="rounded-lg bg-secondary/60 px-3 py-2 text-sm tabular">
              {outOfTerm ? <span className="text-destructive">The effective date must fall within the policy term.</span> : (
                <>{formatCents(annualCents)} × {days} days / 365 ≈ <span className="font-semibold">{formatCents(previewPremiumCents(annualCents, days))}</span>
                  <span className="block text-xs text-muted-foreground">Preview; the server calculates the final charge.</span></>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="cov-reason">Reason</Label>
              <Textarea id="cov-reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
            </div>
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button disabled={!opt || outOfTerm || annualCents < 10_000 || reason.trim().length < 3 || add.isPending} onClick={() => add.mutate()}>
            {add.isPending && <Loader2 className="animate-spin" />} Add and charge {formatCents(previewPremiumCents(annualCents, days))}
          </Button>
        </DialogFooter>
      </DialogContent>
    </>
  );
}

/** Content mounts only while open, so every opening starts with fresh state and a new idempotency key. */
export function AddCoverageDialog(props: { policy: PolicyDetail; open: boolean; onOpenChange: (v: boolean) => void }) {
  return <Dialog open={props.open} onOpenChange={props.onOpenChange}>{props.open && <AddCoverageDialogContent {...props} />}</Dialog>;
}
