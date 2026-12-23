"use client";

// Calendar date field: type a date ("Sep 16, 2026", "2026-09-16" or "09/16/2026") or pick it
// from the calendar. Values in and out are ISO calendar dates ("2026-09-16"), never Date objects
// with a time zone, so a date never shifts by a day.
import { CalendarDays } from "lucide-react";
import { useState } from "react";
import { DayPicker } from "react-day-picker";
import "react-day-picker/style.css";

import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
const pad = (n: number) => String(n).padStart(2, "0");

function toIso(y: number, m: number, d: number): string | null {
  const dt = new Date(Date.UTC(y, m - 1, d));
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== m - 1 || dt.getUTCDate() !== d) return null;
  return `${y}-${pad(m)}-${pad(d)}`;
}

/** Only complete, unambiguous dates are accepted, so half-typed input never commits a wrong date. */
export function parseDate(text: string): string | null {
  const t = text.trim();
  let m = t.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (m) return toIso(+m[1], +m[2], +m[3]);
  m = t.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
  if (m) return toIso(+m[3], +m[1], +m[2]);
  m = t.match(/^([A-Za-z]{3,9})\.? (\d{1,2}),? (\d{4})$/);
  if (m) {
    const month = MONTHS.indexOf(m[1].slice(0, 3).toLowerCase());
    if (month >= 0) return toIso(+m[3], month + 1, +m[2]);
  }
  return null;
}

const isoToLocal = (iso: string) => { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); };
const localToIso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

export function DatePicker({ id, value, onChange, min, max, invalid, className, placeholder = "Sep 16, 2026", ...rest }: {
  id: string; value: string; onChange: (iso: string) => void; min?: string; max?: string; invalid?: boolean;
  className?: string; placeholder?: string; "data-testid"?: string;
}) {
  const [open, setOpen] = useState(false);
  const [focused, setFocused] = useState(false);
  const [text, setText] = useState("");
  const shown = focused ? text : value ? formatDate(value) : "";
  const outOfRange = !!value && ((!!min && value < min) || (!!max && value > max));

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <div className={cn("relative", className)}>
        <input
          id={id}
          data-testid={rest["data-testid"]}
          inputMode="numeric"
          autoComplete="off"
          placeholder={placeholder}
          value={shown}
          aria-invalid={invalid || outOfRange || undefined}
          onFocus={() => { setFocused(true); setText(value ? formatDate(value) : ""); }}
          onBlur={() => { setFocused(false); }}
          onChange={(e) => { setText(e.target.value); const iso = parseDate(e.target.value); if (iso) onChange(iso); }}
          onKeyDown={(e) => { if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); } }}
          className="h-9 w-full rounded-lg border border-input bg-card pr-10 pl-3 text-sm tabular shadow-xs transition outline-none placeholder:text-muted-foreground hover:border-foreground/25 focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/30 aria-invalid:border-destructive aria-invalid:ring-3 aria-invalid:ring-destructive/15"
        />
        <PopoverTrigger asChild>
          <button type="button" aria-label="Open calendar"
            className="absolute top-1/2 right-1.5 flex size-7 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground transition hover:bg-accent hover:text-foreground">
            <CalendarDays className="size-4" />
          </button>
        </PopoverTrigger>
      </div>
      <PopoverContent align="start" className="w-auto rounded-xl p-3">
        <DayPicker
          mode="single"
          captionLayout="dropdown"
          weekStartsOn={0}
          selected={value ? isoToLocal(value) : undefined}
          defaultMonth={value ? isoToLocal(value) : min ? isoToLocal(min) : undefined}
          startMonth={new Date(2020, 0)}
          endMonth={new Date(2035, 11)}
          disabled={[...(min ? [{ before: isoToLocal(min) }] : []), ...(max ? [{ after: isoToLocal(max) }] : [])]}
          onSelect={(d) => { if (d) { onChange(localToIso(d)); setOpen(false); } }}
          className="pd-calendar"
        />
        {(min || max) && (
          <p className="mt-2 border-t pt-2 text-[11px] text-muted-foreground">
            {min && max ? `Between ${formatDate(min)} and ${formatDate(max)}` : min ? `From ${formatDate(min)}` : `Until ${formatDate(max)}`}
          </p>
        )}
      </PopoverContent>
    </Popover>
  );
}
