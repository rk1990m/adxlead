"use client";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed, KeyRound, PlugZap, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button, ErrorState, Field, Input, PageHeader, Panel, PasswordInput, SkeletonRows, Switch, Tabs, Textarea, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { useAuth } from "@/components/providers";
import { MailboxDialog } from "@/components/mailbox-dialog";
import { MailboxHealth } from "@/components/mailbox-health";
import type { Mailbox, MailboxRole } from "@/lib/campaigns";

type KeyField = { name: string; label: string; help: string; secret: boolean; group: string; value: string | null; is_set: boolean; masked: string | null; unreadable: boolean };
type BizField = { path: string; label: string; help: string; kind: "text" | "int" | "bool" | "csv" | "lines"; value: unknown };
type SettingsData = { keys: KeyField[]; business: BizField[]; first_login: boolean; autopilot_paused: boolean };

const TABS = [
  { id: "general", label: "Business" },
  { id: "sending", label: "Sending" },
  { id: "hunter", label: "Lead sources" },
  { id: "integrations", label: "Integrations" },
  { id: "mailboxes", label: "Mailboxes" },
  { id: "security", label: "Security" },
];
const BIZ_TAB: Record<string, string[]> = {
  general: ["offer.sender_name", "offer.sender_title", "offer.booking_link", "offer.postal_address", "offer.call_to_action", "deals.max_extra_discount"],
  sending: ["autopilot", "sending.daily_limit", "offer.banned_phrases"],
  hunter: ["hunter.maps.niches", "hunter.maps.cities", "hunter.maps.scraper.concurrency", "hunter.job_boards.search_terms", "hunter.job_boards.countries"],
};
const GROUP_TEST: Record<string, { id: string; label: string }[]> = {
  AI: [{ id: "ai", label: "Test AI keys" }],
  Email: [{ id: "email", label: "Send test email" }, { id: "inbox", label: "Test inbox" }],
  Payments: [{ id: "razorpay", label: "Test Razorpay" }],
};
const GROUP_INFO: Record<string, string> = {
  AI: "Writes emails, qualifies leads and reads replies.",
  Email: "Sends the sequence and reads replies from the same mailbox.",
  Alerts: "Where escalations and the daily report go.",
  Payments: "Creates payment links on proposals.",
  Website: "The address used in audit and proposal links.",
  Optional: "Extra data sources. Leave empty if you don't use them.",
};

function toText(f: BizField) {
  if (Array.isArray(f.value)) return f.value.join(f.kind === "lines" ? "\n" : ", ");
  return f.value == null ? "" : String(f.value);
}

function BusinessForm({ fields }: { fields: BizField[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const initial = useMemo(() => Object.fromEntries(fields.map((f) => [f.path, f.kind === "bool" ? !!f.value : toText(f)])), [fields]);
  const [vals, setVals] = useState<Record<string, string | boolean>>(initial);
  useEffect(() => setVals(initial), [initial]);
  const dirty = fields.some((f) => vals[f.path] !== initial[f.path]);
  const save = useMutation({
    mutationFn: () => api.put("/settings/business", Object.fromEntries(fields.filter((f) => vals[f.path] !== initial[f.path]).map((f) => [f.path, vals[f.path]]))),
    onSuccess: () => { toast.success("Settings saved."); qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["meta"] }); },
    onError: toast.error,
  });
  return (
    <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <Panel>
        <div className="divide-y divide-line">
          {fields.map((f) => (
            <div key={f.path} className="grid gap-2 py-4 first:pt-0 last:pb-0 md:grid-cols-[260px_1fr] md:gap-6">
              <div><label htmlFor={f.path} className="text-[13px] font-medium">{f.label}</label>{f.help && <p className="mt-0.5 text-[12.5px] text-muted">{f.help}</p>}</div>
              <div className="max-w-xl">
                {f.kind === "bool" ? <Switch label={f.label} checked={!!vals[f.path]} onChange={(v) => setVals({ ...vals, [f.path]: v })} />
                  : f.kind === "lines" ? <Textarea id={f.path} value={String(vals[f.path] ?? "")} onChange={(e) => setVals({ ...vals, [f.path]: e.target.value })} className="min-h-28" />
                  : <Input id={f.path} type={f.kind === "int" ? "number" : "text"} min={f.kind === "int" ? 0 : undefined} value={String(vals[f.path] ?? "")} onChange={(e) => setVals({ ...vals, [f.path]: e.target.value })} />}
              </div>
            </div>
          ))}
        </div>
      </Panel>
      <div className="sticky bottom-0 mt-4 flex items-center justify-end gap-2 bg-canvas/90 py-3 backdrop-blur">
        {dirty && <span className="mr-auto text-[12.5px] text-muted">You have unsaved changes.</span>}
        <Button type="button" disabled={!dirty || save.isPending} onClick={() => setVals(initial)}>Discard</Button>
        <Button type="submit" variant="primary" disabled={!dirty} loading={save.isPending}>Save changes</Button>
      </div>
    </form>
  );
}

