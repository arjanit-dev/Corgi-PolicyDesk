"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowDownLeft, ArrowUpRight, ChevronDown } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { EmptyState, ErrorState, Money, PageHeader, Panel, Pill, ProviderBadge, Stat, TableSkeleton } from "@/components/app/primitives";
import { DatePicker } from "@/components/app/date-picker";
import { SortOrderSelect, TablePagination } from "@/components/app/table-controls";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useTableView } from "@/hooks/use-table-view";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { IntegrationEvent, IntegrationLog } from "@/types/api";

const STATUS_TONE: Record<IntegrationEvent["status"], "green" | "red" | "orange" | "gray" | "blue"> = {
  succeeded: "green", failed: "red", pending: "orange", ignored: "gray", duplicate: "blue",
};

const OPERATION_LABEL: Record<string, string> = {
  "checkout.create": "Create checkout",
  "checkout.retrieve": "Verify checkout",
  "checkout.cancel": "Cancel checkout",
  "order.capture": "Capture order",
  "refund.create": "Create refund",
  "reconcile.payment_lookup": "Reconcile payment",
  "reconcile.refund_lookup": "Reconcile refund",
  "webhook.rejected": "Webhook rejected (signature)",
};

function operationLabel(op: string) {
  return OPERATION_LABEL[op] ?? (op.startsWith("webhook.") ? `Webhook · ${op.slice(8)}` : op);
}

export default function IntegrationLogPage() {
  const [provider, setProvider] = useState("all");
  const [status, setStatus] = useState("all");
  const [search, setSearch] = useState({ operation: "", policy: "", customer: "", reference: "" });
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const filters = useDeferredValue({ provider, status, ...search, from, to });
  const params = new URLSearchParams();
  if (filters.provider !== "all") params.set("provider", filters.provider);
  if (filters.status !== "all") params.set("status", filters.status);
  for (const k of ["operation", "policy", "customer", "reference"] as const) if (filters[k].trim()) params.set(k, filters[k].trim());
  if (filters.from) params.set("date_from", filters.from);
  if (filters.to) params.set("date_to", filters.to);
  const qs = params.toString();

  const q = useQuery({
    queryKey: ["broker", "integration-log", qs],
    queryFn: () => api.get<IntegrationLog>(`broker/integration-log${qs ? `?${qs}` : ""}`),
    placeholderData: (prev) => prev,
  });
  const view = useTableView(q.data?.items ?? [], { date: (e) => e.occurred_at, defaultPageSize: 25 });
  const s = q.data?.summary;
  const clear = () => { setProvider("all"); setStatus("all"); setSearch({ operation: "", policy: "", customer: "", reference: "" }); setFrom(""); setTo(""); };

  return (
    <>
      <PageHeader title="Integration log"
        description="Every call PolicyDesk made to Stripe and PayPal, and every webhook they sent back. The Activity Log shows what people did; this shows what happened with the providers. Secrets, card data and raw payloads are never stored here." />
      {s && (
        <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Stat label="Operations" value={s.total} hint="matching the filters" />
          <Stat label="Succeeded" value={s.succeeded} />
          <Stat label="Failed" value={s.failed} emphasis={s.failed > 0} />
          <Stat label="Pending" value={s.pending} hint="provider still processing" />
          <Stat label="Last successful provider call" value={<span className="text-base">{s.last_successful_provider_interaction ? formatDateTime(s.last_successful_provider_interaction) : "—"}</span>}
            definition="Most recent succeeded call or webhook with Stripe or PayPal (simulated payments excluded)." />
        </div>
      )}
      <Panel bodyClassName="p-0">
        <div className="grid gap-2 border-b p-3 sm:grid-cols-2 lg:grid-cols-4">
          <Select value={provider} onValueChange={setProvider}>
            <SelectTrigger aria-label="Provider"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All providers</SelectItem><SelectItem value="stripe">Stripe</SelectItem>
              <SelectItem value="paypal">PayPal</SelectItem><SelectItem value="simulated">Simulated</SelectItem>
            </SelectContent>
          </Select>
          <Select value={status} onValueChange={setStatus}>
            <SelectTrigger aria-label="Status"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All statuses</SelectItem>
              {(["succeeded", "failed", "pending", "duplicate", "ignored"] as const).map((v) => <SelectItem key={v} value={v} className="capitalize">{v}</SelectItem>)}
            </SelectContent>
          </Select>
          <Input aria-label="Operation" placeholder="Operation (e.g. refund, webhook)" value={search.operation} onChange={(e) => setSearch({ ...search, operation: e.target.value })} />
          <Input aria-label="External reference" placeholder="Reference (cs_…, pi_…, capture ID, event ID)" value={search.reference} onChange={(e) => setSearch({ ...search, reference: e.target.value })} />
          <Input aria-label="Policy number" placeholder="Policy number" value={search.policy} onChange={(e) => setSearch({ ...search, policy: e.target.value })} />
          <Input aria-label="Customer" placeholder="Customer" value={search.customer} onChange={(e) => setSearch({ ...search, customer: e.target.value })} />
          <div className="flex items-center gap-2"><Label htmlFor="il-from" className="w-10 shrink-0 text-xs text-muted-foreground">From</Label><DatePicker id="il-from" value={from} onChange={setFrom} placeholder="Any date" className="flex-1" /></div>
          <div className="flex items-center gap-2"><Label htmlFor="il-to" className="w-10 shrink-0 text-xs text-muted-foreground">To</Label><DatePicker id="il-to" value={to} onChange={setTo} placeholder="Any date" className="flex-1" /></div>
        </div>
        <div className="flex items-center justify-between gap-2 border-b px-3 py-2">
          <Button variant="ghost" size="sm" onClick={clear}>Clear filters</Button>
          <SortOrderSelect value={view.order} onChange={view.setOrder} />
        </div>
        {q.isPending ? <div className="p-4"><TableSkeleton /></div> : q.isError ? <div className="p-4"><ErrorState error={q.error} onRetry={() => q.refetch()} /></div>
          : q.data.items.length === 0 ? <EmptyState title="No provider interactions" description="Start a Stripe or PayPal payment to see the calls appear here." /> : (
          <>
            <ul className="divide-y" data-testid="integration-log">{view.rows.map((e) => <EventRow key={e.id} e={e} />)}</ul>
            <TablePagination view={view} label="events" />
          </>
        )}
      </Panel>
    </>
  );
}

