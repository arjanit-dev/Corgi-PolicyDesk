"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { Building2, Info, Loader2, LogOut, Mail, ShieldCheck, UserRound } from "lucide-react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { ErrorState, PageHeader, PageSkeleton, Panel } from "@/components/app/primitives";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useMe } from "@/hooks/use-me";
import { api, logout } from "@/lib/api";

const schema = z.object({
  current_password: z.string().min(1, "Enter your current password"),
  new_password: z.string().min(10, "Use at least 10 characters"),
  confirm: z.string(),
}).refine((v) => v.new_password === v.confirm, { path: ["confirm"], message: "Passwords don't match" })
  .refine((v) => v.new_password !== v.current_password, { path: ["new_password"], message: "Choose a different password" });
type Values = z.infer<typeof schema>;

function Field({ icon: Icon, label, value }: { icon: React.ComponentType<{ className?: string }>; label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center gap-3 py-3">
      <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-accent"><Icon className="size-4 text-muted-foreground" /></span>
      <div className="min-w-0">
        <div className="text-xs text-muted-foreground">{label}</div>
        <div className="truncate text-sm font-medium">{value}</div>
      </div>
    </div>
  );
}

export function AccountPage({ area }: { area: "broker" | "portal" }) {
  const me = useMe();
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { current_password: "", new_password: "", confirm: "" } });
  const save = useMutation({
    mutationFn: (v: Values) => api.post("auth/password", { current_password: v.current_password, new_password: v.new_password }),
    onSuccess: () => { form.reset(); toast.success("Password updated. Use the new password next time you sign in."); },
    onError: (e) => toast.error(e.message),
  });
  if (me.isPending) return <PageSkeleton />;
  if (me.isError) return <ErrorState error={me.error} onRetry={() => me.refetch()} />;
  const u = me.data;
  const initials = u.full_name.split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  const errors = form.formState.errors;
  const locked = u.is_shared_demo_account;

  return (
    <>
      <PageHeader title="Account" description="Your profile and sign-in settings." />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Panel title="Profile">
          <div className="flex items-center gap-4 pb-4">
            <span className="flex size-14 items-center justify-center rounded-full bg-primary text-lg font-semibold text-primary-foreground">{initials}</span>
            <div>
              <div className="text-lg font-semibold">{u.full_name}</div>
              <div className="text-sm text-muted-foreground">{area === "broker" ? "Broker" : "Policyholder"}</div>
            </div>
          </div>
          <div className="divide-y border-t">
            <Field icon={UserRound} label="Name" value={u.full_name} />
            <Field icon={Mail} label="E-mail (used to sign in)" value={u.email} />
            <Field icon={ShieldCheck} label="Access" value={area === "broker" ? "Broker: all customers and policies" : "Policyholder: your own policies only"} />
            {u.customer_name && <Field icon={Building2} label="Business" value={u.customer_name} />}
          </div>
          <Button variant="outline" className="mt-4" onClick={() => logout()}><LogOut /> Sign out</Button>
        </Panel>

        <Panel title="Change password" description={area === "portal" ? "If your broker gave you a temporary password, replace it here." : undefined}>
          {locked && (
            <p className="mb-4 flex gap-2 rounded-lg border bg-accent/60 p-3 text-xs text-muted-foreground">
              <Info className="size-4 shrink-0" /> This is a shared demo account, so its password can&apos;t be changed. Logins a broker creates with a temporary password can be changed here.
            </p>
          )}
          <form onSubmit={form.handleSubmit((v) => save.mutate(v))} className="space-y-3" noValidate>
            <fieldset disabled={locked || save.isPending} className="space-y-3">
              {([
                ["current_password", "Current password", "current-password"],
                ["new_password", "New password", "new-password"],
                ["confirm", "Confirm new password", "new-password"],
              ] as const).map(([name, label, autoComplete]) => (
                <div key={name} className="space-y-1">
                  <Label htmlFor={`pw-${name}`}>{label}</Label>
                  <Input id={`pw-${name}`} type="password" autoComplete={autoComplete} aria-invalid={!!errors[name]} {...form.register(name)} />
                  {errors[name] && <p className="text-xs text-destructive">{errors[name]?.message}</p>}
                </div>
              ))}
              <Button type="submit">{save.isPending && <Loader2 className="animate-spin" />} Update password</Button>
            </fieldset>
          </form>
        </Panel>
      </div>
    </>
  );
}
