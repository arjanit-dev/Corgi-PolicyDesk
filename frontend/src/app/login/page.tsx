"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { Briefcase, Eye, EyeOff, Loader2, Lock, Store } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { CorgiLogo } from "@/components/app/brand";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { login } from "@/lib/api";
import { cn } from "@/lib/utils";

const schema = z.object({
  email: z.email("Enter a valid e-mail address"),
  password: z.string().min(1, "Enter your password"),
});
type Values = z.infer<typeof schema>;

/**
 * Fictional demo accounts for reviewers. The passwords are the documented defaults of
 * DEMO_BROKER_PASSWORD / DEMO_CUSTOMER_PASSWORD (README); they only unlock seeded sandbox data.
 */
const DEMO = [
  { role: "Broker", name: "Avery Brooks", icon: Briefcase, email: "broker@policydesk.example", password: "Broker!Demo2026",
    purpose: "Policies, corrections, cancellations and refunds" },
  { role: "Broker", name: "Jordan Reyes", icon: Briefcase, email: "jordan@policydesk.example", password: "Broker!Demo2026",
    purpose: "Second broker: shows who made each correction" },
  { role: "Policyholder", name: "Maya Chen", icon: Store, email: "maya.chen@juniperlane.example", password: "Customer!Demo2026",
    purpose: "Fully paid, ready for the live $14 correction" },
  { role: "Policyholder", name: "Grace Whitfield", icon: Store, email: "grace@harborpointmarine.example", password: "Customer!Demo2026",
    purpose: "Balance due: pay with Stripe or PayPal" },
  { role: "Policyholder", name: "Elena Vasquez", icon: Store, email: "elena@bluebirdroasters.example", password: "Customer!Demo2026",
    purpose: "Card payment failed, full premium still due" },
] as const;

const SLIDES = [
  { label: "Welcome back", text: "Issue, change and cancel commercial policies with every dollar explained" },
  { label: "Corrections", text: "Fix an effective date without rewriting history — only the difference is posted" },
  { label: "Payments", text: "Collect and refund through Stripe and PayPal sandboxes, verified server-side" },
];

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState(false);
  const [demoBusy, setDemoBusy] = useState<string | null>(null);
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { email: "", password: "" } });

  async function onSubmit(values: Values) {
    setError(null);
    try {
      const user = await login(values.email, values.password);
      queryClient.clear(); // never show the previous account's cached data
      const next = params.get("next");
      const home = user.role === "broker" ? "/broker" : "/portal";
      const allowed = next && next.startsWith(user.role === "broker" ? "/broker" : "/portal");
      router.replace(allowed ? next : home);
      router.refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sign-in failed");
      setDemoBusy(null);
    }
  }

  async function signInAsDemo(d: (typeof DEMO)[number]) {
    setDemoBusy(d.email);
    form.setValue("email", d.email);
    form.setValue("password", d.password);
    await onSubmit({ email: d.email, password: d.password });
  }

  const { errors, isSubmitting } = form.formState;
  const busy = isSubmitting || demoBusy !== null;
  // The hosted API sleeps when idle; after a few seconds tell the user why sign-in is slow.
  const [slowSince, setSlowSince] = useState<number | null>(null);
  useEffect(() => {
    if (!busy) return;
    const started = Date.now();
    const id = window.setTimeout(() => setSlowSince(started), 4000);
    return () => window.clearTimeout(id);
  }, [busy]);
  const slow = busy && slowSince !== null;
  return (
    <>
      <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4" noValidate>
        <div className="space-y-2">
          <Label htmlFor="email" className="font-medium">Your email</Label>
          <Input id="email" type="email" autoComplete="username" placeholder="you@example.com"
            className="h-[42px] rounded-[14px] px-4 placeholder:text-ink-faint" aria-invalid={!!errors.email} {...form.register("email")} />
          {errors.email && <p className="text-xs text-destructive">{errors.email.message}</p>}
        </div>
        <div className="space-y-2">
          <Label htmlFor="password" className="font-medium">Password</Label>
          <div className="relative">
            <Input id="password" type={showPassword ? "text" : "password"} autoComplete="current-password" placeholder="••••••••••"
              className="h-[42px] rounded-[14px] pr-11 pl-4 placeholder:text-ink-faint" aria-invalid={!!errors.password} {...form.register("password")} />
            <button type="button" onClick={() => setShowPassword((v) => !v)}
              className="absolute top-1/2 right-3 -translate-y-1/2 rounded p-1 text-ink-faint transition hover:text-foreground"
              aria-label={showPassword ? "Hide password" : "Show password"}>
              {showPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
            </button>
          </div>
          {errors.password && <p className="text-xs text-destructive">{errors.password.message}</p>}
        </div>
        {slow && !error && (
          <p role="status" className="flex items-start gap-2 rounded-xl border border-brand/20 bg-brand-soft/40 px-3 py-2 text-xs text-foreground">
            <Loader2 className="mt-0.5 size-3.5 shrink-0 animate-spin text-brand" />
            Waking up the server. The free hosting tier sleeps after 15 idle minutes, so the first sign-in can take up to a minute.
          </p>
        )}
        {error && <p role="alert" className="rounded-xl border border-destructive/20 bg-destructive/5 px-3 py-2 text-sm text-destructive">{error}</p>}
        <Button type="submit" disabled={busy}
          className="h-10 w-full rounded-[14px] bg-brand text-sm font-semibold text-brand-foreground shadow-lg shadow-brand/25 hover:bg-brand/90">
          {isSubmitting && !demoBusy && <Loader2 className="animate-spin" />} Sign In
        </Button>
      </form>

      <div className="my-6 flex items-center gap-3 text-xs text-ink-faint">
        <span className="h-px flex-1 bg-border" /> or try a demo account <span className="h-px flex-1 bg-border" />
      </div>

      <div className="space-y-2.5">
        {DEMO.map((d) => (
          <button
            key={d.email}
            type="button"
            disabled={busy}
            onClick={() => signInAsDemo(d)}
            aria-label={`Sign in as ${d.name}, ${d.role}`}
            className="group flex min-h-12 w-full items-center gap-3 py-2 rounded-[14px] border bg-card px-3 text-left text-sm shadow-xs transition hover:border-brand/40 hover:bg-brand-soft/30 disabled:opacity-60"
          >
            <span className={cn("flex size-8 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold",
              d.role === "Broker" ? "bg-foreground text-background" : "bg-brand-soft text-brand")}>
              {demoBusy === d.email ? <Loader2 className="size-4 animate-spin" /> : d.name.split(" ").map((p) => p[0]).join("")}
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium text-foreground">{d.name}</span>
              <span className="block truncate text-xs text-muted-foreground">{d.purpose}</span>
            </span>
            <span className="flex items-center gap-1 text-xs text-muted-foreground"><d.icon className="size-3.5" /> {d.role}</span>
          </button>
        ))}
      </div>
    </>
  );
}

