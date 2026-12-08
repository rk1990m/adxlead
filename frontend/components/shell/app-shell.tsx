"use client";
import { Logo } from "@/components/logo";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CreditCard,
  BarChart3, Bell, CalendarCheck, CalendarDays, ChevronsLeft, ChevronsRight, FileText, Gauge, Inbox, KanbanSquare, LogOut,
  AtSign, Mail, UserCog, Menu, Plug, Radar, Search, Settings, ShieldCheck, Users, X, Megaphone, LifeBuoy, MailPlus, Send } from "lucide-react";
import { api } from "@/lib/api";
import { ago, eventLabel, STATUS_LABEL } from "@/lib/format";
import { useAuth } from "@/components/providers";
import { Switch, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { HelpAssistant } from "@/components/help-assistant";

type NavItem = { href: string; label: string; icon: typeof Gauge; badge?: "approvals" | "inbox" };
/** Sidebar groups: outbound (we write first) and inbound (they wrote first) are kept apart. */
const NAV_GROUPS: { title: string; items: NavItem[] }[] = [
  { title: "", items: [
    { href: "/overview", label: "Overview", icon: Gauge },
    { href: "/today", label: "Today", icon: CalendarCheck, badge: "approvals" }] },
  { title: "Outbound", items: [
    { href: "/campaigns", label: "Campaigns", icon: Megaphone },
    { href: "/hunter", label: "Lead Hunter", icon: Radar },
    { href: "/auditor", label: "Website Auditor", icon: ShieldCheck },
    { href: "/leads", label: "Leads", icon: Users },
    { href: "/mailboxes", label: "Mailboxes", icon: AtSign },
    { href: "/emails", label: "Emails", icon: Mail }] },
  { title: "Inbound", items: [
    { href: "/inbound", label: "Inbound leads", icon: MailPlus },
    { href: "/bulk", label: "Bulk email", icon: Send }] },
  { title: "Sales", items: [
    { href: "/inbox", label: "Inbox", icon: Inbox, badge: "inbox" },
    { href: "/pipeline", label: "Sales Pipeline", icon: KanbanSquare },
    { href: "/calendar", label: "Calendar", icon: CalendarDays },
    { href: "/proposals", label: "Proposals", icon: FileText },
    { href: "/reports", label: "Reports", icon: BarChart3 }] },
  { title: "Account", items: [
    { href: "/settings?tab=integrations", label: "Integrations", icon: Plug },
    { href: "/settings", label: "Settings", icon: Settings },
    { href: "/billing", label: "Account and plan", icon: CreditCard },
    { href: "/admin", label: "Admin", icon: UserCog },
    { href: "/support-inbox", label: "Support inbox", icon: LifeBuoy }] },
];

function isActive(path: string, href: string, tab: string | null) {
  const [base, query] = href.split("?");
  if (base === "/") return path === "/";
  if (query) return path === base && query === `tab=${tab}`;
  if (base === "/settings" && (tab === "integrations" || tab === "bulk")) return false;
  return path === base || path.startsWith(base + "/");
}

export function AppShell({ children }: { children: ReactNode }) {
  const { me } = useAuth();
  const router = useRouter();
  const path = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    try { setCollapsed(localStorage.getItem("adx:sidebar") === "1"); } catch {}
  }, []);
  useEffect(() => setMobileOpen(false), [path]);
  useEffect(() => {
    if (me && !me.authenticated) router.replace(`/login?next=${encodeURIComponent(path)}`);
  }, [me, path, router]);

  const toggle = () => {
    setCollapsed((c) => {
      try { localStorage.setItem("adx:sidebar", c ? "0" : "1"); } catch {}
      return !c;
    });
  };

  if (!me || !me.authenticated) {
    return <div className="flex h-screen items-center justify-center text-sm text-muted" aria-busy="true">Loading…</div>;
  }

  return (
    <div className="flex min-h-screen">
      {mobileOpen && <div className="fixed inset-0 z-40 bg-ink/30 lg:hidden" onClick={() => setMobileOpen(false)} />}
      <aside className={cx(
        "fixed inset-y-0 left-0 z-50 flex flex-col border-r border-line bg-surface transition-[width,transform] duration-200 lg:sticky lg:top-0 lg:h-screen lg:translate-x-0",
        collapsed ? "lg:w-[60px]" : "lg:w-[232px]", "w-[260px]", mobileOpen ? "translate-x-0" : "-translate-x-full")}>
        <div className="flex h-14 items-center justify-between gap-2 border-b border-line px-3">
          <Link href="/overview" className="flex items-center gap-2 overflow-hidden" aria-label="AdxLead overview">
            <Logo />
            {!collapsed && <span className="text-[15px] font-semibold tracking-[-0.01em]">AdxLead</span>}
          </Link>
          <button className="rounded p-1 text-muted hover:bg-sunken lg:hidden" onClick={() => setMobileOpen(false)} aria-label="Close menu"><X className="size-4" /></button>
        </div>
        <Suspense fallback={<Nav collapsed={collapsed} path={path} tab={null} />}><NavWithTab collapsed={collapsed} path={path} /></Suspense>
        <div className="border-t border-line p-2">
          <button onClick={toggle} className="hidden w-full items-center gap-2 rounded px-2 py-1.5 text-[13px] text-muted hover:bg-sunken hover:text-ink lg:flex"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <ChevronsRight className="size-4" /> : <><ChevronsLeft className="size-4" /> Collapse</>}
          </button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onMenu={() => setMobileOpen(true)} />
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 sm:px-6">
          {me?.account_status === "pending" && (
            <p role="status" className="mb-4 rounded-[var(--radius-control)] border border-amber/30 bg-amber-tint px-4 py-3 text-[13.5px] text-ink">
              Your account is waiting for our check (invite-only beta, usually within one working day). You can set up your business, mailboxes and campaigns now; nothing is searched or sent until it&apos;s approved, and your trial starts then.
            </p>
          )}
          {me?.account_status === "suspended" && (
            <p role="alert" className="mb-4 rounded-[var(--radius-control)] border border-danger/30 bg-danger-tint px-4 py-3 text-[13.5px] text-ink">
              This account is paused while we review it. Nothing is sent. Write to us if you have questions.
            </p>
          )}
          {children}
        </main>
      </div>
    </div>
  );
}


