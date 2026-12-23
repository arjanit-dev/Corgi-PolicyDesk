"use client";

import {
  Activity, ArrowLeftRight, CreditCard, FileText, LayoutDashboard, LogOut, Menu, Plug, Scale, ScrollText, Shield,
  Settings, Undo2, UserRound, Users, X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState } from "react";

import { CorgiLogo } from "@/components/app/brand";
import { PageSkeleton } from "@/components/app/primitives";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { NotificationsMenu } from "@/features/notifications";
import { PrintFrame } from "@/components/app/print";
import { SearchMenu } from "@/features/search";
import { useMe } from "@/hooks/use-me";
import { logout } from "@/lib/api";
import { cn } from "@/lib/utils";

type NavItem = { href: string; label: string; icon: React.ComponentType<{ className?: string }> };
type NavSection = { label?: string; items: NavItem[] };

const BROKER_NAV: NavSection[] = [
  { items: [{ href: "/broker", label: "Overview", icon: LayoutDashboard }] },
  {
    label: "Book of business",
    items: [
      { href: "/broker/customers", label: "Customers", icon: Users },
      { href: "/broker/policies", label: "Policies", icon: Shield },
    ],
  },
  {
    label: "Money",
    items: [
      { href: "/broker/transactions", label: "Transactions", icon: ArrowLeftRight },
      { href: "/broker/refunds", label: "Refunds", icon: Undo2 },
    ],
  },
  { label: "Audit", items: [
    { href: "/broker/activity", label: "Activity Log", icon: ScrollText },
    { href: "/broker/integrations", label: "Integration Log", icon: Plug },
    { href: "/broker/reconciliation", label: "Reconciliation", icon: Scale },
  ] },
];

const PORTAL_NAV: NavSection[] = [
  { items: [{ href: "/portal", label: "Overview", icon: LayoutDashboard }] },
  { label: "Coverage", items: [{ href: "/portal/policies", label: "My Policies", icon: Shield }] },
  {
    label: "Billing",
    items: [
      { href: "/portal/payments", label: "Payments", icon: CreditCard },
      { href: "/portal/statements", label: "Statements", icon: FileText },
    ],
  },
  { label: "History", items: [{ href: "/portal/activity", label: "Activity", icon: Activity }] },
];

const ACCOUNT_ITEMS: NavItem[] = [
  { href: "/broker/account", label: "Account", icon: UserRound },
  { href: "/portal/account", label: "Account", icon: UserRound },
];
const ALL_ITEMS = [...[...BROKER_NAV, ...PORTAL_NAV].flatMap((s) => s.items), ...ACCOUNT_ITEMS];

function isActive(pathname: string, href: string) {
  const root = href === "/broker" || href === "/portal";
  return root ? pathname === href : pathname === href || pathname.startsWith(`${href}/`);
}

function Logo({ area }: { area: "broker" | "portal" }) {
  return (
    <Link href={area === "broker" ? "/broker" : "/portal"} className="flex items-center gap-3 rounded-xl transition hover:opacity-80">
      <div className="flex flex-col items-start gap-1.5 leading-none">
        <CorgiLogo className="h-7" />
        <span className="text-[10px] tracking-widest text-ink-faint uppercase">
          PolicyDesk · {area === "broker" ? "Broker" : "Policyholder"}
        </span>
      </div>
    </Link>
  );
}

