"use client";

// Bell in the top bar. Items are real policy events from the backend (issued, coverage added or
// corrected, payments, refunds, cancellations), scoped to what the signed-in user may see.
// "Unread" = newer than the last time this user opened the list, remembered in this browser.
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bell, CheckCheck, PencilLine } from "lucide-react";
import Link from "next/link";
import { useState, useSyncExternalStore } from "react";

import { EVENT_ICON } from "@/components/app/timeline";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { useMe } from "@/hooks/use-me";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { EVENT_LABEL } from "@/lib/labels";
import { cn } from "@/lib/utils";
import type { TimelineEvent } from "@/types/api";

const TONE: Record<string, string> = {
  payment_succeeded: "bg-success/10 text-success",
  refund_succeeded: "bg-success/10 text-success",
  payment_failed: "bg-destructive/10 text-destructive",
  refund_failed: "bg-destructive/10 text-destructive",
  coverage_corrected: "bg-brand-soft text-brand",
  policy_cancelled: "bg-muted text-muted-foreground",
};

const storageKey = (userId: string) => `pd_notifications_seen:${userId}`;
const listeners = new Set<() => void>();
function subscribe(cb: () => void) {
  listeners.add(cb);
  window.addEventListener("storage", cb);
  return () => { listeners.delete(cb); window.removeEventListener("storage", cb); };
}
function markSeen(userId: string) {
  localStorage.setItem(storageKey(userId), new Date().toISOString());
  listeners.forEach((l) => l());
}

export function NotificationsMenu({ area }: { area: "broker" | "portal" }) {
  const { data: me } = useMe();
  const [open, setOpen] = useState(false);
  // Snapshot of "last seen" taken when the list was opened, so items stay highlighted while it is open.
  const [highlightSince, setHighlightSince] = useState<string | null>(null);
  const seen = useSyncExternalStore(
    subscribe,
    () => (me ? localStorage.getItem(storageKey(me.id)) : null),
    () => null,
  );
  const q = useQuery({
    queryKey: ["notifications", me?.id],
    queryFn: () => api.get<TimelineEvent[]>("auth/notifications"),
    enabled: !!me,
    refetchInterval: 30_000,
  });
  const items = q.data ?? [];
  const isNew = (e: TimelineEvent, since: string | null) => !since || e.occurred_at > since;
  const unread = items.filter((e) => isNew(e, seen)).length;
  const freshCount = items.filter((e) => isNew(e, highlightSince)).length;
  const base = area === "broker" ? "/broker" : "/portal";

  function onOpenChange(v: boolean) {
    setOpen(v);
    if (v && me) { setHighlightSince(seen); markSeen(me.id); }
  }

  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <PopoverTrigger asChild>
        <button type="button" aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
          className="relative flex size-9 items-center justify-center rounded-full border bg-card text-muted-foreground transition hover:text-foreground">
          <Bell className="size-4" />
          {unread > 0 && (
            <span className="absolute -top-1 -right-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-brand px-1 text-[10px] font-semibold text-white tabular">
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[min(24rem,calc(100vw-1.5rem))] p-0">
        <div className="flex items-center justify-between border-b px-4 py-3">
          <div className="text-sm font-semibold">Notifications</div>
          {items.length > 0 && (freshCount > 0
            ? <span className="rounded-full bg-brand-soft px-2 py-0.5 text-xs font-medium text-brand">{freshCount} new</span>
            : <span className="flex items-center gap-1 text-xs text-muted-foreground"><CheckCheck className="size-3.5" /> All caught up</span>)}
        </div>
        <div className="max-h-[26rem] overflow-y-auto">
          {q.isPending ? (
            <p className="px-4 py-8 text-center text-sm text-muted-foreground">Loading…</p>
          ) : q.isError ? (
            <p className="px-4 py-8 text-center text-sm text-muted-foreground">
              Couldn&apos;t load notifications. <button type="button" className="font-medium text-foreground underline" onClick={() => q.refetch()}>Try again</button>
            </p>
          ) : items.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-muted-foreground">No notifications yet.</p>
          ) : (
            <ul className="divide-y">
              {items.map((e) => {
                const Icon = EVENT_ICON[e.event_type] ?? PencilLine;
                const fresh = isNew(e, highlightSince);
                return (
                  <li key={e.id}>
                    <Link href={`${base}/policies/${e.policy_id}${e.target ? `?tab=${e.target.tab}&focus=${encodeURIComponent(e.target.focus)}` : ""}`} onClick={() => setOpen(false)}
                      className={cn("flex gap-3 px-4 py-3 transition hover:bg-accent", fresh && "bg-brand-soft/40")}>
                      <span className={cn("mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full", TONE[e.event_type] ?? "bg-accent text-foreground")}>
                        <Icon className="size-4" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex items-baseline justify-between gap-2">
                          <span className="truncate text-sm font-medium">{EVENT_LABEL[e.event_type] ?? e.event_type}</span>
                          <span className="shrink-0 text-[11px] text-muted-foreground">{timeAgo(e.occurred_at)}</span>
                        </span>
                        <span className="mt-0.5 line-clamp-2 block text-xs text-muted-foreground">
                          {area === "broker" ? e.summary : e.customer_summary}
                        </span>
                        <span className="mt-1 block text-[11px] text-ink-faint">
                          {e.policy_number}{e.customer_name ? ` · ${e.customer_name}` : ""}
                        </span>
                      </span>
                      {fresh && <span aria-label="New" className="mt-2 size-2 shrink-0 rounded-full bg-brand" />}
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
        <Link href={`${base}/activity`} onClick={() => setOpen(false)}
          className="flex items-center justify-center gap-1 border-t px-4 py-2.5 text-xs font-medium text-foreground hover:bg-accent">
          View all activity <ArrowRight className="size-3" />
        </Link>
      </PopoverContent>
    </Popover>
  );
}