function NavWithTab(props: { collapsed: boolean; path: string }) {
  const tab = useSearchParams().get("tab");
  return <Nav {...props} tab={tab} />;
}

function Nav({ collapsed, path, tab }: { collapsed: boolean; path: string; tab: string | null }) {
  const { me } = useAuth();
  const { data: counts } = useQuery({
    queryKey: ["nav-counts"],
    queryFn: async () => {
      const [n, inbox] = await Promise.all([
        api.get<{ pending_approvals: number }>("/notifications"),
        api.get<{ approval: number }>("/inbox/counts"),
      ]);
      return { approvals: n.pending_approvals, inbox: inbox.approval };
    },
    refetchInterval: 60_000,
  });
  return (
    <nav className="flex-1 overflow-y-auto p-2" aria-label="Main">
      {NAV_GROUPS.map((g) => {
        const items = g.items.filter((n) => ((n.href !== "/admin" && n.href !== "/support-inbox") || me?.is_admin)
          && (n.href !== "/billing" || me?.workspace?.kind === "customer"));
        if (!items.length) return null;
        return (
          <div key={g.title || "top"} className={g.title ? "mt-3" : ""}>
            {g.title && (collapsed
              ? <div className="mx-2.5 mb-1.5 border-t border-line" aria-hidden />
              : <p className="px-2.5 pb-1 text-[12px] font-medium text-muted">{g.title}</p>)}
            <ul className="space-y-0.5" aria-label={g.title || undefined}>
              {items.map((n) => {
                const active = isActive(path, n.href, tab);
                const count = n.badge ? counts?.[n.badge] : 0;
                return (
                  <li key={n.href}>
                    <Link href={n.href} title={collapsed ? n.label : undefined} aria-current={active ? "page" : undefined}
                      className={cx("group flex items-center gap-2.5 rounded-[var(--radius-control)] px-2.5 py-[7px] text-[13.5px] transition-colors",
                        active ? "bg-pine-tint font-medium text-pine-deep" : "text-muted hover:bg-sunken hover:text-ink")}>
                      <n.icon className={cx("size-[17px] shrink-0", active ? "text-pine" : "")} aria-hidden />
                      {!collapsed && <span className="flex-1 truncate">{n.label}</span>}
                      {!collapsed && !!count && <span className="num rounded bg-amber-tint px-1.5 text-[11px] font-semibold text-amber">{count}</span>}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

function TopBar({ onMenu }: { onMenu: () => void }) {
  const { me, logout } = useAuth();
  const confirm = useConfirm();
  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-surface/95 px-4 backdrop-blur sm:px-6">
      <button className="rounded p-1.5 text-muted hover:bg-sunken lg:hidden" onClick={onMenu} aria-label="Open menu"><Menu className="size-5" /></button>
      <GlobalSearch />
      <div className="ml-auto flex items-center gap-1.5 sm:gap-3">
        <AutopilotSwitch />
        <HelpAssistant />
        <Notifications />
        <div className="hidden items-center gap-2 border-l border-line pl-3 sm:flex">
          <Link href={me?.workspace?.kind === "customer" ? "/billing" : "/settings"} title="Your account and plan"
            className="rounded px-1 text-right leading-tight hover:bg-sunken">
            <div className="text-[13px] font-medium">{me?.workspace?.name}</div>
            <div className={cx("text-[11px]", me?.plan?.expired ? "text-danger" : "text-muted")}>
              {!me?.plan ? "" : me.plan.id === "owner" ? "Owner plan, no limits"
                : me.plan.id === "trial" ? (me.plan.expired ? "Trial ended. Upgrade to keep going" : `Trial, ${me.plan.trial_days_left} day${me.plan.trial_days_left === 1 ? "" : "s"} left`)
                : `${me.plan.name} plan`}
            </div>
          </Link>
        </div>
        <button aria-label="Log out" title="Log out"
          onClick={async () => { if (await confirm({ title: "Log out?", body: "You'll need your password to come back in.", confirm: "Log out" })) logout(); }}
          className="rounded p-1.5 text-muted hover:bg-sunken hover:text-ink"><LogOut className="size-[18px]" /></button>
      </div>
    </header>
  );
}

function AutopilotSwitch() {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const { me, refresh } = useAuth();
  const paused = !!me?.autopilot_paused;
  const m = useMutation({
    mutationFn: (p: boolean) => api.post<{ paused: boolean }>("/autopilot", { paused: p }),
    onSuccess: (r) => { refresh(); qc.invalidateQueries(); toast.success(r.paused ? "Autopilot paused. Nothing will be sent." : "Autopilot is running."); },
    onError: toast.error,
  });
  return (
    <label className={cx("flex items-center gap-2 rounded-full border px-2.5 py-1 text-[12.5px] font-medium",
      paused ? "border-amber/40 bg-amber-tint text-amber" : "border-line text-ink")}>
      <span className="hidden sm:inline">{paused ? "Autopilot paused" : "Autopilot on"}</span>
      <Switch checked={!paused} label="Autopilot" disabled={m.isPending}
        onChange={async (on) => {
          if (!on && !(await confirm({ title: "Pause autopilot?", body: "No emails, follow-ups or replies will be sent until you turn it back on. Finding and auditing leads continues.", confirm: "Pause" }))) return;
          m.mutate(!on);
        }} />
    </label>
  );
}

function GlobalSearch() {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [debounced, setDebounced] = useState("");
  const router = useRouter();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { const t = setTimeout(() => setDebounced(q.trim()), 200); return () => clearTimeout(t); }, [q]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); box.current?.querySelector("input")?.focus(); }
    };
    const onClick = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => { document.removeEventListener("keydown", onKey); document.removeEventListener("mousedown", onClick); };
  }, []);
  const { data, isFetching } = useQuery({
    queryKey: ["search", debounced],
    queryFn: () => api.get<{ items: { id: number; company: string; domain: string | null; email: string | null; status: string }[] }>(`/search?q=${encodeURIComponent(debounced)}`),
    enabled: debounced.length >= 2,
  });
  const go = (id: number) => { setOpen(false); setQ(""); router.push(`/leads/view?id=${id}`); };
  return (
    <div ref={box} className="relative w-full max-w-[380px]">
      <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-faint" aria-hidden />
      <input value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
        onKeyDown={(e) => { if (e.key === "Enter" && data?.items[0]) go(data.items[0].id); if (e.key === "Escape") setOpen(false); }}
        placeholder="Search leads…" aria-label="Search leads"
        className="h-8 w-full rounded-[var(--radius-control)] border border-line bg-canvas pl-8 pr-12 text-[13px] placeholder:text-faint focus:border-pine focus:bg-surface focus:outline-none" />
      <kbd className="pointer-events-none absolute right-2 top-1/2 hidden -translate-y-1/2 rounded border border-line px-1 text-[10px] text-faint sm:block">Ctrl K</kbd>
      {open && debounced.length >= 2 && (
        <div className="absolute left-0 right-0 top-10 z-40 overflow-hidden rounded-[var(--radius-control)] border border-line bg-surface shadow-[0_12px_32px_-12px_rgba(20,23,28,.3)]">
          {isFetching && !data ? <p className="px-3 py-2.5 text-[13px] text-muted">Searching…</p>
            : data?.items.length ? data.items.map((l) => (
              <button key={l.id} onClick={() => go(l.id)} className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left hover:bg-sunken">
                <span className="min-w-0"><span className="block truncate text-[13px] font-medium">{l.company}</span>
                  <span className="block truncate text-[12px] text-muted">{l.email || l.domain || "–"}</span></span>
                <span className="shrink-0 text-[12px] text-muted">{STATUS_LABEL[l.status] || l.status}</span>
              </button>))
              : <p className="px-3 py-2.5 text-[13px] text-muted">No leads match “{debounced}”.</p>}
        </div>
      )}
    </div>
  );
}

type Note = { id: number; lead_id: number | null; type: string; detail: string | null; created_at: string; company: string | null; unread: boolean };

function Notifications() {
  const [open, setOpen] = useState(false);
  const qc = useQueryClient();
  const ref = useRef<HTMLDivElement>(null);
  const { data } = useQuery({
    queryKey: ["notifications"],
    queryFn: () => api.get<{ items: Note[]; unread: number; pending_approvals: number }>("/notifications"),
    refetchInterval: 60_000,
  });
  const read = useMutation({ mutationFn: () => api.post("/notifications/read"), onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }) });
  useEffect(() => {
    const onClick = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);
  const unread = (data?.unread || 0) + (data?.pending_approvals ? 1 : 0);
  return (
    <div ref={ref} className="relative">
      <button onClick={() => setOpen(!open)} aria-label={`Notifications${unread ? `, ${unread} new` : ""}`} aria-expanded={open}
        className="relative rounded p-1.5 text-muted hover:bg-sunken hover:text-ink">
        <Bell className="size-[18px]" />
        {unread > 0 && <span className="absolute right-0.5 top-0.5 size-2 rounded-full bg-amber" />}
      </button>
      {open && (
        <div className="absolute right-0 top-10 z-40 w-[min(360px,calc(100vw-2rem))] overflow-hidden rounded-[var(--radius-panel)] border border-line bg-surface shadow-[0_12px_32px_-12px_rgba(20,23,28,.3)]">
          <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
            <span className="text-[13px] font-semibold">Notifications</span>
            {!!data?.unread && <button onClick={() => read.mutate()} className="text-[12px] font-medium text-pine hover:underline">Mark all read</button>}
          </div>
          <div className="max-h-[420px] overflow-y-auto">
            {!!data?.pending_approvals && (
              <Link href="/today" onClick={() => setOpen(false)} className="block border-b border-line bg-amber-tint px-4 py-2.5 text-[13px] text-amber hover:brightness-95">
                {data.pending_approvals} {data.pending_approvals === 1 ? "reply needs" : "replies need"} your decision
              </Link>
            )}
            {data?.items.length ? data.items.map((n) => (
              <Link key={n.id} href={n.lead_id ? `/leads/view?id=${n.lead_id}` : "/today"} onClick={() => setOpen(false)}
                className={cx("flex gap-2.5 border-b border-line px-4 py-2.5 last:border-0 hover:bg-sunken", n.unread && "bg-pine-tint/40")}>
                <span className={cx("mt-1.5 size-1.5 shrink-0 rounded-full", n.unread ? "bg-pine" : "bg-transparent")} />
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px]"><b className="font-medium">{n.company || "System"}</b> · {eventLabel(n.type)}</span>
                  <span className="block text-[12px] text-muted">{ago(n.created_at)}</span>
                </span>
              </Link>
            )) : <p className="px-4 py-6 text-center text-[13px] text-muted">Nothing yet. Replies, meetings, payments and errors show up here.</p>}
          </div>
        </div>
      )}
    </div>
  );
}
