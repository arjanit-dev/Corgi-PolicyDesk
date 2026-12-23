"use client";

// Top-bar search (⌘K / Ctrl+K). Brokers search policies and customers on the server;
// policyholders search their own policies. Both can jump to any page by name.
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, FileText, Search, Shield, Users } from "lucide-react";
import { useRouter } from "next/navigation";
import { useDeferredValue, useEffect, useRef, useState } from "react";

import { Dialog as DialogPrimitive } from "radix-ui";
import { api } from "@/lib/api";
import { formatCents } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Customer, PolicySummary } from "@/types/api";

type Result = { id: string; group: string; title: string; subtitle?: string; href: string; icon: React.ComponentType<{ className?: string }> };

const PAGES: Record<"broker" | "portal", { label: string; href: string }[]> = {
  broker: [
    { label: "Overview", href: "/broker" }, { label: "Customers", href: "/broker/customers" },
    { label: "Policies", href: "/broker/policies" }, { label: "Issue a new policy", href: "/broker/policies/new" },
    { label: "Transactions", href: "/broker/transactions" }, { label: "Refunds", href: "/broker/refunds" },
    { label: "Activity log", href: "/broker/activity" }, { label: "Account settings", href: "/broker/account" },
  ],
  portal: [
    { label: "Overview", href: "/portal" }, { label: "My policies", href: "/portal/policies" },
    { label: "Payments", href: "/portal/payments" }, { label: "Statements", href: "/portal/statements" },
    { label: "Activity", href: "/portal/activity" }, { label: "Account settings", href: "/portal/account" },
  ],
};

export function SearchMenu({ area }: { area: "broker" | "portal" }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [active, setActive] = useState(0);
  const q = useDeferredValue(text.trim());
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setOpen(true); }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const enc = encodeURIComponent(q);
  const policies = useQuery({
    queryKey: ["search", area, "policies", q],
    queryFn: () => api.get<PolicySummary[]>(area === "broker" ? `broker/policies?q=${enc}` : "portal/policies"),
    enabled: open && (area === "portal" || q.length >= 2),
  });
  const customers = useQuery({
    queryKey: ["search", "broker", "customers", q],
    queryFn: () => api.get<Customer[]>(`broker/customers?q=${enc}`),
    enabled: open && area === "broker" && q.length >= 2,
  });

  const needle = q.toLowerCase();
  const base = area === "broker" ? "/broker" : "/portal";
  const results: Result[] = [];
  if (q.length >= (area === "broker" ? 2 : 1)) {
    for (const p of (policies.data ?? []).filter((p) => area === "broker" ||
      `${p.policy_number} ${p.product_name}`.toLowerCase().includes(needle)).slice(0, 5)) {
      results.push({ id: `p-${p.id}`, group: "Policies", icon: Shield, href: `${base}/policies/${p.id}`, title: p.policy_number,
        subtitle: `${area === "broker" ? `${p.customer_name} · ` : ""}${p.product_name} · ${p.balance_cents > 0 ? `${formatCents(p.balance_cents)} due` : "paid"}` });
    }
    for (const c of (customers.data ?? []).slice(0, 5)) {
      results.push({ id: `c-${c.id}`, group: "Customers", icon: Users, href: `/broker/customers/${c.id}`, title: c.legal_name, subtitle: `${c.contact_name} · ${c.email}` });
    }
  }
  for (const pg of PAGES[area].filter((pg) => !needle || pg.label.toLowerCase().includes(needle)).slice(0, needle ? 4 : 8)) {
    results.push({ id: `pg-${pg.href}`, group: "Pages", icon: FileText, href: pg.href, title: pg.label });
  }
  const loading = (policies.isFetching || customers.isFetching) && q.length >= 2;
  const current = Math.min(active, Math.max(results.length - 1, 0));

  function go(r: Result | undefined) {
    if (!r) return;
    setOpen(false); setText("");
    router.push(r.href);
  }
  function onOpenChange(v: boolean) {
    setOpen(v);
    if (v) { setActive(0); requestAnimationFrame(() => inputRef.current?.focus()); }
  }

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Trigger asChild>
        <button type="button" aria-label="Search (Command K)"
          className="group flex size-9 items-center justify-center gap-2 rounded-full border bg-card text-muted-foreground shadow-xs transition hover:border-foreground/20 hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/40 focus-visible:outline-none md:w-60 md:justify-start md:pr-1.5 md:pl-3">
          <Search className="size-4 shrink-0" />
          <span className="hidden flex-1 truncate text-left text-sm md:inline">Search…</span>
          <kbd className="hidden h-6 items-center gap-0.5 rounded-full border bg-muted/70 px-2 font-sans text-[11px] font-medium text-muted-foreground group-hover:text-foreground md:inline-flex">
            <span className="text-xs">⌘</span>K
          </kbd>
        </button>
      </DialogPrimitive.Trigger>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/20 backdrop-blur-[2px] data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0" />
        <DialogPrimitive.Content aria-describedby={undefined}
          onOpenAutoFocus={(e) => { e.preventDefault(); inputRef.current?.focus(); }}
          className="fixed top-[12vh] left-1/2 z-50 w-[min(36rem,calc(100vw-1.5rem))] -translate-x-1/2 overflow-hidden rounded-2xl bg-popover shadow-2xl ring-1 ring-foreground/10 outline-none data-open:animate-in data-open:fade-in-0 data-open:zoom-in-95 data-closed:animate-out data-closed:fade-out-0">
          <DialogPrimitive.Title className="sr-only">Search</DialogPrimitive.Title>
        <div className="flex items-center gap-3 border-b px-4">
          <Search className="size-5 text-muted-foreground" />
          <input ref={inputRef} autoFocus value={text} placeholder={area === "broker" ? "Search policies, customers or pages" : "Search your policies or pages"}
            aria-label="Search" role="combobox" aria-expanded aria-controls="search-results"
            onChange={(e) => { setText(e.target.value); setActive(0); }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => Math.min(i + 1, results.length - 1)); }
              if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(i - 1, 0)); }
              if (e.key === "Enter") { e.preventDefault(); go(results[current]); }
            }}
            className="h-14 flex-1 bg-transparent text-base outline-none placeholder:text-muted-foreground" />
          {loading && <span className="text-[11px] text-muted-foreground">Searching…</span>}
        </div>
        <ul id="search-results" role="listbox" className="max-h-[min(26rem,60vh)] overflow-y-auto p-2">
          {results.length === 0 && <li className="px-3 py-6 text-center text-sm text-muted-foreground">No matches for “{text}”.</li>}
          {results.map((r, i) => (
            <li key={r.id} role="option" aria-selected={i === current}>
              {(i === 0 || results[i - 1].group !== r.group) && (
                <div className="px-2.5 pt-2 pb-1 text-[10px] font-semibold tracking-widest text-ink-faint uppercase">{r.group}</div>
              )}
              <button type="button" onMouseEnter={() => setActive(i)} onClick={() => go(r)}
                className={cn("flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left", i === current && "bg-accent")}>
                <span className="flex size-7 shrink-0 items-center justify-center rounded-md border bg-card"><r.icon className="size-3.5 text-muted-foreground" /></span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{r.title}</span>
                  {r.subtitle && <span className="block truncate text-xs text-muted-foreground">{r.subtitle}</span>}
                </span>
                {i === current && <ArrowRight className="size-3.5 text-muted-foreground" />}
              </button>
            </li>
          ))}
        </ul>
        <div className="flex items-center gap-3 border-t px-3 py-2 text-[11px] text-muted-foreground">
          <span>↑↓ to move</span><span>↵ to open</span><span>esc to close</span>
        </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