function IntegrationGroup({ group, fields }: { group: string; fields: KeyField[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [editing, setEditing] = useState(false);
  const [vals, setVals] = useState<Record<string, string>>({});
  const connected = fields.filter((f) => !f.help.toLowerCase().includes("optional") || f.is_set).every((f) => f.is_set) && fields.some((f) => f.is_set);
  const anySet = fields.some((f) => f.is_set);
  const broken = fields.some((f) => f.unreadable);

  function startEdit() {
    setVals(Object.fromEntries(fields.map((f) => [f.name, f.secret ? "" : f.value || ""])));
    setEditing(true);
  }
  const save = useMutation({
    mutationFn: () => api.put<{ changed: number }>("/settings/keys", vals),
    onSuccess: () => { toast.success(`${group} settings saved.`); setEditing(false); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: toast.error,
  });
  const clear = useMutation({
    mutationFn: () => api.put("/settings/keys", { clear: fields.map((f) => f.name) }),
    onSuccess: () => { toast.success(`${group} disconnected.`); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: toast.error,
  });
  const test = useMutation({
    mutationFn: (what: string) => api.post<{ ok: boolean; message: string }>(`/settings/test/${what}`),
    onSuccess: (r) => toast.success(r.message),
    onError: toast.error,
  });

  return (
    <Panel title={<span className="flex items-center gap-2">{group}
      {broken ? <Badge tone="bg-danger-tint text-danger"><TriangleAlert className="size-3" /> Re-enter</Badge>
        : connected ? <Badge tone="bg-pine-tint text-pine"><CheckCircle2 className="size-3" /> Connected</Badge>
        : anySet ? <Badge tone="bg-amber-tint text-amber">Partly set up</Badge>
        : <Badge tone="bg-sunken text-muted"><CircleDashed className="size-3" /> Not set up</Badge>}</span>}
      action={!editing && <div className="flex flex-wrap justify-end gap-1.5">
        {anySet && (GROUP_TEST[group] || []).map((t) => <Button key={t.id} size="sm" loading={test.isPending && test.variables === t.id} onClick={() => test.mutate(t.id)}>{t.label}</Button>)}
        <Button size="sm" variant={anySet ? "secondary" : "primary"} onClick={startEdit}>{anySet ? "Edit" : "Set up"}</Button>
      </div>}>
      <p className="mb-3 text-[13px] text-muted">{GROUP_INFO[group]}</p>
      {editing ? (
        <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }} className="space-y-3">
          {fields.map((f) => (
            <Field key={f.name} label={f.label} htmlFor={f.name} hint={f.secret && f.is_set ? `Saved (${f.masked}). Leave empty to keep it.` : f.help}>
              {f.secret ? <PasswordInput id={f.name} autoComplete="off" value={vals[f.name] || ""} onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })} />
                : <Input id={f.name} value={vals[f.name] || ""} onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })} />}
            </Field>
          ))}
          <div className="flex flex-wrap gap-2 pt-1">
            <Button type="submit" variant="primary" loading={save.isPending}>Save</Button>
            <Button type="button" onClick={() => setEditing(false)}>Cancel</Button>
            {anySet && <Button type="button" variant="ghost" className="ml-auto text-danger" loading={clear.isPending}
              onClick={async () => { if (await confirm({ title: `Disconnect ${group}?`, body: "Every saved value in this group is deleted. The agents stop using it until you set it up again.", confirm: "Disconnect", danger: true })) { setEditing(false); clear.mutate(); } }}>Disconnect</Button>}
          </div>
        </form>
      ) : (
        <dl className="grid gap-x-6 gap-y-1.5 text-[13px] sm:grid-cols-2">
          {fields.map((f) => (
            <div key={f.name} className="flex min-w-0 justify-between gap-3 border-b border-line/70 py-1">
              <dt className="truncate text-muted">{f.label}</dt>
              <dd className={cx("num truncate", !f.is_set && "text-faint")}>{f.unreadable ? <span className="text-danger">can&apos;t be read</span> : f.secret ? (f.is_set ? f.masked : "Not set") : f.value || "Not set"}</dd>
            </div>
          ))}
        </dl>
      )}
    </Panel>
  );
}

function MailboxesTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Mailbox | null>(null);
  const [newRole, setNewRole] = useState<MailboxRole>("cold");
  const q = useQuery({ queryKey: ["mailboxes"], queryFn: () => api.get<{ items: Mailbox[] }>("/mailboxes") });
  const inv = () => { qc.invalidateQueries({ queryKey: ["mailboxes"] }); qc.invalidateQueries({ queryKey: ["campaigns"] }); };
  const test = useMutation({ mutationFn: (id: number) => api.post<{ message: string }>(`/mailboxes/${id}/test`), onSuccess: (r) => toast.success(r.message), onError: toast.error });
  const recheck = useMutation({ mutationFn: (id: number) => api.post<{ mailbox: Mailbox }>(`/mailboxes/${id}/check`),
    onSuccess: (r) => { toast.success(r.mailbox.health?.summary || "Checked."); inv(); }, onError: toast.error });
  const toggle = useMutation({ mutationFn: (m: Mailbox) => api.patch(`/mailboxes/${m.id}`, { status: m.status === "active" ? "paused" : "active" }), onSuccess: inv, onError: toast.error });
  const move = useMutation({ mutationFn: (m: Mailbox) => api.patch<{ mailbox: Mailbox }>(`/mailboxes/${m.id}`, { role: m.role === "replies" ? "cold" : "replies" }),
    onSuccess: (r) => { toast.success(r.mailbox.role === "replies" ? `${r.mailbox.address} now answers hot leads. It sends no cold emails.` : `${r.mailbox.address} now sends cold emails.`); inv(); },
    onError: toast.error });
  const del = useMutation({ mutationFn: (id: number) => api.del(`/mailboxes/${id}`), onSuccess: () => { toast.success("Mailbox removed."); inv(); }, onError: toast.error });
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  if (!q.data) return <SkeletonRows rows={4} />;
  const cold = q.data.items.filter((m) => m.role !== "replies");
  const hot = q.data.items.filter((m) => m.role === "replies");
  const add = (role: MailboxRole) => { setEditing(null); setNewRole(role); setOpen(true); };
  const row = (m: Mailbox) => (
    <li key={m.id} className="flex flex-col gap-3 px-4 py-3 md:flex-row md:items-start">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2 text-[14px] font-medium">
          {m.label}
          {m.is_main && <Badge tone="bg-sunken text-muted">From Settings</Badge>}
          {!m.configured && <Badge tone="bg-amber-tint text-amber">Not set up</Badge>}
          {m.password_unreadable && <Badge tone="bg-danger-tint text-danger">Re-enter password</Badge>}
          {m.status === "paused" && <Badge tone="bg-amber-tint text-amber">Paused</Badge>}
        </div>
        <div className="text-[12.5px] text-muted">{m.address || "No address yet"}
          {m.role === "replies" ? " · answers every campaign's hot leads unless a campaign picks another"
            : m.campaigns.length ? ` · used by ${m.campaigns.map((c) => c.name).join(", ")}` : " · not used by a campaign"}</div>
        {m.address && <MailboxHealth m={m} />}
      </div>
      {m.role !== "replies" && <span className="num shrink-0 text-[13px] text-muted">Today {m.sent_today} of {m.cap_today}</span>}
      <div className="flex shrink-0 flex-wrap gap-1.5">
        {m.address && <Button size="sm" loading={recheck.isPending && recheck.variables === m.id} onClick={() => recheck.mutate(m.id)}>Check DNS</Button>}
        {m.configured && <Button size="sm" loading={test.isPending && test.variables === m.id} onClick={() => test.mutate(m.id)}>{m.is_main ? "Send test email" : "Test sign-in"}</Button>}
        <Button size="sm" variant="ghost" loading={move.isPending && move.variables?.id === m.id} onClick={() => move.mutate(m)}>
          {m.role === "replies" ? "Use for cold emails" : "Use for hot leads"}</Button>
        {m.is_main && m.status === "paused" && <Button size="sm" variant="ghost" onClick={() => toggle.mutate(m)}>Resume</Button>}
        {m.is_main ? <Button size="sm" variant="ghost" onClick={() => router.replace("/settings?tab=integrations")}>Edit in Integrations</Button> : <>
          <Button size="sm" variant="ghost" onClick={() => { setEditing(m); setOpen(true); }}>Edit</Button>
          <Button size="sm" variant="ghost" onClick={() => toggle.mutate(m)}>{m.status === "active" ? "Pause" : "Resume"}</Button>
          <Button size="sm" variant="ghost" className="text-danger" onClick={async () => {
            if (await confirm({ title: `Remove ${m.label}?`, body: "Campaigns stop sending from it. Leads it wrote to get their next email from another mailbox of their campaign.", confirm: "Remove mailbox", danger: true })) del.mutate(m.id);
          }}>Remove</Button>
        </>}
      </div>
    </li>
  );
  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h2 className="text-[15px] font-semibold">Cold email mailboxes</h2>
            <p className="max-w-[70ch] text-[13px] text-muted">Send the first emails and follow-ups. Use addresses on a separate sending domain so your main domain stays safe. A campaign can use several: cold emails are spread across them, each within its own daily limit.</p>
          </div>
          <Button variant="primary" onClick={() => add("cold")}>Add cold mailbox</Button>
        </div>
        <Panel pad={false}>
          {cold.length ? <ul className="divide-y divide-line">{cold.map(row)}</ul>
            : <p className="px-4 py-5 text-[13px] text-muted">No cold email mailbox yet, so no cold emails go out. Add one, or move a mailbox here from Hot leads.</p>}
        </Panel>
      </section>
      <section className="space-y-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h2 className="text-[15px] font-semibold">Hot leads email</h2>
            <p className="max-w-[70ch] text-[13px] text-muted">When someone replies, every answer, proposal and payment email comes from this address, in the same thread. Use a person&apos;s address on your main domain. It never sends cold emails. A campaign can still pick its own in Sending.</p>
          </div>
          <Button onClick={() => add("replies")}>Add hot leads email</Button>
        </div>
        <Panel pad={false}>
          {hot.length ? <ul className="divide-y divide-line">{hot.map(row)}</ul>
            : <p className="px-4 py-5 text-[13px] text-muted">Not set. Replies go from the cold mailbox that first wrote to the lead.</p>}
        </Panel>
        {hot.length > 1 && <p className="text-[12.5px] text-muted">{hot.find((m) => m.status === "active")?.address ?? hot[0].address} is used. The others are only used by campaigns that pick them.</p>}
      </section>
      <p className="text-[12.5px] text-faint">Passwords are encrypted and never shown again.</p>
      <MailboxDialog open={open} onClose={() => setOpen(false)} mailbox={editing} role={newRole} />
    </div>
  );
}