function EventRow({ e }: { e: IntegrationEvent }) {
  const [open, setOpen] = useState(false);
  const Dir = e.direction === "outbound" ? ArrowUpRight : ArrowDownLeft;
  return (
    <li>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
        className="flex w-full flex-col gap-1.5 px-4 py-3 text-left text-sm transition hover:bg-secondary/40 sm:flex-row sm:items-center sm:gap-4">
        <time className="w-40 shrink-0 text-xs text-muted-foreground tabular" dateTime={e.occurred_at}>{formatDateTime(e.occurred_at)}</time>
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          <ProviderBadge provider={e.provider} />
          <Dir className="size-3.5 text-muted-foreground" aria-label={e.direction} />
          <span className="font-medium text-foreground">{operationLabel(e.operation)}</span>
          {e.is_simulated && <Pill tone="blue">Simulated</Pill>}
          {e.reconstructed && <Pill tone="gray">Reconstructed</Pill>}
          {e.policy_number && <span className="text-xs text-muted-foreground">{e.policy_number} · {e.customer_name}</span>}
        </div>
        <div className="flex shrink-0 items-center gap-3">
          {e.amount_cents !== null && <Money cents={e.amount_cents} className="tabular" />}
          <Pill tone={STATUS_TONE[e.status]} className="capitalize">{e.status}</Pill>
          <ChevronDown className={`size-4 text-muted-foreground transition ${open ? "rotate-180" : ""}`} aria-hidden />
        </div>
      </button>
      {open && (
        <dl className="grid gap-x-6 gap-y-1.5 bg-secondary/30 px-4 py-3 text-xs sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Direction" value={e.direction === "outbound" ? "PolicyDesk → provider" : "Provider → PolicyDesk"} />
          <Field label="Provider result" value={e.result} />
          <Field label="External reference" value={e.external_reference} mono />
          <Field label="Event ID" value={e.external_event_id} mono />
          <Field label="Correlation ID" value={e.correlation_id} mono />
          <Field label="Attempt" value={String(e.attempt)} />
          <Field label="Duration" value={e.duration_ms !== null ? `${e.duration_ms} ms` : null} />
          <Field label="Payment ID" value={e.payment_id} mono />
          <Field label="Refund ID" value={e.refund_id} mono />
          {e.policy_id && <div><dt className="text-muted-foreground">Policy</dt><dd><Link className="font-medium hover:underline" href={`/broker/policies/${e.policy_id}?tab=payments`}>{e.policy_number}</Link></dd></div>}
          {e.error && <div className="sm:col-span-2 lg:col-span-3"><dt className="text-muted-foreground">Error (sanitized)</dt><dd className="text-destructive">{e.error}</dd></div>}
          {e.reconstructed && <p className="text-muted-foreground sm:col-span-2 lg:col-span-3">Rebuilt from the stored payment, refund or webhook record when this log was introduced; timing details were not captured.</p>}
        </dl>
      )}
    </li>
  );
}

function Field({ label, value, mono }: { label: string; value: string | null; mono?: boolean }) {
  return (
    <div className="min-w-0">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className={`truncate text-foreground ${mono ? "font-mono" : ""}`} title={value ?? ""}>{value ?? "—"}</dd>
    </div>
  );
}