function BrandPanel() {
  const [slide, setSlide] = useState(0);
  useEffect(() => {
    const id = window.setInterval(() => setSlide((s) => (s + 1) % SLIDES.length), 6000);
    return () => window.clearInterval(id);
  }, []);
  const current = SLIDES[slide];
  return (
    <div className="hidden shrink-0 items-stretch p-3 lg:flex lg:w-[46%] xl:w-[44%]">
      <div className="relative flex flex-1 flex-col justify-between overflow-hidden rounded-[28px] p-10 xl:p-12"
        style={{ background: "linear-gradient(165deg, #fffaf6 0%, #fff1e6 30%, #ffb27a 62%, #ff7a26 84%, #ff5c00 100%)" }}>
        {/* Corgi palette: warm white fading into Corgi orange. Static, no animation. */}
        <div aria-hidden className="pointer-events-none absolute -top-24 -right-24 size-[28rem] rounded-full bg-white/80 blur-3xl" />
        <div aria-hidden className="pointer-events-none absolute -bottom-32 -left-24 size-[26rem] rounded-full bg-[#ff5c00]/45 blur-3xl" />
        <div aria-hidden className="pointer-events-none absolute inset-0 opacity-40
          [background-image:linear-gradient(to_right,rgba(255,92,0,0.12)_1px,transparent_1px),linear-gradient(to_bottom,rgba(255,92,0,0.12)_1px,transparent_1px)]
          [background-size:48px_48px] [mask-image:linear-gradient(to_bottom,#000_0%,transparent_55%)]" />

        <div className="relative z-10 flex items-center gap-3">
          <CorgiLogo className="h-9" />
          <span className="border-l border-[#141826]/15 pl-3 text-sm font-medium tracking-wide text-[#141826]/60">PolicyDesk</span>
        </div>

        <div className="relative z-10 space-y-5">
          <div key={slide} className="animate-in duration-500 fade-in">
            <p className="mb-2 text-sm font-medium text-white/85">{current.label}</p>
            <h2 className="max-w-md text-[28px] leading-[1.2] font-bold tracking-tight text-white drop-shadow-[0_1px_10px_rgba(150,45,0,0.35)] xl:text-[32px]">{current.text}</h2>
          </div>
          <div className="flex items-center gap-2">
            {SLIDES.map((s, i) => (
              <button key={s.label} type="button" onClick={() => setSlide(i)} aria-label={`Show slide ${i + 1}`}
                className={cn("h-1.5 rounded-full transition-all duration-300", i === slide ? "w-7 bg-white" : "w-2 bg-white/50 hover:bg-white/80")} />
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <div className="flex min-h-dvh bg-white">
      <BrandPanel />
      <div className="flex flex-1 flex-col">
        {/* Small screens: a slim Corgi-orange band instead of the side panel. */}
        <div className="relative overflow-hidden px-6 pt-8 pb-10 lg:hidden"
          style={{ background: "linear-gradient(180deg, #fff6ef 0%, #ffd9bd 60%, #ffffff 100%)" }}>
          <div className="mx-auto flex max-w-md items-center gap-3">
            <CorgiLogo className="h-8" />
            <span className="border-l border-[#141826]/15 pl-3 text-sm font-medium text-[#141826]/60">PolicyDesk</span>
          </div>
        </div>
        <div className="flex flex-1 items-center justify-center px-5 pb-10 sm:px-8 lg:py-12">
          <div className="w-full max-w-md">
            <div className="mb-8">
              <h1 className="text-[28px] font-bold tracking-tight text-foreground">Welcome back</h1>
              <p className="mt-1.5 text-sm text-muted-foreground">Sign in to manage policies, payments and statements.</p>
            </div>
            <Suspense fallback={null}>
              <LoginForm />
            </Suspense>
            <p className="mt-8 flex items-center justify-center gap-1.5 text-center text-xs leading-relaxed text-ink-faint">
              <Lock className="size-3" /> Sandbox environment · fictional businesses · test payments only
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
