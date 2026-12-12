"use client";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ChevronDown, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { useRememberedOpen } from "@/lib/hooks";
import { useAuth } from "@/components/providers";
import { Badge, Button, EmptyState, ErrorState, Field, Input, PageHeader, Panel, SkeletonRows, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { KeyUsagePanel } from "@/components/key-usage";
import { IntegrationGroup, type KeyField } from "@/components/integration-group";
import { BusinessForm, type BizField } from "@/components/settings-form";
import { DemandTable } from "@/components/demand";
import { CouponsAdmin } from "@/components/coupons-admin";
import { MasterImportAdmin } from "@/components/master-import-admin";
import { MasterCompaniesAdmin } from "@/components/master-companies-admin";

type Limits = { business_profiles: number | null; campaigns: number | null; mailboxes: number | null; contacted_per_month: number | null; inbound_per_month?: number | null };  // null = no limit
type Overview = {
  accounts: { id: number; name: string; plan: string; plan_id: string; created_at: string; is_you: boolean; leads: number; mailboxes: number;
    status: "pending" | "active" | "suspended" | "banned" | "closed"; status_reason: string | null; domain: string | null;
    usage: Partial<Record<keyof Limits, number>>; limits: Limits;
    health: { sent: number; bounce_rate: number; unsub_rate: number } | null;
    bulk: { stage: "test1" | "test2" | "full" | "paused"; paused_reason: string | null; sent_month: number; credits: number; monthly: number | null } | null }[];
  plans: { id: string; name: string; price_usd: number; for: string; limits: Limits; features?: string[] }[];
  ai: { order: string[]; ready: boolean; writer: string | null; reviewer: string | null };
  platform: { server_ips: string[]; scraper_concurrency: number | null; last_find: string | null; last_work: string | null; autopilot_paused: boolean; public_address: string; customers_paused: boolean; signup_auto_approve: boolean; customer_platform_keys: boolean; tool_leads_campaign_id: string | null; platform_mail: boolean; platform_mail_via: "resend" | "smtp" | "fallback";
    offsite: { configured: boolean; last_at: string | null; ok: boolean; result: string | null } };
  limits: { bounce: number; unsubscribe: number; min_sent: number; days: number };
};

const pct = (n: number) => `${(n * 100).toFixed(1)}%`;

/** Sending health of one customer account over the last days; an account over a limit is paused automatically. */
function Health({ h, l }: { h: Overview["accounts"][number]["health"]; l: Overview["limits"] }) {
  if (!h) return <span className="text-muted">-</span>;
  if (h.sent < l.min_sent) return <span className="text-muted">{h.sent} sent</span>;
  const bad = h.bounce_rate > l.bounce || h.unsub_rate > l.unsubscribe;
  return (
    <span className={bad ? "text-danger" : ""}>{h.sent} sent<span className="block text-[12px] text-muted">
      {pct(h.bounce_rate)} bounced, {pct(h.unsub_rate)} unsubscribed</span></span>
  );
}

/** Send one test of AdxLead's own email to check the settings. */
function PlatformMailTest() {
  const toast = useToast();
  const [to, setTo] = useState("");
  const m = useMutation({
    mutationFn: () => api.post<{ via: string }>("/admin/platform-mail/test", { to }),
    onSuccess: (r) => toast.success(`Test sent through ${r.via === "resend" ? "Resend" : r.via === "smtp" ? "your SMTP mailbox" : "your Cloudesk Work mailbox"}. Check the inbox.`),
    onError: (e: Error) => toast.error(e),
  });
  return (
    <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); m.mutate(); }}>
      <div className="w-72"><Field label="Send a test to" htmlFor="pm-test"><Input id="pm-test" type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder="you@example.com" /></Field></div>
      <Button type="submit" loading={m.isPending} disabled={!to.includes("@")}>Send test email</Button>
    </form>
  );
}

