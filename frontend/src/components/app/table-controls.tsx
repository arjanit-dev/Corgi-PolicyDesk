"use client";

import { ArrowDownWideNarrow, ArrowUpNarrowWide, ChevronLeft, ChevronRight } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { PAGE_SIZES, type SortOrder, type TableView } from "@/hooks/use-table-view";
import { cn } from "@/lib/utils";

/** "Newest first / Oldest first" switch for a date-ordered list. */
export function SortOrderSelect({ value, onChange, size = "sm", className }: {
  value: SortOrder; onChange: (order: SortOrder) => void; size?: "sm" | "default"; className?: string;
}) {
  return (
    <Select value={value} onValueChange={(v) => onChange(v as SortOrder)}>
      <SelectTrigger size={size} className={cn("w-full sm:w-40", className)} aria-label="Sort order">
        <SelectValue />
      </SelectTrigger>
      <SelectContent align="end">
        <SelectItem value="newest"><ArrowDownWideNarrow className="text-muted-foreground" /> Newest first</SelectItem>
        <SelectItem value="oldest"><ArrowUpNarrowWide className="text-muted-foreground" /> Oldest first</SelectItem>
      </SelectContent>
    </Select>
  );
}

/** A toolbar row above a table: optional filters on the left, the sort order on the right. */
export function TableToolbar({ view, children, className }: {
  view: Pick<TableView<unknown>, "order" | "setOrder">; children?: React.ReactNode; className?: string;
}) {
  return (
    <div className={cn("no-print flex flex-col gap-2 border-b px-4 py-3 sm:flex-row sm:items-center", className)}>
      <div className="flex min-w-0 flex-1 flex-col gap-2 sm:flex-row sm:items-center">{children}</div>
      <SortOrderSelect value={view.order} onChange={view.setOrder} className="sm:ml-auto" />
    </div>
  );
}

/**
 * Footer with the visible range, rows per page and previous / next. Renders nothing for lists that
 * fit on one page at the smallest page size, so short histories stay uncluttered.
 */
export function TablePagination({ view, label = "rows", className }: {
  view: TableView<unknown>; label?: string; className?: string;
}) {
  if (view.total <= PAGE_SIZES[0]) return null;
  return (
    <nav aria-label="Pagination"
      className={cn("no-print flex flex-col gap-2 border-t px-4 py-2.5 text-sm sm:flex-row sm:items-center sm:justify-between", className)}>
      <p className="text-muted-foreground tabular" aria-live="polite">
        Showing <span className="font-medium text-foreground">{view.from}–{view.to}</span> of{" "}
        <span className="font-medium text-foreground">{view.total}</span> {label}
      </p>
      <div className="flex items-center justify-between gap-3 sm:justify-end">
        <div className="flex items-center gap-2 text-muted-foreground">
          <span className="hidden sm:inline">Rows per page</span>
          <Select value={String(view.pageSize)} onValueChange={(v) => view.setPageSize(Number(v))}>
            <SelectTrigger size="sm" className="w-18" aria-label="Rows per page"><SelectValue /></SelectTrigger>
            <SelectContent align="end">
              {PAGE_SIZES.map((n) => <SelectItem key={n} value={String(n)}>{n}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="mr-1 text-muted-foreground tabular">Page {view.page} of {view.pageCount}</span>
          <Button variant="outline" size="icon-sm" aria-label="Previous page" disabled={view.page <= 1}
            onClick={() => view.setPage(view.page - 1)}><ChevronLeft /></Button>
          <Button variant="outline" size="icon-sm" aria-label="Next page" disabled={view.page >= view.pageCount}
            onClick={() => view.setPage(view.page + 1)}><ChevronRight /></Button>
        </div>
      </div>
    </nav>
  );
}