function Nav({ sections, onNavigate }: { sections: NavSection[]; onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Main" className="space-y-0.5">
      {sections.map((section, i) => (
        <div key={section.label ?? i} className="space-y-0.5">
          {section.label && (
            <div className="px-3 pt-5 pb-1 text-[10px] font-semibold tracking-widest text-ink-faint uppercase">{section.label}</div>
          )}
          {section.items.map(({ href, label, icon: Icon }) => {
            const active = isActive(pathname, href);
            return (
              <Link
                key={href}
                href={href}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition",
                  active ? "bg-accent font-semibold text-foreground" : "text-muted-foreground hover:bg-accent hover:text-foreground",
                )}
              >
                <Icon className="size-4 shrink-0" />
                {label}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );
}

function SidebarBody({ area, footer, onNavigate }: { area: "broker" | "portal"; footer?: React.ReactNode; onNavigate?: () => void }) {
  return (
    <>
      <div className="flex-1 overflow-y-auto px-3 py-2">
        <Suspense fallback={null}>
          <Nav sections={area === "broker" ? BROKER_NAV : PORTAL_NAV} onNavigate={onNavigate} />
        </Suspense>
      </div>
      <div className="border-t px-3 py-3">
        <div className="overflow-hidden rounded-2xl border bg-card shadow-xs">
          {footer}
          <button
            type="button"
            onClick={() => logout()}
            className="flex w-full items-center gap-2.5 px-3.5 py-2.5 text-left text-sm text-foreground transition hover:bg-accent"
          >
            <LogOut className="size-4 text-muted-foreground" /> Sign out
          </button>
        </div>
      </div>
    </>
  );
}

function Breadcrumb({ area }: { area: "broker" | "portal" }) {
  const pathname = usePathname();
  const home = area === "broker" ? "/broker" : "/portal";
  const section = ALL_ITEMS.find((i) => i.href !== home && isActive(pathname, i.href));
  if (!section) return <span className="truncate text-sm font-medium text-foreground">Overview</span>;
  const detail = pathname !== section.href;
  return (
    <div className="flex min-w-0 items-center gap-1.5 text-sm">
      <Link href={home} className="hidden text-ink-faint transition hover:text-foreground sm:inline">Overview</Link>
      <span className="hidden text-ink-faint sm:inline">›</span>
      {detail ? (
        <>
          <Link href={section.href} className="truncate text-ink-faint transition hover:text-foreground">{section.label}</Link>
          <span className="shrink-0 text-ink-faint">›</span>
          <span className="truncate font-semibold text-foreground">{pathname.endsWith("/new") ? "New" : pathname.endsWith("/return") ? "Receipt" : "Details"}</span>
        </>
      ) : (
        <span className="truncate font-semibold text-foreground">{section.label}</span>
      )}
    </div>
  );
}

function UserMenu({ area }: { area: "broker" | "portal" }) {
  const { data: me } = useMe();
  const initials = (me?.full_name ?? "··").split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  const accountHref = area === "broker" ? "/broker/account" : "/portal/account";
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" className="group flex shrink-0 items-center gap-3 rounded-full outline-none transition hover:opacity-80 focus-visible:ring-2 focus-visible:ring-ring/50" aria-label="Account menu">
          <span className="hidden text-right leading-tight sm:block">
            <span className="block text-sm text-foreground">{me?.full_name ?? " "}</span>
            <span className="block text-[11px] text-ink-faint">{area === "broker" ? "Broker" : me?.customer_name}</span>
          </span>
          <span className="flex size-9 items-center justify-center rounded-full bg-primary text-sm font-semibold text-primary-foreground ring-2 ring-transparent transition group-hover:ring-primary/20">
            {initials}
          </span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuLabel className="flex items-center gap-3 py-2 font-normal">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">{initials}</span>
          <span className="min-w-0">
            <span className="block truncate text-sm font-medium text-foreground">{me?.full_name}</span>
            <span className="block truncate text-xs text-muted-foreground">{me?.email}</span>
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild><Link href={accountHref}><UserRound /> Account settings</Link></DropdownMenuItem>
        <DropdownMenuItem asChild><Link href={area === "broker" ? "/broker/activity" : "/portal/activity"}><Activity /> {area === "broker" ? "Activity log" : "Activity"}</Link></DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => logout()}><LogOut /> Sign out</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function AppShell({ area, children, footer }: { area: "broker" | "portal"; children: React.ReactNode; footer?: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex h-screen overflow-hidden bg-surface print:block print:h-auto print:overflow-visible print:bg-white">
      {/* Desktop sidebar */}
      <aside className="no-print hidden h-screen w-64 shrink-0 flex-col border-r bg-card lg:flex">
        <div className="px-5 py-5"><Logo area={area} /></div>
        <SidebarBody area={area} footer={footer} />
      </aside>

      {/* Mobile drawer */}
      {open && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <button type="button" aria-label="Close menu" className="absolute inset-0 bg-foreground/30 backdrop-blur-[2px]" onClick={() => setOpen(false)} />
          <aside className="relative flex h-full w-72 flex-col bg-card shadow-xl">
            <div className="flex items-center justify-between px-5 py-5">
              <Logo area={area} />
              <button type="button" onClick={() => setOpen(false)} aria-label="Close menu" className="rounded-lg p-1.5 hover:bg-accent">
                <X className="size-5 text-muted-foreground" />
              </button>
            </div>
            <SidebarBody area={area} footer={footer} onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}

      <div className="relative min-w-0 flex-1 overflow-hidden print:static print:overflow-visible">
        <header className="no-print absolute inset-x-0 top-0 z-10 flex h-14 items-center justify-between gap-2 border-b border-border/60 bg-card/70 px-3 backdrop-blur-lg sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-2">
            <button type="button" onClick={() => setOpen(true)} aria-label="Open menu"
              className="-ml-1 flex size-9 shrink-0 items-center justify-center rounded-lg transition hover:bg-accent lg:hidden">
              <Menu className="size-5 text-muted-foreground" />
            </button>
            <Suspense fallback={null}><Breadcrumb area={area} /></Suspense>
          </div>
          <div className="flex shrink-0 items-center gap-2 sm:gap-3">
            <SearchMenu area={area} />
            <NotificationsMenu area={area} />
            <Link href={area === "broker" ? "/broker/account" : "/portal/account"} aria-label="Account settings"
              className="hidden size-9 items-center justify-center rounded-full border bg-card text-muted-foreground transition hover:text-foreground sm:flex">
              <Settings className="size-4" />
            </Link>
            <span aria-hidden className="hidden h-6 w-px bg-border sm:block" />
            <UserMenu area={area} />
          </div>
        </header>
        <main className="absolute inset-0 top-14 overflow-y-auto print:static print:overflow-visible">
          <div className="mx-auto w-full max-w-7xl px-4 pt-6 pb-16 sm:px-6 sm:pt-8 lg:px-8 print:max-w-none print:p-0">
            <PrintFrame area={area}>
              {/* Pages read URL params at runtime; with cacheComponents they must stream inside Suspense. */}
              <Suspense fallback={<PageSkeleton />}>{children}</Suspense>
            </PrintFrame>
          </div>
        </main>
      </div>
    </div>
  );
}
