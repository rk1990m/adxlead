"use client";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed, KeyRound, PlugZap, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button, ErrorState, Field, Input, PageHeader, Panel, PasswordInput, SkeletonRows, Switch, Tabs, Textarea, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { useAuth } from "@/components/providers";
import { IntegrationGroup, type KeyField } from "@/components/integration-group";
import Link from "next/link";
import { BulkEmailTab } from "@/components/bulk-email";

type BizField = { path: string; label: string; help: string; kind: "text" | "int" | "bool" | "csv" | "lines"; value: unknown };
type SettingsData = { keys: KeyField[]; business: BizField[]; first_login: boolean; autopilot_paused: boolean };

const TABS = [
  { id: "general", label: "Business" },
  { id: "sending", label: "Sending" },
  { id: "hunter", label: "Lead sources" },
  { id: "integrations", label: "Integrations" },
  { id: "bulk", label: "Bulk email" },
  { id: "security", label: "Security" },
];
const BIZ_TAB: Record<string, string[]> = {
  general: ["offer.sender_name", "offer.sender_title", "offer.booking_link", "offer.postal_address", "offer.call_to_action", "deals.max_extra_discount"],
  sending: ["autopilot", "sending.daily_limit", "offer.banned_phrases"],
  hunter: ["hunter.maps.niches", "hunter.maps.cities", "hunter.maps.scraper.concurrency", "hunter.job_boards.search_terms", "hunter.job_boards.countries"],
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
  useEffect(() => { if (params.get("tab") === "mailboxes") router.replace("/mailboxes"); }, [params, router]);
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
  const setupCount = groups.filter(([g, f]) => g !== "Optional" && g !== "Email" && g !== "Bulk email" && f.some((x) => x.is_set)).length;

  return (
    <>
      <PageHeader title="Settings" description="Everything the agents use. Saved values override the server's .env and config file." />
      <Tabs value={tab} onChange={(id) => router.replace(`/settings?tab=${id}`)} tabs={TABS} />
      <div className="mt-5">
        {error ? <ErrorState error={error} retry={refetch} /> : isLoading || !data ? <SkeletonRows rows={8} /> : (
          tab === "security" ? <SecurityTab first={first || data.first_login} />
          : tab === "bulk" ? <BulkEmailTab keys={data.keys.filter((k) => k.group === "Bulk email")} />
          : tab === "integrations" ? (
            <div className="space-y-4">
              <p className="flex items-center gap-2 text-[13px] text-muted"><PlugZap className="size-4" /> {setupCount} of {groups.filter(([g]) => g !== "Optional" && g !== "Email" && g !== "Bulk email").length} required groups set up. Secrets are encrypted and never shown again after saving.</p>
              {groups.filter(([g]) => g !== "Email" && g !== "Bulk email").map(([g, f]) => <IntegrationGroup key={g} group={g} fields={f} />)}
              <p className="text-[13px] text-muted">Email accounts are set up in <Link href="/mailboxes" className="font-medium text-pine underline underline-offset-2">Mailboxes</Link>.</p>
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
