"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { Money, PageHeader, PageSkeleton, Panel } from "@/components/app/primitives";
import { DatePicker } from "@/components/app/date-picker";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, newIdempotencyKey } from "@/lib/api";
import { centsToInput, daysBetween, formatCents, formatDate, lastCoveredDay, parseDollarsToCents, todayIso } from "@/lib/format";
import { previewPremiumCents } from "@/lib/premium";
import type { Customer, PolicyDetail, Product } from "@/types/api";

function addYear(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return `${y + 1}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

type Line = { enabled: boolean; limit: string; annual: string };

function NewPolicyForm() {
  const router = useRouter();
  const params = useSearchParams();
  const customers = useQuery({ queryKey: ["broker", "customers", "", "all"], queryFn: () => api.get<Customer[]>("broker/customers") });
  const products = useQuery({ queryKey: ["broker", "products"], queryFn: () => api.get<Product[]>("broker/products") });
  const [customerId, setCustomerId] = useState(params.get("customer") ?? "");
  const [productCode, setProductCode] = useState("BOP");
  const [start, setStart] = useState(todayIso());
  const [end, setEnd] = useState(addYear(todayIso()));
  const [lines, setLines] = useState<Record<string, Line>>({});
  const idem = useRef(newIdempotencyKey());

  const product = products.data?.find((p) => p.code === productCode);
  const options = product?.coverage_options ?? [];
  const line = (code: string): Line => {
    const opt = options.find((o) => o.code === code)!;
    return lines[code] ?? { enabled: opt.kind === "base", limit: centsToInput(opt.default_limit_cents), annual: centsToInput(opt.default_annual_premium_cents) };
  };
  const days = start && end ? daysBetween(start, end) : 0;
  const dateError = days < 1 ? "End date must be after start date" : days > 366 ? "Term cannot exceed one year" : null;

  const selected = useMemo(() => options.filter((o) => line(o.code).enabled), [options, lines]); // eslint-disable-line react-hooks/exhaustive-deps
  const total = selected.reduce((s, o) => s + previewPremiumCents(parseDollarsToCents(line(o.code).annual) ?? 0, days), 0);
  const invalid = selected.some((o) => (parseDollarsToCents(line(o.code).annual) ?? 0) < 10_000 || !parseDollarsToCents(line(o.code).limit));

  const issue = useMutation({
    mutationFn: () => {
      const toInput = (code: string) => ({
        code, limit_cents: parseDollarsToCents(line(code).limit), annual_premium_cents: parseDollarsToCents(line(code).annual),
      });
      const base = options.find((o) => o.kind === "base")!;
      return api.post<PolicyDetail>("broker/policies", {
        customer_id: customerId, product_code: productCode, start_date: start, end_date: end,
        base_coverage: toInput(base.code),
        additional_coverages: selected.filter((o) => o.kind === "additional").map((o) => toInput(o.code)),
      }, idem.current);
    },
    onSuccess: (p) => { toast.success(`Policy ${p.policy_number} issued`); router.push(`/broker/policies/${p.id}`); },
    onError: (e) => toast.error(e.message),
  });

  if (customers.isPending || products.isPending) return <PageSkeleton />;
  const set = (code: string, patch: Partial<Line>) => { idem.current = newIdempotencyKey(); setLines((l) => ({ ...l, [code]: { ...line(code), ...patch } })); };

  return (
    <>
      <PageHeader eyebrow={<Link href="/broker/policies" className="hover:underline">Policies</Link>} title="Issue a policy"
        description="The initial premium is charged to the ledger when the policy is issued." />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Panel title="Insured and product">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="customer">Customer</Label>
                <Select value={customerId} onValueChange={(v) => { idem.current = newIdempotencyKey(); setCustomerId(v); }}>
                  <SelectTrigger id="customer" className="w-full"><SelectValue placeholder="Select a customer" /></SelectTrigger>
                  <SelectContent>{customers.data?.map((c) => <SelectItem key={c.id} value={c.id}>{c.legal_name}</SelectItem>)}</SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="product">Product</Label>
                <Select value={productCode} onValueChange={setProductCode}>
                  <SelectTrigger id="product" className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>{products.data?.map((p) => <SelectItem key={p.code} value={p.code}>{p.name}</SelectItem>)}</SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="start">Start date (inclusive)</Label>
                <DatePicker id="start" value={start} onChange={(v) => { setStart(v); setEnd(addYear(v)); }} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="end">End date (exclusive)</Label>
                <DatePicker id="end" value={end} min={start || undefined} onChange={setEnd} invalid={!!dateError} />
                <p className={dateError ? "text-xs text-destructive" : "text-xs text-muted-foreground"}>
                  {dateError ?? `${days} days · last covered day ${formatDate(lastCoveredDay(end))}`}
                </p>
              </div>
            </div>
          </Panel>
          <Panel title="Coverages" description="Limits and annual premiums default from the product; adjust if quoted differently.">
            <div className="divide-y">
              {options.map((o) => {
                const l = line(o.code);
                const annual = parseDollarsToCents(l.annual) ?? 0;
                return (
                  <div key={o.code} className="grid gap-3 py-3 first:pt-0 last:pb-0 sm:grid-cols-[1fr_9rem_9rem]">
                    <label className="flex items-start gap-2.5">
                      <Checkbox checked={l.enabled} disabled={o.kind === "base"} onCheckedChange={(v) => set(o.code, { enabled: v === true })} className="mt-0.5" aria-label={o.name} />
                      <span>
                        <span className="block text-sm font-medium">{o.name} {o.kind === "base" && <span className="text-xs font-normal text-muted-foreground">(base, required)</span>}</span>
                        <span className="block text-xs text-muted-foreground">{o.description}</span>
                        {l.enabled && annual > 0 && days > 0 && (
                          <span className="mt-1 block text-xs text-muted-foreground tabular">
                            {formatCents(annual)} × {days} / 365 ≈ <span className="font-medium text-foreground">{formatCents(previewPremiumCents(annual, days))}</span>
                          </span>
                        )}
                      </span>
                    </label>
                    <div className="space-y-1">
                      <Label htmlFor={`lim-${o.code}`} className="text-xs text-muted-foreground">Limit ($)</Label>
                      <Input id={`lim-${o.code}`} inputMode="decimal" value={l.limit} disabled={!l.enabled} onChange={(e) => set(o.code, { limit: e.target.value })} />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor={`ann-${o.code}`} className="text-xs text-muted-foreground">Annual premium ($)</Label>
                      <Input id={`ann-${o.code}`} inputMode="decimal" value={l.annual} disabled={!l.enabled} onChange={(e) => set(o.code, { annual: e.target.value })}
                        aria-invalid={l.enabled && annual < 10_000} />
                    </div>
                  </div>
                );
              })}
            </div>
          </Panel>
        </div>
        <div>
          <Panel title="Summary" className="lg:sticky lg:top-8">
            <dl className="space-y-2 text-sm">
              <div className="flex justify-between"><dt className="text-muted-foreground">Term</dt><dd className="tabular">{days > 0 ? `${days} days` : "—"}</dd></div>
              {selected.map((o) => (
                <div key={o.code} className="flex justify-between gap-3">
                  <dt className="truncate text-muted-foreground">{o.name}</dt>
                  <dd><Money cents={previewPremiumCents(parseDollarsToCents(line(o.code).annual) ?? 0, days)} /></dd>
                </div>
              ))}
              <div className="flex justify-between border-t pt-2 font-semibold"><dt>Initial premium</dt><dd><Money cents={total} /></dd></div>
            </dl>
            <p className="mt-3 text-xs text-muted-foreground">Preview. The server recalculates every amount (Actual/365, rounded half-up to the cent). Minimum annual premium $100.</p>
            <Button className="mt-4 w-full" disabled={!customerId || !!dateError || invalid || issue.isPending} onClick={() => issue.mutate()}>
              {issue.isPending && <Loader2 className="animate-spin" />} Issue policy
            </Button>
          </Panel>
        </div>
      </div>
    </>
  );
}

export default function NewPolicyPage() {
  return <Suspense fallback={<PageSkeleton />}><NewPolicyForm /></Suspense>;
}
