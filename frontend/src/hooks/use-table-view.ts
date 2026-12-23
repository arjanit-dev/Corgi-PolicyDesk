"use client";

import { useMemo, useState } from "react";

import { usePrinting } from "./use-printing";

export type SortOrder = "newest" | "oldest";
export const PAGE_SIZES = [10, 25, 50] as const;

export interface TableView<T> {
  rows: T[];
  order: SortOrder;
  setOrder: (order: SortOrder) => void;
  page: number;
  setPage: (page: number) => void;
  pageSize: number;
  setPageSize: (size: number) => void;
  pageCount: number;
  total: number;
  /** 1-based index of the first and last row on the current page (0 when empty). */
  from: number;
  to: number;
}

/**
 * Client-side sorting and pagination for the lists the API returns whole. Lists here are a policy's or
 * the book's history (hundreds of rows at most), so slicing in the browser keeps the API simple and
 * the page instant; server-side cursors would be the next step for a real book of business.
 *
 * Sorting is stable and by timestamp; rows with equal timestamps keep the API's order (which already
 * breaks ties by the ledger sequence), reversed together with the list. When printing, all rows render.
 */
export function useTableView<T>(items: readonly T[], options: {
  /** ISO date or timestamp the list is ordered by. */
  date: (row: T) => string;
  defaultOrder?: SortOrder;
  defaultPageSize?: number;
  /** Open on the page that contains the first matching row (deep links from notifications). */
  focus?: (row: T) => boolean;
}): TableView<T> {
  const { date, defaultOrder = "newest", defaultPageSize = 10, focus } = options;
  const printing = usePrinting();
  const [order, setOrderState] = useState<SortOrder>(defaultOrder);
  const [pageSize, setPageSizeState] = useState(defaultPageSize);

  const sorted = useMemo(() => {
    const indexed = items.map((row, i) => ({ row, i, t: Date.parse(date(row)) || 0 }));
    indexed.sort((a, b) => (a.t - b.t) || (a.i - b.i));
    if (order === "newest") indexed.reverse();
    return indexed.map((x) => x.row);
    // `date` is a pure accessor; callers pass inline lambdas, so it is deliberately not a dependency.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, order]);

  const [requestedPage, setRequestedPage] = useState(() => {
    if (!focus) return 1;
    const index = sorted.findIndex(focus);
    return index < 0 ? 1 : Math.floor(index / pageSize) + 1;
  });

  const total = sorted.length;
  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  // Clamp instead of resetting in an effect: a filter that shrinks the list never leaves an empty page.
  const page = Math.min(Math.max(1, requestedPage), pageCount);
  const start = (page - 1) * pageSize;
  // A printed statement must be complete: while printing, every row is rendered.
  const rows = printing ? sorted : sorted.slice(start, start + pageSize);

  return {
    rows,
    order,
    setOrder: (next) => { setOrderState(next); setRequestedPage(1); },
    page,
    setPage: setRequestedPage,
    pageSize,
    setPageSize: (size) => { setPageSizeState(size); setRequestedPage(1); },
    pageCount,
    total,
    from: total === 0 ? 0 : start + 1,
    to: start + rows.length,
  };
}
