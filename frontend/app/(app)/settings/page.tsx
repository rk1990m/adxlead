"use client";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed, KeyRound, PlugZap, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button, ErrorState, Field, Input, PageHeader, Panel, PasswordInput, SkeletonRows, Switch, Tabs, Textarea, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { TwoStepPanel } from "@/components/two-step";
import { DataTab, TeamTab } from "@/components/team-tab";
import { useAuth } from "@/components/providers";
import { IntegrationGroup, type KeyField } from "@/components/integration-group";
import { TelegramCard } from "@/components/booking-ui";
import Link from "next/link";
import { BulkEmailTab } from "@/components/bulk-email";
import { CrmTab } from "@/components/crm-tab";
import { CalendlyCard } from "@/components/calendly-card";
import { BusinessForm, type BizField } from "@/components/settings-form";

type SettingsData = { keys: KeyField[]; business: BizField[]; first_login: boolean; autopilot_paused: boolean };

const TABS = [
  { id: "general", label: "Your business" },
  { id: "integrations", label: "Integrations" },
  { id: "crm", label: "CRM" },
  { id: "bulk", label: "Bulk email" },
  { id: "security", label: "Security" },
  { id: "team", label: "Team", customers: true },
  { id: "data", label: "Your data", customers: true },
];
const BIZ_TAB: Record<string, string[]> = {
  general: ["offer.sender_name", "offer.sender_title", "offer.postal_address", "offer.brand_link", "offer.booking_link", "offer.call_to_action", "offer.banned_phrases", "deals.max_extra_discount"],
};
const PLATFORM_GROUPS = ["AI", "Optional", "SaaS billing", "AdxLead email", "Offsite backup", "Telegram bot", "Google Sheets", "Bulk email (Amazon SES)"];   // set by the platform owner in Admin, never by SaaS users
function SecurityTab({ first }: { first: boolean }) {
  const toast = useToast();
  const router = useRouter();
  const qc = useQueryClient();
  const { refresh, me } = useAuth();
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
      {me?.is_admin && <TwoStepPanel />}
      <Panel title="Sessions">
        <p className="text-[13px] text-muted">You stay signed in for 12 hours. Five wrong passwords in 15 minutes locks sign-in from that address for a while. Changing the password signs out every other device.</p>
      </Panel>
    </div>
  );
}

function SettingsInner() {
  const params = useSearchParams();
  const router = useRouter();
  const { me } = useAuth();
  const tabs = TABS.filter((t) => !("customers" in t) || (me?.workspace?.kind === "customer"));
  const tab = tabs.some((t) => t.id === params.get("tab")) ? params.get("tab")! : "general";
  useEffect(() => {    // old tabs moved: mailboxes to Mailboxes, lead targets to each campaign, sending to Mailboxes and the top bar
    const old = params.get("tab");
    if (old === "mailboxes" || old === "sending") router.replace("/mailboxes");
    else if (old === "hunter") router.replace("/campaigns");
  }, [params, router]);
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
  const shown = groups.filter(([g]) => !["Email", "Bulk email", ...PLATFORM_GROUPS].includes(g));
  const setupCount = shown.filter(([, f]) => f.some((x) => x.is_set)).length;

  return (
    <>
      <PageHeader title="Settings" description="Your business details, connections and login. Lead targets are set in each campaign; email accounts in Mailboxes." />
      <Tabs value={tab} onChange={(id) => router.replace(`/settings?tab=${id}`)} tabs={tabs.map(({ id, label }) => ({ id, label }))} />
      <div className="mt-5">
        {error ? <ErrorState error={error} retry={refetch} /> : isLoading || !data ? <SkeletonRows rows={8} /> : (
          tab === "security" ? <SecurityTab first={first || data.first_login} />
          : tab === "team" ? <TeamTab />
          : tab === "data" ? <DataTab canManage={me?.role === "owner"} />
          : tab === "crm" ? <CrmTab canManage={!me || me.role !== "member"} />
          : tab === "bulk" ? <BulkEmailTab keys={data.keys.filter((k) => k.group === "Bulk email")} />
          : tab === "integrations" ? (
            <div className="space-y-4">
              <p className="flex items-center gap-2 text-[13px] text-muted"><PlugZap className="size-4" /> {setupCount} of {shown.length} groups set up. Secrets are encrypted and never shown again after saving.</p>
              {shown.map(([g, f]) => <IntegrationGroup key={g} group={g} fields={f} />)}
              <TelegramCard />
              <CalendlyCard canManage={!me || me.role !== "member"} />
              <p className="text-[13px] text-muted">Email accounts are set up in <Link href="/mailboxes" className="font-medium text-pine underline underline-offset-2">Mailboxes</Link>.
                {me?.is_admin && <> AI keys and data keys are in <Link href="/admin" className="font-medium text-pine underline underline-offset-2">Admin</Link>.</>}</p>
            </div>
          ) : <BusinessForm key={tab} intro={<>The details of your business that every email uses: your name and title, your postal address (required in every cold email), your booking link. Each campaign can change them for its own offer. What you sell and who buys it is in each campaign.</>} fields={BIZ_TAB[tab].map((p) => data.business.find((b) => b.path === p)).filter((b): b is BizField => !!b)} />
        )}
      </div>
    </>
  );
}

export default function SettingsPage() {
  return <Suspense fallback={<SkeletonRows rows={8} />}><SettingsInner /></Suspense>;
}
