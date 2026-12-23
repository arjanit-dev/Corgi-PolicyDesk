"use client";

import { Ban, CheckCircle2, CircleDollarSign, FilePlus2, PencilLine, PlusCircle, Undo2, XCircle } from "lucide-react";

import { useTableView } from "@/hooks/use-table-view";
import { formatDate, formatDateTime } from "@/lib/format";
import { EVENT_LABEL } from "@/lib/labels";
import type { TimelineEvent } from "@/types/api";

import { EmptyState } from "./primitives";
import { SortOrderSelect, TablePagination } from "./table-controls";

export const EVENT_ICON: Record<string, React.ComponentType<{ className?: string }>> = {
  policy_issued: FilePlus2,
  coverage_added: PlusCircle,
  coverage_corrected: PencilLine,
  policy_cancelled: Ban,
  payment_succeeded: CircleDollarSign,
  payment_failed: XCircle,
  payment_canceled: XCircle,
  refund_requested: Undo2,
  refund_succeeded: CheckCircle2,
  refund_failed: XCircle,
};

export function Timeline({ events, showPolicy = false }: { events: TimelineEvent[]; showPolicy?: boolean }) {
  const view = useTableView(events, { date: (e) => e.occurred_at });
  if (events.length === 0) return <EmptyState title="No activity yet" />;
  const shown = view.rows;
  return (
    <div>
    <div className="no-print mb-4 flex items-center justify-between gap-3">
      <span className="text-sm text-muted-foreground tabular">{events.length} {events.length === 1 ? "event" : "events"}</span>
      <SortOrderSelect value={view.order} onChange={view.setOrder} className="w-40" />
    </div>
    <ol className="relative space-y-4">
      {shown.map((e, i) => {
        const Icon = EVENT_ICON[e.event_type] ?? PencilLine;
        return (
          <li key={e.id} className="relative flex gap-3">
            {i < shown.length - 1 && <span className="absolute top-7 left-3.5 h-[calc(100%-0.75rem)] w-px bg-border" aria-hidden />}
            <span className="relative z-10 flex size-7 shrink-0 items-center justify-center rounded-full border bg-card">
              <Icon className="size-3.5 text-muted-foreground" />
            </span>
            <div className="min-w-0 flex-1 pb-1">
              <div className="flex flex-wrap items-baseline gap-x-2 text-sm">
                <span className="font-medium text-foreground">{EVENT_LABEL[e.event_type] ?? e.event_type}</span>
                {showPolicy && e.policy_number && <span className="text-xs text-muted-foreground">{e.policy_number}</span>}
              </div>
              <p className="mt-0.5 text-sm text-muted-foreground">{e.summary}</p>
              <div className="mt-1 flex flex-wrap gap-x-3 text-xs text-muted-foreground/80">
                <span>{formatDateTime(e.occurred_at)}</span>
                {e.effective_date && <span>Effective {formatDate(e.effective_date)}</span>}
                <span>{e.actor}</span>
              </div>
            </div>
          </li>
        );
      })}
    </ol>
    <TablePagination view={view} label="events" className="mt-4 px-0 pb-0" />
    </div>
  );
}
