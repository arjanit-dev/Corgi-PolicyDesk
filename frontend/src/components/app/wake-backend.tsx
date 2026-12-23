"use client";

import { useEffect } from "react";

/** Fires one background /api/wake per browser tab (see that route). Renders nothing. */
export function WakeBackend() {
  useEffect(() => {
    if (sessionStorage.getItem("pd-woken")) return;
    sessionStorage.setItem("pd-woken", "1");
    fetch("/api/wake", { cache: "no-store" }).catch(() => sessionStorage.removeItem("pd-woken"));
  }, []);
  return null;
}
