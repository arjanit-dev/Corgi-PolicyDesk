"use client";

// Typeset the server's calculation formulas with KaTeX, e.g.
//   $730.00 × 107 days / 365 = $214.0000 → $214.00
// becomes  $730.00 × (107 days / 365) = $214.0000 ⟶ **$214.00**.
// TeX is built only from numbers parsed out of the formula, never from free text.
// Copying a typeset formula puts the plain-text formula on the clipboard (see installCopyHandler).
import katex from "katex";
import "katex/dist/katex.min.css";
import { useEffect } from "react";

import { cn } from "@/lib/utils";

const money = (s: string) => s.replace("$", "\\$").replace(/,/g, "{,}");

/** `plain` is what lands on the clipboard when the formula is copied (KaTeX markup copies badly). */
export function Tex({ tex, plain, block = false, className }: { tex: string; plain: string; block?: boolean; className?: string }) {
  useEffect(installCopyHandler, []);
  const html = katex.renderToString(tex, { throwOnError: false, displayMode: block, output: "html", strict: "ignore" });
  return (
    <span data-plain={plain} title={plain}
      className={cn("pd-math", block && "block overflow-x-auto py-1", className)} dangerouslySetInnerHTML={{ __html: html }} />
  );
}

let copyHandlerInstalled = false;

/** One document-level copy listener: typeset formulas inside the selection are replaced by their plain text. */
function installCopyHandler() {
  if (copyHandlerInstalled) return;
  copyHandlerInstalled = true;
  document.addEventListener("copy", (event) => {
    const selection = document.getSelection();
    if (!selection || selection.rangeCount === 0 || selection.isCollapsed) return;
    const range = selection.getRangeAt(0);
    const common = range.commonAncestorContainer;
    const inside = (common instanceof Element ? common : common.parentElement)?.closest<HTMLElement>("[data-plain]");
    const fragment = range.cloneContents();
    const formulas = fragment.querySelectorAll<HTMLElement>("[data-plain]");
    if (formulas.length === 0 && !inside) return;
    let text: string;
    if (formulas.length === 0 && inside) {
      text = inside.dataset.plain ?? "";
    } else {
      formulas.forEach((el) => el.replaceWith(document.createTextNode(` ${el.dataset.plain ?? ""} `)));
      fragment.querySelectorAll("p, li, tr, [data-copy-line]").forEach((el) => el.append("\n"));
      fragment.querySelectorAll("[data-copy-sep] > *:not(:last-child)").forEach((el) => el.append(" · "));
      text = (fragment.textContent ?? "").replace(/[ \t]+/g, " ").replace(/ *\n\s*/g, "\n").trim();
    }
    event.clipboardData?.setData("text/plain", text);
    event.preventDefault();
  });
}

const PRORATION = /^(\$[\d,]+\.\d{2}) × (\d+) days \/ (\d+) = (\$[\d,]+\.\d+)(?: → (\$[\d,]+\.\d{2})|, capped at the annual premium (\$[\d,]+\.\d{2}))$/;

/** TeX for "annual × days / basis = exact → rounded", or null when the text is not a proration formula. */
export function prorationTex(formula: string): string | null {
  const m = formula.trim().match(PRORATION);
  if (!m) return null;
  const [, annual, days, basis, exact, rounded, capped] = m;
  const lhs = `${money(annual)} \\times \\dfrac{${days}\\ \\text{days}}{${basis}} = ${money(exact)}`;
  return capped
    ? `${lhs} \\;\\Rightarrow\\; \\boxed{${money(capped)}}\\ \\text{(capped at annual)}`
    : `${lhs} \\;\\longrightarrow\\; \\boxed{${money(rounded)}}`;
}

/** A proration formula from the backend, typeset; falls back to plain monospace text. */
export function ProrationFormula({ formula, label, className }: { formula: string; label?: string; className?: string }) {
  const tex = prorationTex(formula);
  return (
    <div data-copy-line className={cn("flex flex-wrap items-center gap-x-3 gap-y-1", className)}>
      {label && <span className="w-20 shrink-0 text-xs font-medium text-muted-foreground">{label}</span>}
      {tex ? <Tex tex={tex} plain={formula} className="text-[0.95rem] text-foreground" /> : <code className="font-mono text-xs">{formula}</code>}
    </div>
  );
}

/** a − b = c with money values in cents, e.g. the correction adjustment. */
export function DifferenceFormula({ a, b, result, resultLabel }: { a: string; b: string; result: string; resultLabel?: string }) {
  const r = resultLabel ? `\\underbrace{${money(result)}}_{\\text{${resultLabel}}}` : `\\boxed{${money(result)}}`;
  return <Tex tex={`${money(a)} - ${money(b)} = ${r}`} plain={`${a} − ${b} = ${result}`} className="text-[0.95rem] text-foreground" />;
}

/** Cents as TeX money: 37200 -> "\$372.00". */
export function texMoney(cents: number): string {
  const v = Math.abs(cents);
  const whole = Math.floor(v / 100).toLocaleString("en-US").replace(/,/g, "{,}");
  return `${cents < 0 ? "-" : ""}\\$${whole}.${String(v % 100).padStart(2, "0")}`;
}

const centsText = (c: number) =>
  `${c < 0 ? "-" : ""}$${(Math.abs(c) / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** refund = min(credit, refundable payments) */
export function RefundFormula({ credit, capacity, refund }: { credit: number; capacity: number; refund: number }) {
  const tex = "\\text{refund} = \\min\\big(\\underbrace{" + texMoney(credit) + "}_{\\text{credit}},\\ \\underbrace{"
    + texMoney(capacity) + "}_{\\text{refundable payments}}\\big) = \\boxed{" + texMoney(refund) + "}";
  const plain = `refund = min(credit ${centsText(credit)}, refundable payments ${centsText(capacity)}) = ${centsText(refund)}`;
  return <Tex tex={tex} plain={plain} className="text-[0.95rem] text-foreground" />;
}

/** The pricing rule itself. */
export function PremiumRule() {
  return (
    <Tex block tex={"\\text{premium} = \\text{annual premium} \\times \\dfrac{\\text{covered days}}{365}"}
      plain="premium = annual premium × covered days / 365" className="text-foreground" />
  );
}
