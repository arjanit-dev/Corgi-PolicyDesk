"use client";

import { useSearchParams } from "next/navigation";

/**
 * Deep links from notifications: ?tab=payments&focus=payment:<id> (or refund:<id>, ledger:<iso time>).
 * Pages open that tab and the tables highlight (and scroll to) the matching record.
 */
export function useFocusParams() {
  const params = useSearchParams();
  const tab = params.get("tab");
  const raw = params.get("focus");
  const i = raw ? raw.indexOf(":") : -1;
  const focus = raw && i > 0 ? { kind: raw.slice(0, i), value: raw.slice(i + 1) } : null;
  return {
    tab,
    key: `${tab ?? ""}|${raw ?? ""}`,
    paymentId: focus?.kind === "payment" ? focus.value : undefined,
    refundId: focus?.kind === "refund" ? focus.value : undefined,
    ledgerAt: focus?.kind === "ledger" ? focus.value : undefined,
  };
}

/** Scroll the first highlighted element into view once it is rendered. */
export function scrollToFocus(el: HTMLElement | null) {
  if (el) requestAnimationFrame(() => el.scrollIntoView({ behavior: "smooth", block: "center" }));
}
