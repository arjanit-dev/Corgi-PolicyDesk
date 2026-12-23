"use client";

import { useSyncExternalStore } from "react";
import { flushSync } from "react-dom";

/**
 * True while the browser prepares a print or "Save as PDF". Tables use it to render every row and
 * every explanation, so a printed statement is complete regardless of the page the user was on.
 *
 * `beforeprint` fires right before the print layout is taken; the update is flushed synchronously so
 * the extra rows exist by then. `matchMedia("print")` covers browsers that skip the events.
 */
let printing = false;
const listeners = new Set<() => void>();

function setPrinting(next: boolean) {
  if (printing === next) return;
  printing = next;
  flushSync(() => listeners.forEach((notify) => notify()));
}

const onBefore = () => setPrinting(true);
const onAfter = () => setPrinting(false);
const onMedia = (e: MediaQueryListEvent) => setPrinting(e.matches);

function subscribe(notify: () => void) {
  listeners.add(notify);
  if (listeners.size === 1) {
    window.addEventListener("beforeprint", onBefore);
    window.addEventListener("afterprint", onAfter);
    window.matchMedia("print").addEventListener("change", onMedia);
  }
  return () => {
    listeners.delete(notify);
    if (listeners.size === 0) {
      window.removeEventListener("beforeprint", onBefore);
      window.removeEventListener("afterprint", onAfter);
      window.matchMedia("print").removeEventListener("change", onMedia);
    }
  };
}

export function usePrinting(): boolean {
  return useSyncExternalStore(subscribe, () => printing, () => false);
}