function SecurityTab({ first }: { first: boolean }) {
  const toast = useToast();
  const router = useRouter();
  const qc = useQueryClient();
  const { refresh } = useAuth();
  const [cur, setCur] = useState("");
  const [nw, setNw] = useState("");
  const [again, setAgain] = useState("");
  const mismatch = again.length > 0 && again !== nw;
  const change = useMutation({
    mutationFn: () => api.post("/settings/password", { current: cur, new: nw }),
    onSuccess: () => {
      toast.success("Password changed. Other devices are signed out.");
      setCur(""); setNw(""); setAgain("");
      qc.invalidateQueries({ queryKey: ["settings"] });
      refresh();
      if (first) router.replace("/overview");
    },
    onError: toast.error,
  });
  return (
    <div className="max-w-xl space-y-4">
      {first && <p className="rounded-[var(--radius-control)] bg-amber-tint px-3 py-2.5 text-[13px] text-amber">You signed in with the first password from the server. Set your own password now; the file with the first password is deleted when you do.</p>}
      <Panel title={<span className="flex items-center gap-2"><KeyRound className="size-4 text-muted" /> Change password</span>}>
        <form onSubmit={(e) => { e.preventDefault(); if (!mismatch) change.mutate(); }} className="space-y-3">
          <Field label="Current password" htmlFor="cur"><PasswordInput id="cur" autoComplete="current-password" required value={cur} onChange={(e) => setCur(e.target.value)} /></Field>
          <Field label="New password" htmlFor="new" hint="At least 10 characters."><PasswordInput id="new" autoComplete="new-password" required minLength={10} value={nw} onChange={(e) => setNw(e.target.value)} /></Field>
          <Field label="New password again" htmlFor="again" error={mismatch ? "The passwords don't match." : undefined}><PasswordInput id="again" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} /></Field>
          <Button type="submit" variant="primary" loading={change.isPending} disabled={!cur || nw.length < 10 || mismatch || !again}>Change password</Button>
        </form>
      </Panel>
      <Panel title="Sessions">
        <p className="text-[13px] text-muted">You stay signed in for 12 hours. Five wrong passwords in 15 minutes locks sign-in from that address for a while. Changing the password signs out every other device.</p>
      </Panel>
    </div>
  );
}

