"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";
import type { Customer } from "@/types/api";

const schema = z.object({
  legal_name: z.string().trim().min(2, "Required"),
  industry: z.string().trim().min(2, "Required"),
  contact_name: z.string().trim().min(2, "Required"),
  email: z.email("Enter a valid e-mail"),
  phone: z.string().trim().max(40),
  address_line1: z.string().trim().max(200),
  city: z.string().trim().max(100),
  state: z.string().trim().toUpperCase().regex(/^[A-Z]{2}$/, "2-letter US state code"),
  postal_code: z.string().trim().regex(/^(\d{5}(-\d{4})?)?$/, "ZIP code like 97214"),
});
export type CustomerValues = z.infer<typeof schema>;

const FIELDS: { name: keyof CustomerValues; label: string; span?: boolean; placeholder?: string }[] = [
  { name: "legal_name", label: "Legal business name", span: true, placeholder: "Acme Widgets LLC" },
  { name: "industry", label: "Industry", placeholder: "Retail" },
  { name: "contact_name", label: "Primary contact" },
  { name: "email", label: "Contact e-mail" },
  { name: "phone", label: "Phone" },
  { name: "address_line1", label: "Street address", span: true },
  { name: "city", label: "City" },
  { name: "state", label: "State", placeholder: "OR" },
  { name: "postal_code", label: "ZIP" },
];

export function CustomerDialog({ open, onOpenChange, customer, onSaved }: {
  open: boolean; onOpenChange: (v: boolean) => void; customer?: Customer; onSaved?: (c: Customer) => void;
}) {
  const qc = useQueryClient();
  const form = useForm<CustomerValues>({
    resolver: zodResolver(schema),
    values: customer
      ? { legal_name: customer.legal_name, industry: customer.industry, contact_name: customer.contact_name,
          email: customer.email, phone: customer.phone, address_line1: customer.address_line1, city: customer.city,
          state: customer.state, postal_code: customer.postal_code }
      : { legal_name: "", industry: "", contact_name: "", email: "", phone: "", address_line1: "", city: "", state: "", postal_code: "" },
  });
  const save = useMutation({
    mutationFn: (v: CustomerValues) =>
      customer ? api.put<Customer>(`broker/customers/${customer.id}`, v) : api.post<Customer>("broker/customers", v),
    onSuccess: (c) => {
      toast.success(customer ? "Customer updated" : "Customer created");
      qc.invalidateQueries({ queryKey: ["broker"] });
      onOpenChange(false);
      form.reset();
      onSaved?.(c);
    },
    onError: (e) => toast.error(e.message),
  });
  const errors = form.formState.errors;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{customer ? "Edit customer" : "New customer"}</DialogTitle>
          <DialogDescription>Use fictional business details only.</DialogDescription>
        </DialogHeader>
        <form id="customer-form" onSubmit={form.handleSubmit((v) => save.mutate(v))} className="grid grid-cols-2 gap-3" noValidate>
          {FIELDS.map((f) => (
            <div key={f.name} className={f.span ? "col-span-2 space-y-1" : "space-y-1"}>
              <Label htmlFor={`c-${f.name}`}>{f.label}</Label>
              <Input id={`c-${f.name}`} placeholder={f.placeholder} aria-invalid={!!errors[f.name]} {...form.register(f.name)} />
              {errors[f.name] && <p className="text-xs text-destructive">{errors[f.name]?.message}</p>}
            </div>
          ))}
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="customer-form" disabled={save.isPending}>
            {save.isPending && <Loader2 className="animate-spin" />} {customer ? "Save changes" : "Create customer"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

const accessSchema = z.object({
  full_name: z.string().trim().min(2, "Required"),
  email: z.email("Enter a valid e-mail"),
  password: z.string().min(10, "At least 10 characters"),
});

export function PortalAccessDialog({ open, onOpenChange, customer }: {
  open: boolean; onOpenChange: (v: boolean) => void; customer: Customer;
}) {
  const qc = useQueryClient();
  const form = useForm<z.infer<typeof accessSchema>>({
    resolver: zodResolver(accessSchema),
    defaultValues: { full_name: customer.contact_name, email: customer.email, password: "" },
  });
  const grant = useMutation({
    mutationFn: (v: z.infer<typeof accessSchema>) => api.post(`broker/customers/${customer.id}/portal-access`, v),
    onSuccess: () => {
      toast.success("Portal login created. Share the password with the customer securely.");
      qc.invalidateQueries({ queryKey: ["broker", "customer", customer.id] });
      onOpenChange(false);
    },
    onError: (e) => toast.error(e.message),
  });
  const errors = form.formState.errors;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Create portal login</DialogTitle>
          <DialogDescription>The policyholder will only see {customer.legal_name}&apos;s policies.</DialogDescription>
        </DialogHeader>
        <form id="access-form" onSubmit={form.handleSubmit((v) => grant.mutate(v))} className="space-y-3" noValidate>
          {(["full_name", "email", "password"] as const).map((name) => (
            <div key={name} className="space-y-1">
              <Label htmlFor={`a-${name}`}>{{ full_name: "Full name", email: "Login e-mail", password: "Temporary password" }[name]}</Label>
              <Input id={`a-${name}`} type={name === "password" ? "password" : "text"} autoComplete="off"
                aria-invalid={!!errors[name]} {...form.register(name)} />
              {errors[name] && <p className="text-xs text-destructive">{errors[name]?.message}</p>}
            </div>
          ))}
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="access-form" disabled={grant.isPending}>
            {grant.isPending && <Loader2 className="animate-spin" />} Create login
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
