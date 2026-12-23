"use client";

import { DifferenceFormula, PremiumRule, ProrationFormula } from "@/components/app/math";
import { ChevronDown, Calculator } from "lucide-react";
import { useState } from "react";

import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { cn } from "@/lib/utils";
import { formatCents, formatDate, lastCoveredDay } from "@/lib/format";
import type { CorrectionPreview } from "@/types/api";

/** "How was this calculated?" — every number comes from the server's calculation data. */
export function CorrectionExplainer({ p, defaultOpen = false }: { p: CorrectionPreview; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const adj = p.adjustment_cents;
  return (
    <Collapsible open={open} onOpenChange={setOpen} className="rounded-lg border bg-secondary/40">
      <CollapsibleTrigger className="flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left text-sm font-medium">
        <span className="flex items-center gap-2"><Calculator className="size-4 text-brand" /> How was this calculated?</span>
        <ChevronDown className={cn("size-4 text-muted-foreground transition-transform", open && "rotate-180")} />
      </CollapsibleTrigger>
      <CollapsibleContent>
        <ol className="space-y-3 border-t px-3 py-3 text-sm">
          <Step n={1} title="Count the covered days (start included, end excluded)">
            Coverage ends {formatDate(p.end_date)} (exclusive), so the last covered day is {formatDate(lastCoveredDay(p.end_date))}.
            <br />Original: {formatDate(p.original_effective_date)} → {p.original_days} days. Corrected: {formatDate(p.revised_effective_date)} → {p.revised_days} days
            {p.day_difference !== 0 && <> ({p.day_difference > 0 ? "+" : ""}{p.day_difference} days)</>}.
          </Step>
          <Step n={2} title="Apply Actual/365 pro-rata">
            <div className="space-y-1.5 rounded-lg border bg-card px-3 py-2">
              <PremiumRule />
              <ProrationFormula label="Original" formula={p.original_formula} />
              <ProrationFormula label="Revised" formula={p.revised_formula} />
            </div>
            Daily rate: {p.daily_rate}. Rounded once, to the cent, half-up.
          </Step>
          <Step n={3} title="Compare with what was already charged for this coverage">
            Already recognised for this coverage (original charge plus any earlier corrections): {formatCents(p.premium_position_cents)}.
            <span className="my-1.5 block rounded-lg border bg-card px-3 py-2">
              <DifferenceFormula a={formatCents(p.revised_premium_cents)} b={formatCents(p.premium_position_cents)} result={formatCents(adj, { signed: true })} resultLabel="adjustment" />
            </span>
            {adj > 0 ? " (debit adjustment — the customer owes more)" : adj < 0 ? " (credit adjustment — the customer is credited)" : " (no ledger entry)"}.
          </Step>
          <Step n={4} title="Post it as a new ledger line">
            The original {formatCents(p.original_premium_cents)} charge and its payment are never edited. The correction is a
            separate line referencing the original charge, so the balance moves from {formatCents(p.balance_before_cents)} to{" "}
            <span className="font-semibold">{formatCents(p.balance_after_cents)}</span>.
          </Step>
        </ol>
      </CollapsibleContent>
    </Collapsible>
  );
}

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <li className="flex gap-2.5">
      <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-card text-[11px] font-semibold ring-1 ring-border">{n}</span>
      <div className="min-w-0 space-y-1"><div className="font-medium text-foreground">{title}</div><div className="text-muted-foreground">{children}</div></div>
    </li>
  );
}