/** One switch that stops every customer account from finding and sending; your own work keeps running. */
function ToolLeadsPicker({ value }: { value: string | null }) {
  const qc = useQueryClient();
  const toast = useToast();
  const camps = useQuery({ queryKey: ["campaigns"], queryFn: () => api.get<{ items: { id: number; name: string }[] }>("/campaigns") });
  const m = useMutation({
    mutationFn: (v: string) => api.post("/admin/tool-leads", { campaign_id: v ? Number(v) : "" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success("Saved"); },
    onError: (e: Error) => toast.error(e),
  });
  return (
    <select aria-label="Campaign for free-tool leads" className="rounded-md border border-line bg-surface px-2 py-1.5 text-[13px]"
      value={value || ""} disabled={m.isPending} onChange={(e) => m.mutate(e.target.value)}>
      <option value="">Tool leads: don&apos;t add</option>
      {camps.data?.items.map((c) => <option key={c.id} value={c.id}>Tool leads to: {c.name}</option>)}
    </select>
  );
}

function AutoApproveSwitch({ on }: { on: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const m = useMutation({
    mutationFn: (v: boolean) => api.post("/admin/signup-auto-approve", { on: v }),
    onSuccess: (_r, v) => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success(v ? "New accounts start at once" : "New accounts wait for approval"); },
    onError: (e: Error) => toast.error(e),
  });
  return (
    <button className="rounded-md border border-line px-3 py-1.5 text-[13px] font-medium hover:bg-sunken disabled:opacity-50"
      disabled={m.isPending} onClick={() => m.mutate(!on)}>{on ? "Approve new accounts myself" : "Open sign-up (auto-approve)"}</button>
  );
}

const LEAD_KEYS_GUIDE = {
  what: "The platform's keys for finding and checking leads: your own campaigns use them, and so do customers who haven't saved their own key (while the switch below is on).",
  steps: [
    "Google Places: Google Cloud console, a project with Places API (New) on, Credentials, Create API key.",
    "Firecrawl: firecrawl.dev, API Keys (starts with fc-). Websites are then read through Firecrawl, so sites see Firecrawl and not this server.",
    "Reoon or ZeroBounce: checks each address before the first email. Reoon is used first when both are saved.",
  ],
  note: "Customers can save their own keys in Settings, Integrations, Lead data keys. Their own key always goes first.",
};

function PlatformKeysSwitch({ on }: { on: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const m = useMutation({
    mutationFn: (v: boolean) => api.post("/admin/customer-platform-keys", { on: v }),
    onSuccess: (_r, v) => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success(v ? "Customers without a key use yours" : "Customers need their own keys"); },
    onError: (e: Error) => toast.error(e),
  });
  return (
    <button className="rounded-md border border-line px-3 py-1.5 text-[13px] font-medium hover:bg-sunken disabled:opacity-50"
      disabled={m.isPending} onClick={() => m.mutate(!on)}>{on ? "Stop sharing my lead data keys" : "Share my lead data keys with customers"}</button>
  );
}

function CustomersSwitch({ paused }: { paused: boolean }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const toast = useToast();
  const m = useMutation({
    mutationFn: (v: boolean) => api.post("/admin/customers-paused", { paused: v }),
    onSuccess: (_r, v) => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success(v ? "Customer accounts paused" : "Customer accounts running again"); },
    onError: (e: Error) => toast.error(e),
  });
  const flip = async () => {
    if (!paused && !(await confirm({ title: "Pause every customer account?", body: "No customer account finds leads or sends emails until you resume. Your own campaigns keep running.", confirm: "Pause customers", danger: true }))) return;
    m.mutate(!paused);
  };
  return (
    <button className={cx("rounded-md border border-line px-3 py-1.5 text-[13px] font-medium hover:bg-sunken disabled:opacity-50", paused ? "text-pine" : "text-danger")}
      disabled={m.isPending} onClick={flip}>{paused ? "Resume customer accounts" : "Pause all customer accounts"}</button>
  );
}

