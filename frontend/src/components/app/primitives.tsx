"use client";

import { AlertTriangle, Info, Inbox, RotateCw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { formatCents } from "@/lib/format";
import { ENTRY_LABEL, ENTRY_LABEL_CUSTOMER, PROVIDER_LABEL } from "@/lib/labels";
import type { DisplayStatus, EntryType, PaymentStatus, Provider, RefundStatus } from "@/types/api";

export function PageHeader({ title, description, actions, eyebrow }: {
  title: React.ReactNode; description?: React.ReactNode; actions?: React.ReactNode; eyebrow?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-3 pb-6 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        {eyebrow && <div className="mb-1.5 text-[11px] font-semibold tracking-widest text-ink-faint uppercase">{eyebrow}</div>}
        <h1 className="text-3xl font-semibold tracking-tight text-foreground">{title}</h1>
        {description && <p className="mt-1.5 max-w-2xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="no-print flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Panel({ title, description, actions, children, className, bodyClassName }: {
  title?: React.ReactNode; description?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode;
  className?: string; bodyClassName?: string;
}) {
  return (
    <section className={cn("overflow-hidden rounded-2xl border bg-card", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-4 border-b px-6 py-4">
          <div className="min-w-0">
            <h2 className="text-sm font-semibold text-foreground">{title}</h2>
            {description && <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>}
          </div>
          {actions && <div className="no-print flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={cn("p-6", bodyClassName)}>{children}</div>
    </section>
  );
}

export function Money({ cents, signed, className, tone }: {
  cents: number; signed?: boolean; className?: string; tone?: "auto" | "none";
}) {
  const color = tone === "auto" ? (cents < 0 ? "text-success" : cents > 0 ? "text-foreground" : "text-muted-foreground") : "";
  return <span className={cn("tabular whitespace-nowrap", color, className)}>{formatCents(cents, { signed })}</span>;
}

export function Stat({ label, value, hint, definition, emphasis }: {
  label: string; value: React.ReactNode; hint?: React.ReactNode; definition?: string; emphasis?: boolean;
}) {
  return (
    <div className={cn(
      "relative overflow-hidden rounded-2xl border bg-card px-5 py-4",
      emphasis && "border-brand/30",
    )}>
      {emphasis && <span aria-hidden className="absolute top-4 right-4 size-2 rounded-full bg-brand" />}
      <div className="flex items-center gap-1 text-xs font-medium text-muted-foreground">
        {label}
        {definition && (
          <Tooltip>
            <TooltipTrigger asChild>
              <button type="button" className="no-print rounded text-muted-foreground/70 hover:text-foreground" aria-label={`How ${label} is calculated`}>
                <Info className="size-3.5" />
              </button>
            </TooltipTrigger>
            <TooltipContent className="max-w-64 text-xs">{definition}</TooltipContent>
          </Tooltip>
        )}
      </div>
      <div className="mt-2 text-2xl leading-none font-bold tracking-tight tabular text-foreground">{value}</div>
      {hint && <div className="mt-1.5 text-xs text-muted-foreground">{hint}</div>}
    </div>
  );
}

const tones = {
  green: "bg-success-soft text-success border-success/15",
  orange: "bg-warning-soft text-warning border-warning/20",
  red: "bg-destructive/8 text-destructive border-destructive/15",
  blue: "bg-info-soft text-info border-info/15",
  gray: "bg-muted text-muted-foreground border-border",
  navy: "bg-primary/6 text-primary border-primary/10",
  brand: "bg-brand-soft text-[#b4501c] border-brand/20",
} as const;

export function Pill({ tone, children, className }: { tone: keyof typeof tones; children: React.ReactNode; className?: string }) {
  return (
    <Badge variant="outline" className={cn("h-5 rounded-full border font-medium", tones[tone], className)}>
      {children}
    </Badge>
  );
}

export function PolicyStatusBadge({ status }: { status: DisplayStatus }) {
  const map: Record<DisplayStatus, [keyof typeof tones, string]> = {
    active: ["green", "Active"], cancelled: ["gray", "Cancelled"], upcoming: ["blue", "Upcoming"], expired: ["gray", "Expired"],
  };
  const [tone, label] = map[status];
  return <Pill tone={tone}>{label}</Pill>;
}

export function PaymentStatusBadge({ status }: { status: PaymentStatus | RefundStatus }) {
  const map: Record<string, [keyof typeof tones, string]> = {
    pending: ["orange", "Pending"], succeeded: ["green", "Succeeded"], failed: ["red", "Failed"], canceled: ["gray", "Cancelled"],
  };
  const [tone, label] = map[status];
  return <Pill tone={tone}>{label}</Pill>;
}

export function EntryTypeBadge({ type, audience = "broker" }: { type: EntryType; audience?: "broker" | "customer" }) {
  const tone: Record<EntryType, keyof typeof tones> = {
    charge: "navy", debit_adjustment: "brand", credit_adjustment: "blue", cancellation_credit: "blue",
    payment: "green", refund: "orange",
  };
  return <Pill tone={tone[type]}>{(audience === "customer" ? ENTRY_LABEL_CUSTOMER : ENTRY_LABEL)[type]}</Pill>;
}

export function ProviderBadge({ provider }: { provider: Provider }) {
  return (
    <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
      {PROVIDER_LABEL[provider]}
      {provider === "simulated" && <Pill tone="gray" className="h-4 px-1.5 text-[10px]">no real money</Pill>}
    </span>
  );
}

export function EmptyState({ title, description, action, icon: Icon = Inbox }: {
  title: string; description?: string; action?: React.ReactNode; icon?: React.ComponentType<{ className?: string }>;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-10 text-center">
      <div className="rounded-full bg-muted p-2.5"><Icon className="size-5 text-muted-foreground" /></div>
      <div className="text-sm font-medium text-foreground">{title}</div>
      {description && <p className="max-w-sm text-sm text-muted-foreground">{description}</p>}
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof Error ? error.message : "Something went wrong.";
  return (
    <div role="alert" className="flex flex-col items-center justify-center gap-2 rounded-lg border border-destructive/20 bg-destructive/5 px-6 py-8 text-center">
      <AlertTriangle className="size-5 text-destructive" />
      <div className="text-sm font-medium text-foreground">Could not load this data</div>
      <p className="max-w-md text-sm text-muted-foreground">{message}</p>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}><RotateCw /> Try again</Button>
      )}
    </div>
  );
}

export function TableSkeleton({ rows = 5, cols = 5 }: { rows?: number; cols?: number }) {
  return (
    <div className="space-y-2" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, r) => (
        <div key={r} className="flex gap-4">
          {Array.from({ length: cols }).map((__, c) => (
            <Skeleton key={c} className={cn("h-5", c === 0 ? "w-1/4" : "flex-1")} />
          ))}
        </div>
      ))}
    </div>
  );
}

export function PageSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading">
      <div className="space-y-2"><Skeleton className="h-7 w-64" /><Skeleton className="h-4 w-96" /></div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-20" />)}
      </div>
      <Skeleton className="h-64" />
    </div>
  );
}

export function DefinitionList({ items }: { items: [string, React.ReactNode][] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
      {items.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-xs text-muted-foreground">{k}</dt>
          <dd className="mt-0.5 truncate font-medium text-foreground">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Corgi-orange hero card used at the top of both dashboards. */
export function BrandHero({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("relative overflow-hidden rounded-2xl bg-[linear-gradient(120deg,#ff5c00_0%,#ff7426_55%,#ff9550_100%)] px-5 py-6 text-white shadow-xl shadow-[#ff5c00]/25 sm:px-8 sm:py-7", className)}>
      <div aria-hidden className="pointer-events-none absolute -top-24 right-0 size-80 rounded-full bg-white/20 blur-3xl" />
      <div aria-hidden className="pointer-events-none absolute -bottom-32 left-1/4 size-72 rounded-full bg-[#e64a00]/40 blur-3xl" />
      <div className="relative">{children}</div>
    </div>
  );
}
