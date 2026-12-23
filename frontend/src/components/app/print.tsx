"use client";

import { Printer } from "lucide-react";

import { Button } from "@/components/ui/button";
import { usePrinting } from "@/hooks/use-printing";
import { formatDateTime } from "@/lib/format";

import { CorgiLogo } from "./brand";

/** Opens the browser's print dialog; "Save as PDF" there produces the PDF. */
export function PrintButton({ label = "Print / PDF", disabled }: { label?: string; disabled?: boolean }) {
  return (
    <Button variant="outline" onClick={() => window.print()} disabled={disabled}>
      <Printer /> {label}
    </Button>
  );
}

/**
 * Page frame for print. On screen it is plain block layout and adds nothing. On paper the page has
 * no CSS margin (which also stops the browser printing its own date / URL header and footer), and
 * this frame supplies the margins instead: browsers repeat a table's <thead> and <tfoot> on every
 * printed page, so the Corgi letterhead and the PolicyDesk footer appear on each page of the PDF.
 */
export function PrintFrame({ area, children }: { area: "broker" | "portal"; children: React.ReactNode }) {
  return (
    <table className="pd-print-frame">
      <thead className="pd-print-only">
        <tr><td><PrintHeader area={area} /></td></tr>
      </thead>
      <tbody>
        <tr><td>{children}</td></tr>
      </tbody>
      <tfoot className="pd-print-only">
        <tr><td><PrintFooter /></td></tr>
      </tfoot>
    </table>
  );
}

/**
 * Letterhead: Corgi logo, product name, who the copy is for and when it was printed. The timestamp
 * renders only while printing, so it is the moment of printing and never a hydration mismatch.
 */
function PrintHeader({ area }: { area: "broker" | "portal" }) {
  const printing = usePrinting();
  return (
    <div className="mb-6 flex items-end justify-between gap-6 border-b-2 border-brand pb-3">
      <div className="flex shrink-0 items-center gap-3">
        <CorgiLogo className="h-8" />
        <div className="border-l pl-3 leading-tight">
          <div className="text-base font-semibold text-foreground">PolicyDesk</div>
          <div className="text-xs whitespace-nowrap text-muted-foreground">
            {area === "broker" ? "Broker copy" : "Policyholder copy"}
          </div>
        </div>
      </div>
      <div className="text-right text-xs leading-relaxed whitespace-nowrap text-muted-foreground">
        {printing && <div>Printed {formatDateTime(new Date().toISOString())}</div>}
        <div>All amounts in USD</div>
      </div>
    </div>
  );
}

function PrintFooter() {
  return (
    <div className="mt-6 flex justify-between gap-6 border-t pt-2 text-[10px] whitespace-nowrap text-muted-foreground">
      <span>PolicyDesk · Commercial policy administration</span>
      <span>Test environment · fictional data · no real money moved</span>
    </div>
  );
}
