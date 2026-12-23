"use client";

import { DifferenceFormula, ProrationFormula } from "./math";
import { ChevronRight } from "lucide-react";
import { Fragment, useState } from "react";

import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { scrollToFocus } from "@/hooks/use-focus";
import { usePrinting } from "@/hooks/use-printing";
import { useTableView } from "@/hooks/use-table-view";
import { cn } from "@/lib/utils";
import { formatCents, formatDate, formatDateTime } from "@/lib/format";
import type { LedgerEntry } from "@/types/api";

import { EmptyState, EntryTypeBadge, Money } from "./primitives";
import { TablePagination, TableToolbar } from "./table-controls";

/**
 * The financial statement: every ledger entry with its running balance. Original charges stay
 * visible; corrections appear as their own lines. Reads oldest-first by default, like a bank
 * statement; the closing balance always comes from the latest entry whatever the sort order.
 */
export function LedgerTable({ entries, audience, showPolicy = false, focusAt }: {
  entries: LedgerEntry[]; audience: "broker" | "customer"; showPolicy?: boolean;
  /** Highlight and expand the entries posted at this moment (deep link from a notification). */
  focusAt?: string;
}) {
  const focusMs = focusAt ? Date.parse(focusAt) : NaN;
  const isFocused = (e: LedgerEntry) => !Number.isNaN(focusMs) && Math.abs(Date.parse(e.recorded_at) - focusMs) < 1500;
  const [open, setOpen] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(entries.filter(isFocused).map((e) => [e.id, true])));
  const firstFocused = entries.find(isFocused)?.id;
  // Printed statements show every explanation, so the paper copy answers "why" on its own.
  const printing = usePrinting();
  const view = useTableView(entries, {
    date: (e) => e.recorded_at, defaultOrder: "oldest", defaultPageSize: 25, focus: isFocused,
  });
  if (entries.length === 0) return <EmptyState title="No transactions yet" />;
  const balance = entries[entries.length - 1].running_balance_cents;
  const detailOf = (e: LedgerEntry, calc: Record<string, unknown>) => (
    <div className="space-y-2 text-sm">
      <p className="max-w-3xl text-foreground">{withoutFormulas(e.customer_explanation, calc)}</p>
      {(typeof calc?.formula === "string" || typeof calc?.revised_formula === "string" || typeof calc?.earned_formula === "string") && (
        <div className="space-y-1.5 rounded-lg border bg-card px-3 py-2.5">
          {typeof calc?.original_formula === "string" && <ProrationFormula label="Original" formula={calc.original_formula} />}
          {typeof calc?.revised_formula === "string" && <ProrationFormula label="Revised" formula={calc.revised_formula} />}
          {typeof calc?.revised_premium_cents === "number" && typeof calc?.premium_position_cents === "number" && (
            <div className="flex flex-wrap items-center gap-x-3"><span className="w-20 shrink-0 text-xs font-medium text-muted-foreground">Difference</span>
              <DifferenceFormula a={formatCents(calc.revised_premium_cents)} b={formatCents(calc.premium_position_cents)} result={formatCents(e.amount_cents, { signed: true })} resultLabel="this line" /></div>
          )}
          {typeof calc?.formula === "string" && <ProrationFormula formula={calc.formula} />}
          {typeof calc?.earned_formula === "string" && <ProrationFormula label="Earned" formula={calc.earned_formula} />}
        </div>
      )}
      <div data-copy-sep className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span>Recorded {formatDateTime(e.recorded_at)}</span>
        {audience === "broker" && e.created_by && <span>By {e.created_by}</span>}
        {audience === "broker" && typeof calc?.reason === "string" && <span>Reason: {String(calc.reason)}</span>}
        {e.related_entry_id && <span>Adjusts the original charge (kept unchanged above)</span>}
        {calc?.simulated === true && <span className="font-medium text-warning">Simulated (no real money)</span>}
      </div>
    </div>
  );
  return (
    <div>
      <TableToolbar view={view}>
        <span className="text-sm text-muted-foreground tabular">{entries.length} {entries.length === 1 ? "entry" : "entries"}</span>
      </TableToolbar>
      <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead className="w-8 print:hidden" />
            <TableHead className="hidden sm:table-cell">Effective</TableHead>
            {showPolicy && <TableHead className="hidden sm:table-cell">Policy</TableHead>}
            <TableHead>Description</TableHead>
            <TableHead className="hidden sm:table-cell">Type</TableHead>
            <TableHead className="text-right">Amount</TableHead>
            <TableHead className="hidden sm:table-cell text-right">Balance</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {view.rows.map((e) => {
            const expanded = printing || !!open[e.id];
            const calc = e.calculation as Record<string, unknown>;
            return (
              <Fragment key={e.id}>
                <TableRow
                  ref={e.id === firstFocused ? scrollToFocus : undefined}
                  className={cn("cursor-pointer", expanded && "bg-muted/40", isFocused(e) && "bg-brand-soft/60 shadow-[inset_3px_0_0_var(--brand)] hover:bg-brand-soft/70")}
                  onClick={() => setOpen((o) => ({ ...o, [e.id]: !o[e.id] }))}
                  data-testid={`ledger-row-${e.entry_type}`}
                >
                  <TableCell className="pr-0 print:hidden">
                    <button
                      type="button"
                      aria-expanded={expanded}
                      aria-label={expanded ? "Hide details" : "Show details"}
                      className="rounded p-0.5 text-muted-foreground hover:text-foreground"
                      onClick={(ev) => { ev.stopPropagation(); setOpen((o) => ({ ...o, [e.id]: !o[e.id] })); }}
                    >
                      <ChevronRight className={cn("size-4 transition-transform", expanded && "rotate-90")} />
                    </button>
                  </TableCell>
                  <TableCell className="hidden sm:table-cell whitespace-nowrap tabular text-muted-foreground">{formatDate(e.effective_date)}</TableCell>
                  {showPolicy && <TableCell className="hidden sm:table-cell whitespace-nowrap text-muted-foreground">{e.policy_number}</TableCell>}
                  <TableCell className="max-w-[22rem] whitespace-normal font-medium text-foreground sm:truncate sm:whitespace-nowrap print:max-w-none">
                    {e.description}
                    <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs font-normal text-muted-foreground sm:hidden">
                      {formatDate(e.effective_date)}{showPolicy && ` · ${e.policy_number}`} <EntryTypeBadge type={e.entry_type} audience={audience} />
                    </span>
                  </TableCell>
                  <TableCell className="hidden sm:table-cell"><EntryTypeBadge type={e.entry_type} audience={audience} /></TableCell>
                  <TableCell className="text-right"><Money cents={e.amount_cents} signed className="font-medium" /></TableCell>
                  <TableCell className="hidden sm:table-cell text-right"><Money cents={e.running_balance_cents} className="text-muted-foreground" /></TableCell>
                </TableRow>
                {expanded && (
                  <TableRow className="bg-muted/40 hover:bg-muted/40">
                    <TableCell className="hidden sm:table-cell print:hidden" />
                    <TableCell colSpan={showPolicy ? 6 : 5} className="hidden pb-4 whitespace-normal sm:table-cell sm:whitespace-normal">{detailOf(e, calc)}</TableCell>
                    <TableCell colSpan={3} className="pb-4 whitespace-normal sm:hidden">{detailOf(e, calc)}</TableCell>
                  </TableRow>
                )}
              </Fragment>
            );
          })}
        </TableBody>
        <TableFooter>
          <TableRow className="hover:bg-transparent">
            <TableCell colSpan={2} className="font-semibold sm:hidden">
              {balance > 0 ? "Outstanding balance" : balance < 0 ? "Credit balance" : "Balance"}
            </TableCell>
            {/* The chevron column is hidden in print, so the label spans one column less there. */}
            <TableCell colSpan={(showPolicy ? 6 : 5) - (printing ? 1 : 0)} className="hidden font-semibold sm:table-cell">
              {balance > 0 ? "Outstanding balance" : balance < 0 ? "Credit balance" : "Balance"}
            </TableCell>
            <TableCell className="text-right" data-testid="statement-balance">
              <Money cents={balance} className="font-semibold" />
            </TableCell>
          </TableRow>
        </TableFooter>
      </Table>
      </div>
      <TablePagination view={view} label="entries" />
    </div>
  );
}


/** The typeset formula is shown right below the explanation, so drop the inline copy of it. */
function withoutFormulas(text: string, calc: Record<string, unknown>): string {
  let out = text;
  for (const key of ["formula", "original_formula", "revised_formula", "earned_formula"]) {
    const f = calc?.[key];
    if (typeof f !== "string" || !f) continue;
    out = out.split(` (${f})`).join("").split(` ${f}.`).join("").split(f).join("");
  }
  return out.replace(/ {2,}/g, " ").trim();
}