function SettingsInner() {
  const params = useSearchParams();
  const router = useRouter();
  const tab = TABS.some((t) => t.id === params.get("tab")) ? params.get("tab")! : "general";
  const first = params.get("first") === "1";
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["settings"], queryFn: () => api.get<SettingsData>("/settings") });
  const groups = useMemo(() => {
    const out: [string, KeyField[]][] = [];
    for (const k of data?.keys || []) {
      const g = out.find((x) => x[0] === k.group);
      if (g) g[1].push(k); else out.push([k.group, [k]]);
    }
    return out;
  }, [data]);
  const setupCount = groups.filter(([g, f]) => g !== "Optional" && f.some((x) => x.is_set)).length;

  return (
    <>
      <PageHeader title="Settings" description="Everything the agents use. Saved values override the server's .env and config file." />
      <Tabs value={tab} onChange={(id) => router.replace(`/settings?tab=${id}`)} tabs={TABS} />
      <div className="mt-5">
        {error ? <ErrorState error={error} retry={refetch} /> : isLoading || !data ? <SkeletonRows rows={8} /> : (
          tab === "security" ? <SecurityTab first={first || data.first_login} />
          : tab === "mailboxes" ? <MailboxesTab />
          : tab === "integrations" ? (
            <div className="space-y-4">
              <p className="flex items-center gap-2 text-[13px] text-muted"><PlugZap className="size-4" /> {setupCount} of {groups.filter(([g]) => g !== "Optional").length} required groups set up. Secrets are encrypted and never shown again after saving.</p>
              {groups.map(([g, f]) => <IntegrationGroup key={g} group={g} fields={f} />)}
            </div>
          ) : <BusinessForm key={tab} fields={BIZ_TAB[tab].map((p) => data.business.find((b) => b.path === p)).filter((b): b is BizField => !!b)} />
        )}
      </div>
    </>
  );
}

export default function SettingsPage() {
  return <Suspense fallback={<SkeletonRows rows={8} />}><SettingsInner /></Suspense>;
}
