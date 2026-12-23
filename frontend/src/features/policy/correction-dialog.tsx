"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, Loader2 } from "lucide-react";
import { useDeferredValue, useRef, useState } from "react";
import { toast } from "sonner";

import { Money } from "@/components/app/primitives";
import { DatePicker } from "@/components/app/date-picker";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, api, newIdempotencyKey } from "@/lib/api";
import { centsToInput, formatCents, formatDate, parseDollarsToCents } from "@/lib/format";
import type { Coverage, CorrectionPreview, PolicyDetail } from "@/types/api";

import { CorrectionExplainer } from "./calc-explainer";

/**
 * Retroactive correction of a coverage's effective date (and optionally its annual premium).
 * Every change of the inputs asks the server for a fresh preview; confirming sends the
 * preview's policy version so a concurrent change can't be applied blindly.
 */
function CorrectionDialogContent({ policy, coverage, open, onOpenChange }: {
  policy: PolicyDetail; coverage: Coverage; open: boolean; onOpenChange: (v: boolean) => void;
}) {
  const qc = useQueryClient();
  const [date, setDate] = useState(coverage.effective_date);
  const [annual, setAnnual] = useState(centsToInput(coverage.annual_premium_cents));
  const [reason, setReason] = useState("");
  const [acknowledged, setAcknowledged] = useState(false);
  const idem = useRef(newIdempotencyKey());

  const annualCents = parseDollarsToCents(annual);
  const input = useDeferredValue({ date, annualCents });
  const unchanged = input.date === coverage.effective_date && input.annualCents === coverage.annual_premium_cents;
  const preview = useQuery({
    queryKey: ["correction-preview", policy.id, coverage.id, input.date, input.annualCents, policy.lock_version],
    queryFn: () => api.post<CorrectionPreview>(`broker/policies/${policy.id}/coverages/${coverage.id}/corrections/preview`, {
      effective_date: input.date,
      ...(input.annualCents !== coverage.annual_premium_cents ? { annual_premium_cents: input.annualCents } : {}),
    }),
    enabled: open && !!input.date && !!input.annualCents && !unchanged,
    retry: false,
  });
  const p = preview.data;

  const confirm = useMutation({
    mutationFn: () => api.post<PolicyDetail>(`broker/policies/${policy.id}/coverages/${coverage.id}/corrections`, {
      effective_date: p!.revised_effective_date,
      ...(p!.revised_annual_premium_cents !== coverage.annual_premium_cents ? { annual_premium_cents: p!.revised_annual_premium_cents } : {}),
      reason: reason.trim(),
      expected_version: p!.expected_version,
      acknowledged_no_known_losses: p!.requires_loss_acknowledgment && acknowledged,
    }, idem.current),
    onSuccess: (updated) => {
      qc.setQueryData(["broker", "policy", policy.id], updated);
      qc.invalidateQueries({ queryKey: ["broker"] });
      toast.success(p!.adjustment_cents === 0 ? "Correction recorded (no financial change)"
        : `Correction posted: ${formatCents(p!.adjustment_cents, { signed: true })}`);
      onOpenChange(false);
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === "stale_preview") {
        qc.invalidateQueries({ queryKey: ["broker", "policy", policy.id] });
        toast.error("The policy changed since this preview. Review the updated numbers and confirm again.");
        idem.current = newIdempotencyKey();
      } else toast.error(e.message);
    },
  });

  const reasonOk = reason.trim().length >= 3;
  const ackOk = !p?.requires_loss_acknowledgment || acknowledged;
  return (
    <>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Correct {coverage.name}</DialogTitle>
          <DialogDescription>
            Fix a recorded mistake. The original charge stays on the statement; only the difference against the
            current revision (#{coverage.revisions.length}) is posted.
          </DialogDescription>
        </DialogHeader>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="corr-date">Corrected effective date</Label>
            <DatePicker id="corr-date" value={date} min={coverage.kind === "additional" ? policy.start_date : undefined}
              max={policy.end_date} onChange={setDate} data-testid="correction-date" />
            <p className="text-xs text-muted-foreground">Currently recorded: {formatDate(coverage.effective_date)}</p>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="corr-annual">Annual premium ($)</Label>
            <Input id="corr-annual" inputMode="decimal" value={annual} onChange={(e) => setAnnual(e.target.value)} aria-invalid={!annualCents} />
            <p className="text-xs text-muted-foreground">Leave unchanged unless the rate itself was wrong.</p>
          </div>
        </div>

        <div className="min-h-40" aria-live="polite">
          {unchanged ? (
            <p className="rounded-lg border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">Change the date or premium to see a recalculated preview.</p>
          ) : preview.isPending && preview.fetchStatus !== "idle" ? (
            <div className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Calculating…</div>
          ) : preview.isError ? (
            <p role="alert" className="flex items-start gap-2 rounded-lg bg-destructive/8 px-3 py-3 text-sm text-destructive">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" /> {preview.error.message}
            </p>
          ) : p ? (
            <div className="space-y-3" data-testid="correction-preview">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent"><TableHead /><TableHead className="text-right">Original</TableHead><TableHead /><TableHead className="text-right">Corrected</TableHead></TableRow>
                </TableHeader>
                <TableBody className="tabular">
                  <Row label="Effective date" a={formatDate(p.original_effective_date)} b={formatDate(p.revised_effective_date)} />
                  <Row label="Covered days" a={String(p.original_days)} b={String(p.revised_days)} testid="revised-days" />
                  <Row label="Annual premium" a={formatCents(p.original_annual_premium_cents)} b={formatCents(p.revised_annual_premium_cents)} />
                  <Row label="Premium for period" a={formatCents(p.original_premium_cents)} b={formatCents(p.revised_premium_cents)} testid="revised-premium" />
                </TableBody>
              </Table>
              <div className="grid gap-2 rounded-lg border bg-card p-3 text-sm sm:grid-cols-3">
                <Figure label="Previously charged" cents={p.premium_position_cents} />
                <Figure label="Adjustment" cents={p.adjustment_cents} signed strong testid="adjustment" />
                <Figure label="Balance after" cents={p.balance_after_cents} hint={`was ${formatCents(p.balance_before_cents)}`} testid="balance-after" />
              </div>
              <p className="rounded-lg bg-brand-soft/60 px-3 py-2.5 text-sm text-foreground" data-testid="correction-explanation">{p.explanation}</p>
              <CorrectionExplainer p={p} />
            </div>
          ) : null}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="corr-reason">Reason for correction (shown in the audit trail)</Label>
          <Textarea id="corr-reason" value={reason} onChange={(e) => setReason(e.target.value)} rows={2}
            placeholder="e.g. Signed application shows cyber coverage was bound on Sep 16" />
        </div>

        {p?.requires_loss_acknowledgment && (
          <label htmlFor="corr-ack" className="flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2.5 text-sm text-foreground">
            <Checkbox id="corr-ack" checked={acknowledged} onCheckedChange={(v) => setAcknowledged(v === true)}
              className="mt-0.5" data-testid="loss-acknowledgment" />
            <span>
              <span className="font-medium">Retroactive coverage.</span> {p.loss_acknowledgment_text}
            </span>
          </label>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={() => confirm.mutate()} disabled={!p || preview.isFetching || !reasonOk || !ackOk || confirm.isPending || unchanged} data-testid="confirm-correction">
            {confirm.isPending && <Loader2 className="animate-spin" />}
            Confirm correction{p && p.adjustment_cents !== 0 && <> · {formatCents(p.adjustment_cents, { signed: true })}</>}
          </Button>
        </DialogFooter>
      </DialogContent>
    </>
  );
}

function Row({ label, a, b, testid }: { label: string; a: string; b: string; testid?: string }) {
  return (
    <TableRow className="hover:bg-transparent">
      <TableCell className="text-muted-foreground">{label}</TableCell>
      <TableCell className="text-right">{a}</TableCell>
      <TableCell className="w-6 text-center text-muted-foreground"><ArrowRight className="mx-auto size-3.5" /></TableCell>
      <TableCell className={a !== b ? "text-right font-semibold text-foreground" : "text-right"} data-testid={testid}>{b}</TableCell>
    </TableRow>
  );
}

function Figure({ label, cents, signed, strong, hint, testid }: {
  label: string; cents: number; signed?: boolean; strong?: boolean; hint?: string; testid?: string;
}) {
  return (
    <div>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={strong ? "text-lg font-semibold" : "text-base font-medium"} data-testid={testid}><Money cents={cents} signed={signed} /></div>
      {hint && <div className="text-xs text-muted-foreground">{hint}</div>}
    </div>
  );
}

/** Content mounts only while open, so every opening starts with fresh state and a new idempotency key. */
export function CorrectionDialog(props: { policy: PolicyDetail; coverage: Coverage; open: boolean; onOpenChange: (v: boolean) => void }) {
  return <Dialog open={props.open} onOpenChange={props.onOpenChange}>{props.open && <CorrectionDialogContent {...props} />}</Dialog>;
}