/** Set a customer's plan by hand (for example after a bank transfer). */
function PlanPicker({ id, value, plans }: { id: number; value: string; plans: { id: string; name: string }[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const m = useMutation({
    mutationFn: (plan: string) => api.post(`/admin/accounts/${id}/plan`, { plan }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success("Plan changed"); },
    onError: (e: Error) => toast.error(e),
  });
  return (
    <select aria-label="Plan" className="rounded-md border border-line bg-surface px-2 py-1 text-[13px]" value={value} disabled={m.isPending}
      onChange={(e) => m.mutate(e.target.value)}>
      {plans.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
    </select>
  );
}

const STATUS: Record<string, string> = { pending: "Waiting for approval", active: "Active", suspended: "Paused", banned: "Banned", closed: "Closed by customer" };

/** Approve a new sign-up, pause an account while you look into it, or ban it (no refund, domain can't sign up again). */
function AccountActions({ id, name, status }: { id: number; name: string; status: string }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const toast = useToast();
  const m = useMutation({
    mutationFn: (v: { status: string; reason?: string }) => api.post(`/admin/accounts/${id}/status`, v),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success("Account updated"); },
    onError: (e: Error) => toast.error(e),
  });
  const act = async (next: string, label: string, body: string) => {
    if (next !== "active" && !(await confirm({ title: `${label} ${name}?`, body, confirm: label, danger: next === "banned" }))) return;
    const reason = next === "active" ? "" : (window.prompt("Reason (shown to you in this list):") || "");
    m.mutate({ status: next, reason });
  };
  const btn = "rounded-md px-2 py-1 text-[12.5px] font-medium hover:bg-sunken disabled:opacity-50";
  return (
    <div className="flex justify-end gap-1">
      {status !== "active" && status !== "banned" && <button className={cx(btn, "text-pine")} disabled={m.isPending} onClick={() => act("active", "Approve", "")}>{status === "pending" ? "Approve" : "Resume"}</button>}
      {status === "active" && <button className={cx(btn, "text-amber")} disabled={m.isPending} onClick={() => act("suspended", "Pause", "Sending stops and everyone in the account is signed out until you resume it.")}>Pause</button>}
      {status !== "banned" && <button className={cx(btn, "text-danger")} disabled={m.isPending} onClick={() => act("banned", "Ban", "The account is closed for good, nothing is refunded, and its domain can't sign up again.")}>Ban</button>}
    </div>
  );
}

const STAGE: Record<string, string> = { test1: "Test 1 (100)", test2: "Test 2 (200)", full: "Full sending", paused: "Paused" };

/** AdxLead Bulk for one account: stage, this month's emails, pack credits; resume a paused account or add credits. */
function BulkCell({ id, name, b, isYou }: { id: number; name: string; b: Overview["accounts"][number]["bulk"]; isYou: boolean }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const toast = useToast();
  const done = (msg: string) => { qc.invalidateQueries({ queryKey: ["admin"] }); toast.success(msg); };
  const resume = useMutation({ mutationFn: (stage: string) => api.post(`/admin/accounts/${id}/bulk-resume`, { stage }),
    onSuccess: () => done("Bulk email allowed again"), onError: (e: Error) => toast.error(e) });
  const credit = useMutation({ mutationFn: (amount: number) => api.post(`/admin/accounts/${id}/bulk-credits`, { amount }),
    onSuccess: () => done("Credits added"), onError: (e: Error) => toast.error(e) });
  if (!b) return <span className="text-muted">Not used yet</span>;
  const btn = "rounded-md px-2 py-1 text-[12.5px] font-medium hover:bg-sunken disabled:opacity-50";
  return (
    <div className="min-w-[170px] space-y-0.5">
      <div className={cx(b.stage === "paused" ? "text-danger" : "")}>{STAGE[b.stage] || b.stage}</div>
      {b.paused_reason && <div className="text-[12px] text-muted">{b.paused_reason}</div>}
      <div className="num text-[12px] text-muted">{b.sent_month.toLocaleString()} sent this month{b.monthly != null && ` of ${b.monthly.toLocaleString()}`}{b.credits > 0 && `, ${b.credits.toLocaleString()} credits`}</div>
      {!isYou && <div className="flex flex-wrap gap-1">
        {b.stage === "paused" && <button className={cx(btn, "text-pine")} disabled={resume.isPending} onClick={async () => {
          if (await confirm({ title: `Allow bulk email for ${name} again?`, body: "They start again with a 200-email test, judged after 24 hours.", confirm: "Allow again" })) resume.mutate("test2");
        }}>Allow again</button>}
        <button className={btn} disabled={credit.isPending} onClick={() => {
          const n = Number((window.prompt(`Extra bulk emails for ${name} (valid 12 months):`, "5000") || "").replace(/[^0-9]/g, ""));
          if (n > 0) credit.mutate(n);
        }}>Add emails</button>
      </div>}
    </div>
  );
}

/** One part of Admin that opens and closes on its heading, so the page stays short. The browser remembers the choice. */
function AdminSection({ id, title, intro, defaultOpen = false, children }: { id: string; title: string; intro?: ReactNode; defaultOpen?: boolean; children: ReactNode }) {
  const [open, setOpen] = useRememberedOpen(`admin:${id}`, defaultOpen);
  return (
    <section aria-labelledby={`${id}-h`} className="rounded-[var(--radius-panel)] border border-line bg-surface">
      <h2 id={`${id}-h`} className="text-[15px] font-semibold">
        <button type="button" aria-expanded={open} aria-controls={`${id}-body`} onClick={() => setOpen(!open)}
          className="flex w-full items-center gap-2 rounded-[var(--radius-panel)] px-4 py-3 text-left hover:bg-sunken focus-visible:outline-2">
          <ChevronDown className={cx("size-4 shrink-0 text-muted transition-transform", !open && "-rotate-90")} aria-hidden />{title}
        </button>
      </h2>
      {open && (
        <div id={`${id}-body`} className="space-y-3 border-t border-line p-4">
          {intro && <p className="max-w-[72ch] text-[13px] text-muted">{intro}</p>}
          {children}
        </div>
      )}
    </section>
  );
}

const AI_NAME: Record<string, string> = { claude: "Claude", openai: "OpenAI", gemini: "Gemini", openrouter: "OpenRouter" };
const lim = (n: number | null | undefined) => (n == null ? "No limit" : n.toLocaleString());

/** The platform owner's panel: AI for every account, platform health, accounts and plans. Only the owner sees it. */
export default function AdminPage() {
  const { me } = useAuth();
  const q = useQuery({ queryKey: ["admin"], queryFn: () => api.get<Overview>("/admin/overview"), enabled: !!me?.is_admin });
  const s = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ keys: KeyField[]; business: BizField[] }>("/settings"), enabled: !!me?.is_admin });
  if (me && !me.is_admin) return <EmptyState title="Only the platform owner can open Admin" action={<Link href="/overview" className="text-pine underline">Back to Overview</Link>} />;
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  if (!q.data || !s.data) return <SkeletonRows rows={8} />;
  const d = q.data;
  const keys = (g: string) => s.data.keys.filter((k) => k.group === g);
  const stale = (iso: string | null, mins: number) => !iso || Date.now() - new Date(iso).getTime() > mins * 60_000;
  const speed = s.data.business.filter((b) => b.path === "hunter.maps.scraper.concurrency");

  return (
    <>
      <PageHeader title="Admin" description="Platform owner only. Your own business work is in the rest of the menu; here you run the platform for every account." />
      <div className="space-y-3">
        <AdminSection id="ai" title="AI for all accounts" intro={<>Customers never add AI keys: they use these, and the cost is inside their plan. If one provider fails, the next one in the order is used.</>}>
          <Panel>
            {d.ai.ready ? (
              <p className="flex flex-wrap items-center gap-2 text-[13px]"><Badge tone="bg-pine-tint text-pine"><CheckCircle2 className="size-3" /> Working</Badge>
                Writes with <b>{AI_NAME[d.ai.writer!]}</b>, checks with <b>{AI_NAME[d.ai.reviewer!]}</b>. Order: {d.ai.order.map((p) => AI_NAME[p]).join(", ")}.</p>
            ) : <p className="flex items-center gap-2 text-[13px] text-amber"><TriangleAlert className="size-4" /> No AI key yet. Leads aren't qualified and emails aren't written until you add one below.</p>}
          </Panel>
          <IntegrationGroup collapsible group="AI" fields={keys("AI")} />
          {keys("Optional").length > 0 && <IntegrationGroup collapsible group="Optional" fields={keys("Optional")} />}
          {keys("Lead data keys").length > 0 && <IntegrationGroup collapsible group="Lead data keys" fields={keys("Lead data keys")} guide={LEAD_KEYS_GUIDE} />}
          <div className="flex flex-wrap items-center gap-3 py-1">
            <PlatformKeysSwitch on={d.platform.customer_platform_keys} />
            <p className="text-[12.5px] text-muted">{d.platform.customer_platform_keys
              ? "Customers without their own key use these lead data keys, and you pay for what they use."
              : "Customers without their own key get only the free search and this server's own website reads."}</p>
          </div>
          <KeyUsagePanel platformWord="Platform key" />
          <p className="pt-2 text-[13px] text-muted">How customers pay for AdxLead plans: Stripe in US dollars, Razorpay in rupees. Use keys separate from the Cloudesk Work ones.</p>
          {keys("SaaS billing").length > 0 && <IntegrationGroup collapsible group="SaaS billing" fields={keys("SaaS billing")} />}
        </AdminSection>

        <AdminSection id="pm" title={"AdxLead's own emails"} intro={<>Email confirmation, password reset and account approved or paused go from this mailbox, for example no-reply@adxlead.com. Keep it separate from your Cloudesk Work sales mailbox.</>}>
          {!d.platform.platform_mail
            ? <p className="flex items-start gap-2 text-[13px] text-amber"><TriangleAlert className="mt-0.5 size-4 shrink-0" />Not set yet: these emails go from your Cloudesk Work mailbox for now.</p>
            : <p className="flex items-center gap-2 text-[13px]"><Badge tone="bg-pine-tint text-pine"><CheckCircle2 className="size-3" /> Set up</Badge>Sending through {d.platform.platform_mail_via === "resend" ? "Resend" : "your SMTP mailbox"}.</p>}
          <p className="max-w-[72ch] text-[12.5px] text-muted">Fill either a Resend API key with a From address, or the SMTP fields (Hostinger: smtp.hostinger.com, port 465, your full email as login). With both, Resend is used.</p>
          {keys("AdxLead email").length > 0 && <IntegrationGroup collapsible group="AdxLead email" fields={keys("AdxLead email")} />}
          <PlatformMailTest />
        </AdminSection>

        <AdminSection id="bk" title="Offsite backup" intro={<>Every night each database is compressed, encrypted with your master key and copied to your own storage bucket (Amazon S3, Cloudflare R2 or Backblaze B2). The last 30 days are kept. Keep a copy of the server&apos;s .env file somewhere safe: without the master key the backups can&apos;t be opened.</>}>
          <Panel>
            {!d.platform.offsite.configured
              ? <p className="flex items-start gap-2 text-[13px] text-amber"><TriangleAlert className="mt-0.5 size-4 shrink-0" />Not set up: backups exist only on this server.</p>
              : !d.platform.offsite.last_at
                ? <p className="text-[13px] text-muted">Set up. The first copy goes tonight with the nightly backup.</p>
                : d.platform.offsite.ok && !stale(d.platform.offsite.last_at, 26 * 60)
                  ? <p className="flex items-center gap-2 text-[13px]"><Badge tone="bg-pine-tint text-pine"><CheckCircle2 className="size-3" /> Working</Badge>Last copy {ago(d.platform.offsite.last_at)}.</p>
                  : <p className="flex items-start gap-2 text-[13px] text-danger"><TriangleAlert className="mt-0.5 size-4 shrink-0" />{d.platform.offsite.ok ? `Last copy ${ago(d.platform.offsite.last_at)}: the nightly job hasn't run since.` : `Last try ${ago(d.platform.offsite.last_at)} failed: ${d.platform.offsite.result}`}</p>}
          </Panel>
          {keys("Offsite backup").length > 0 && <IntegrationGroup collapsible group="Offsite backup" fields={keys("Offsite backup")} />}
          {keys("Telegram bot").length > 0 && <IntegrationGroup collapsible group="Telegram bot" fields={keys("Telegram bot")} />}
          {keys("Google Sheets").length > 0 && <IntegrationGroup collapsible group="Google Sheets" fields={keys("Google Sheets")} />}
          {keys("Bulk email (Amazon SES)").length > 0 && <IntegrationGroup collapsible group="Bulk email (Amazon SES)" fields={keys("Bulk email (Amazon SES)")} />}
        </AdminSection>

        <AdminSection id="pl" title="Platform">
          <Panel>
            <dl className="grid gap-x-8 gap-y-3 text-[13px] sm:grid-cols-2 lg:grid-cols-4">
              <Item label="Server IP" value={d.platform.server_ips.join(", ") || "Not found"} />
              <Item label="Finding leads (daily)" value={d.platform.last_find ? `Last run ${ago(d.platform.last_find)}` : "Never ran"} warn={stale(d.platform.last_find, 26 * 60)} />
              <Item label="Inbox and sending (every 15 min)" value={d.platform.last_work ? `Last run ${ago(d.platform.last_work)}` : "Never ran"} warn={stale(d.platform.last_work, 30)} />
              <Item label="Autopilot" value={d.platform.autopilot_paused ? "Paused for everyone" : "On"} warn={d.platform.autopilot_paused} />
            </dl>
            <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4">
              <CustomersSwitch paused={d.platform.customers_paused} />
              <p className="text-[12.5px] text-muted">{d.platform.customers_paused ? "Customer accounts are paused. Only your own work is running." : "Use it if something looks wrong across many accounts at once."}</p>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <AutoApproveSwitch on={d.platform.signup_auto_approve} />
              <p className="text-[12.5px] text-muted">{d.platform.signup_auto_approve ? "Open sign-up: a confirmed business email starts the 14-day trial at once." : "New accounts wait for you to approve them below."}</p>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <ToolLeadsPicker value={d.platform.tool_leads_campaign_id} />
              <p className="text-[12.5px] text-muted">Free-tool report requests from adxlead.com become inbound leads in this campaign.</p>
            </div>
            {(stale(d.platform.last_work, 30) || stale(d.platform.last_find, 26 * 60)) &&
              <p className="mt-3 text-[12.5px] text-amber">A job hasn&apos;t run on time. On the server, check the schedule with: crontab -l</p>}
          </Panel>
          {speed.length > 0 && <BusinessForm sticky={false} fields={speed} intro="How hard the Google Maps scraper works. Keep 1 while this server also runs your other websites." />}
        </AdminSection>

        <AdminSection id="ac" title="Accounts" defaultOpen intro={<>Everyone using the platform, their plan and this month&apos;s use. New sign-ups wait here until you approve them; nothing is searched or sent before that. An account is paused automatically when, over {d.limits.days} days and at least {d.limits.min_sent} cold emails, more than {pct(d.limits.bounce)} bounce or more than {pct(d.limits.unsubscribe)} unsubscribe.</>}>
          <Panel pad={false}>
            <div className="overflow-x-auto">
              <table className="w-full text-[13px]">
                <thead className="text-left text-muted"><tr className="border-b border-line">
                  {["Account", "Status", "Plan", "Sending health", "Leads contacted this month", "Bulk email", "Campaigns", "Leads", "Since", ""].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}
                </tr></thead>
                <tbody className="divide-y divide-line">
                  {d.accounts.map((a) => (
                    <tr key={a.id}>
                      <td className="px-4 py-2.5 font-medium">{a.name}{a.is_you && <Badge tone="ml-2 bg-sunken text-muted">You</Badge>}{a.domain && <div className="text-[12px] font-normal text-muted">{a.domain}</div>}</td>
                      <td className="px-4 py-2.5"><span className={cx(a.status === "active" ? "text-pine" : a.status === "pending" ? "text-amber" : "text-danger")}>{STATUS[a.status] || a.status}</span>{a.status_reason && <div className="text-[12px] text-muted">{a.status_reason}</div>}</td>
                      <td className="px-4 py-2.5">{a.is_you ? a.plan : <PlanPicker id={a.id} value={a.plan_id} plans={d.plans.map((p) => ({ id: p.id, name: p.name }))} />}</td>
                      <td className="num px-4 py-2.5"><Health h={a.health} l={d.limits} /></td>
                      <td className="num px-4 py-2.5">{(a.usage.contacted_per_month ?? 0).toLocaleString()} of {lim(a.limits.contacted_per_month)}</td>
                      <td className="px-4 py-2.5"><BulkCell id={a.id} name={a.name} b={a.bulk} isYou={a.is_you} /></td>
                      <td className="num px-4 py-2.5">{a.usage.campaigns ?? 0} of {lim(a.limits.campaigns)}</td>
                      <td className="num px-4 py-2.5">{a.leads.toLocaleString()}</td>
                      <td className="px-4 py-2.5 text-muted">{a.created_at ? ago(a.created_at) : ""}</td>
                      <td className="px-4 py-2.5 text-right">{!a.is_you && a.status !== "closed" && <AccountActions id={a.id} name={a.name} status={a.status} />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </AdminSection>

        <AdminSection id="dm" title="What businesses answer" intro={<>Combined across every user for the last six months: which business types replied to which kind of offer. Customers see the rows for their own kind of offer in their campaign. No company, address or user is ever shown.</>}>
          <DemandTable path="/admin/demand" />
        </AdminSection>

        <AdminSection id="mi" title="Business database" intro={<>The shared list of businesses every search adds to. Add your own lists here so users find leads already waiting. No screen shows this list to customers.</>}>
          <MasterImportAdmin />
          <MasterCompaniesAdmin />
        </AdminSection>

        <AdminSection id="cp" title="Discount codes" intro={<>Codes customers enter on Account and plan. The price is worked out and checked on the server, so a changed request can&apos;t give a bigger discount.</>}>
          <CouponsAdmin />
        </AdminSection>

        <AdminSection id="pp" title="Plans" intro={<>What customers can buy, and the free trial (not shown on the pricing page). Prices and limits of paid plans can be changed in the server config (saas.plans).</>}>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
            {d.plans.map((p) => (
              <Panel key={p.id}>
                <div className="flex items-baseline justify-between"><h3 className="text-[14px] font-semibold">{p.name}</h3><span className="num text-[15px] font-semibold">{p.price_usd ? `$${p.price_usd}/mo` : "Free"}</span></div>
                <p className="mb-2 text-[12.5px] text-muted">{p.for}</p>
                <ul className="space-y-0.5 text-[13px]">
                  {p.id === "trial" ? (p.features || []).map((f) => <li key={f}>{f}</li>) : <>
                  <li>{lim(p.limits.contacted_per_month)} leads contacted a month</li>
                  <li>{lim(p.limits.inbound_per_month ?? null)} inbound leads a month</li>
                  <li>{lim(p.limits.business_profiles)} business{p.limits.business_profiles === 1 ? "" : "es"}, {lim(p.limits.campaigns)} campaign{p.limits.campaigns === 1 ? "" : "s"}</li>
                  <li>{lim(p.limits.mailboxes)} sending mailbox{p.limits.mailboxes === 1 ? "" : "es"}</li></>}
                </ul>
              </Panel>
            ))}
          </div>
        </AdminSection>
      </div>
    </>
  );
}

function Item({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div>
      <dt className="text-muted">{label}</dt>
      <dd className={cx("num font-medium", warn && "text-amber")}>{value}</dd>
    </div>
  );
}
