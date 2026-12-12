"use client";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed, KeyRound, PlugZap, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button, ErrorState, Field, Input, PageHeader, PasswordInput, SkeletonRows, Switch, Tabs, Textarea, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { TwoStepPanel } from "@/components/two-step";
import { DataTab, TeamTab } from "@/components/team-tab";
import { useAuth } from "@/components/providers";
import { KeyUsagePanel } from "@/components/key-usage";
import { IntegrationGroup, type KeyField } from "@/components/integration-group";
import { TelegramCard } from "@/components/booking-ui";
import Link from "next/link";
import { BulkEmailTab } from "@/components/bulk-email";
import { CrmTab } from "@/components/crm-tab";
import { CalendlyCard } from "@/components/calendly-card";
import { BusinessForm, type BizField, type BizSection } from "@/components/settings-form";
import { FoldPanel } from "@/components/ui/fold";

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
const BIZ_SECTIONS: BizSection[] = [
  { id: "settings:biz-sender", title: "Who the emails come from", defaultOpen: true, paths: ["offer.sender_name", "offer.sender_title", "offer.postal_address"],
    guide: {
      what: "Your name, title and postal address are printed in every email you send, so people know a real person and a real business is writing.",
      steps: [
        "Your name in emails: your name as you sign an email, for example Priya Sharma.",
        "Your title: your role and business, for example Founder, Sharma Exports.",
        "Postal address: your business address with city and country. It must be in every cold email by law, so cold emails don't go out without it.",
      ],
      note: "A campaign can use a different name or address for its own offer. Empty fields in a campaign use these.",
    } },
  { id: "settings:biz-links", title: "Links and the next step", paths: ["offer.brand_link", "offer.booking_link", "offer.call_to_action"],
    guide: {
      what: "Where people go when they click your business name or say yes, and the one thing your first email asks them to do.",
      steps: [
        "Link your business name to: your website address, starting with https://. Leave it empty to use your main website.",
        "Calendly link: the page where people book a call with you (Calendly, Google Calendar appointment page, or any booking page), starting with https://.",
        "Call to action: the last line of your first email, in plain words, for example \"Would a 15-minute call this week help?\"",
      ],
      note: "All three are optional. With no booking link, interested leads are asked for a time that suits them.",
    } },
  { id: "settings:biz-rules", title: "Words to avoid and discounts", paths: ["offer.banned_phrases", "deals.max_extra_discount"],
    guide: {
      what: "Limits the agents always follow when they write emails and proposals for you.",
      steps: [
        "Banned phrases: words or sentences you never want in your emails, one per line.",
        "Max extra discount %: the most the agents may offer on top of your normal discounts. Write 0 to never offer extra discount.",
      ],
      note: "Banned phrases are private: they are saved only in your account. Only the account owner can change the discount limit.",
    } },
];
const BIZ_PATHS = BIZ_SECTIONS.flatMap((x) => x.paths);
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
      <FoldPanel id="settings:password" defaultOpen forceOpen={first} title={<span className="inline-flex items-center gap-2"><KeyRound className="size-4 text-muted" /> Change password</span>}
        guide={{ what: "Set a new password for your own login.", steps: ["Type the password you use now.", "Type a new password of at least 10 characters, then type it again."], note: "Changing it signs you out on every other device." }}>
        <form onSubmit={(e) => { e.preventDefault(); if (!mismatch) change.mutate(); }} className="space-y-3">
          <Field label="Current password" htmlFor="cur"><PasswordInput id="cur" autoComplete="current-password" required value={cur} onChange={(e) => setCur(e.target.value)} /></Field>
          <Field label="New password" htmlFor="new" hint="At least 10 characters."><PasswordInput id="new" autoComplete="new-password" required minLength={10} value={nw} onChange={(e) => setNw(e.target.value)} /></Field>
          <Field label="New password again" htmlFor="again" error={mismatch ? "The passwords don't match." : undefined}><PasswordInput id="again" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} /></Field>
          <Button type="submit" variant="primary" loading={change.isPending} disabled={!cur || nw.length < 10 || mismatch || !again}>Change password</Button>
        </form>
      </FoldPanel>
      {me?.is_admin && <TwoStepPanel />}
      <FoldPanel id="settings:sessions" title="Sessions">
        <p className="text-[13px] text-muted">Nothing to fill here. You stay signed in for 12 hours. Five wrong passwords in 15 minutes locks sign-in from that address for a while. Changing the password signs out every other device.</p>
      </FoldPanel>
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
  const shown = groups.filter(([g]) => !["Email", "Bulk email", ...PLATFORM_GROUPS].includes(g) && !(me?.is_admin && g === "Lead data keys"));   // the owner sets lead data keys in Admin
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
              <p className="flex items-center gap-2 text-[13px] text-muted"><PlugZap className="size-4" /> {setupCount} of {shown.length} groups set up. Click a heading to open it and see how to fill it. Secrets are encrypted and never shown again after saving.</p>
              {shown.map(([g, f]) => <IntegrationGroup key={g} group={g} fields={f} collapsible />)}
              {shown.some(([g]) => g === "Lead data keys") && <KeyUsagePanel />}
              <TelegramCard />
              <CalendlyCard canManage={!me || me.role !== "member"} />
              <p className="text-[13px] text-muted">Email accounts are set up in <Link href="/mailboxes" className="font-medium text-pine underline underline-offset-2">Mailboxes</Link>.
                {me?.is_admin && <> AI keys and data keys are in <Link href="/admin" className="font-medium text-pine underline underline-offset-2">Admin</Link>.</>}</p>
            </div>
          ) : <BusinessForm key={tab} sections={BIZ_SECTIONS} intro={<>The details of your business that every email uses. Click a heading to open it; each one says what to fill. What you sell and who buys it is set in each campaign.</>} fields={BIZ_PATHS.map((p) => data.business.find((b) => b.path === p)).filter((b): b is BizField => !!b)} />
        )}
      </div>
    </>
  );
}

export default function SettingsPage() {
  return <Suspense fallback={<SkeletonRows rows={8} />}><SettingsInner /></Suspense>;
}
