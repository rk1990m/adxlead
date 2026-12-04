"use client";
import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import type { Campaign } from "@/lib/campaigns";
import { Button, Checkbox, ErrorState, Field, Input, Panel, PasswordInput, Select, SkeletonRows, Switch, Textarea, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

type Main = Record<string, string>;
const lines = (v?: string[]) => (v || []).join("\n");
const split = (v: string) => v.split(/\n|,/).map((x) => x.trim()).filter(Boolean);

type Form = {
  name: string; status: "active" | "paused"; pricing: "cloudesk" | "none";
  company: string; website: string; one_liner: string; pitch: string; proof_points: string; sender_name: string; sender_title: string;
  booking_link: string; postal_address: string; call_to_action: string; banned_phrases: string;
  niches: string; cities: string; search_terms: string; countries: string; hiring_keywords: string; funding: boolean; agency_reviews: boolean;
  ideal_customer: string; min_score: string; d1: string; d2: string; d3: string; daily_limit: string;
  own_mailbox: boolean; from_name: string; from_email: string; smtp_host: string; smtp_port: string; smtp_user: string; smtp_password: string;
  imap_host: string; imap_port: string; clear_password: boolean;
};

function toForm(c?: Campaign): Form {
  const s = c?.settings || {}, o = s.offer || {}, h = s.hunter || {}, m = c?.mailbox;
  const d = s.sequence?.followup_days || [];
  return {
    name: c?.name || "", status: c?.status || "active", pricing: c?.pricing || "none",
    company: o.company || "", website: o.website || "", one_liner: o.one_liner || "", pitch: o.pitch || "", proof_points: lines(o.proof_points),
    sender_name: o.sender_name || "", sender_title: o.sender_title || "", booking_link: o.booking_link || "", postal_address: o.postal_address || "",
    call_to_action: o.call_to_action || "", banned_phrases: lines(o.banned_phrases),
    niches: lines(h.maps?.niches), cities: lines(h.maps?.cities), search_terms: lines(h.job_boards?.search_terms), countries: (h.job_boards?.countries || []).join(", "),
    hiring_keywords: lines(h.hiring?.keywords), funding: !!h.funding?.enabled, agency_reviews: !!h.agency_reviews?.enabled,
    ideal_customer: s.qualifier?.ideal_customer || "", min_score: s.qualifier?.min_score != null ? String(s.qualifier.min_score) : "",
    d1: d[0] ? String(d[0]) : "", d2: d[1] ? String(d[1]) : "", d3: d[2] ? String(d[2]) : "",
    daily_limit: s.sending?.daily_limit != null ? String(s.sending.daily_limit) : "",
    own_mailbox: !!m?.smtp_host, from_name: m?.from_name || "", from_email: m?.from_email || "", smtp_host: m?.smtp_host || "",
    smtp_port: m?.smtp_port || "", smtp_user: m?.smtp_user || "", smtp_password: "", imap_host: m?.imap_host || "", imap_port: m?.imap_port || "",
    clear_password: false,
  };
}

function toPayload(f: Form) {
  return {
    name: f.name, status: f.status, pricing: f.pricing,
    settings: {
      offer: { company: f.company, website: f.website, one_liner: f.one_liner, pitch: f.pitch, proof_points: f.proof_points.split("\n").map((x) => x.trim()).filter(Boolean),
        sender_name: f.sender_name, sender_title: f.sender_title, booking_link: f.booking_link, postal_address: f.postal_address,
        call_to_action: f.call_to_action, banned_phrases: f.banned_phrases.split("\n").map((x) => x.trim()).filter(Boolean) },
      hunter: { maps: { niches: split(f.niches), cities: f.cities.split("\n").map((x) => x.trim()).filter(Boolean) },
        job_boards: { search_terms: split(f.search_terms), countries: split(f.countries) },
        hiring: { keywords: split(f.hiring_keywords) }, funding: { enabled: f.funding }, agency_reviews: { enabled: f.agency_reviews } },
      qualifier: { ideal_customer: f.ideal_customer, min_score: f.min_score },
      sequence: { followup_days: f.d1 && f.d2 && f.d3 ? [f.d1, f.d2, f.d3] : [] },
      sending: { daily_limit: f.daily_limit },
    },
    mailbox: f.own_mailbox
      ? { from_name: f.from_name, from_email: f.from_email, smtp_host: f.smtp_host, smtp_port: f.smtp_port, smtp_user: f.smtp_user,
          smtp_password: f.smtp_password, imap_host: f.imap_host, imap_port: f.imap_port, clear_password: f.clear_password }
      : { from_name: f.from_name, from_email: "", smtp_host: "", clear_password: true },
  };
}

function Row({ label, hint, children, htmlFor }: { label: string; hint?: string; children: React.ReactNode; htmlFor?: string }) {
  return (
    <div className="grid gap-2 py-4 first:pt-0 last:pb-0 md:grid-cols-[240px_1fr] md:gap-6">
      <div><label htmlFor={htmlFor} className="text-[13px] font-medium">{label}</label>{hint && <p className="mt-0.5 text-[12.5px] text-muted">{hint}</p>}</div>
      <div className="max-w-xl">{children}</div>
    </div>
  );
}

function Editor() {
  const params = useSearchParams();
  const id = params.get("id");
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const list = useQuery({ queryKey: ["campaigns"], queryFn: () => api.get<{ items: Campaign[]; main: Main }>("/campaigns") });
  const camp = id ? list.data?.items.find((c) => String(c.id) === id) : undefined;
  const [f, setF] = useState<Form>(toForm());
  const [loadedFor, setLoadedFor] = useState<string | null>(null);
  useEffect(() => {
    if (list.data && loadedFor !== (id || "new")) { setF(toForm(camp)); setLoadedFor(id || "new"); }
  }, [list.data, camp, id, loadedFor]);

  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const isDefault = !!camp?.is_default;
  const main = list.data?.main || {};
  const ph = (k: string, fallback = "") => (isDefault && main[k] ? `From Settings: ${main[k]}` : fallback);

  const save = useMutation({
    mutationFn: () => (id ? api.patch<{ campaign: Campaign }>(`/campaigns/${id}`, toPayload(f)) : api.post<{ campaign: Campaign }>("/campaigns", toPayload(f))),
    onSuccess: (r) => {
      toast.success(id ? "Campaign saved." : "Campaign created.");
      qc.invalidateQueries({ queryKey: ["campaigns"] });
      qc.invalidateQueries({ queryKey: ["meta"] });
      setF((x) => ({ ...x, smtp_password: "", clear_password: false }));
      if (!id) router.replace(`/campaigns/edit?id=${r.campaign.id}`);
    },
    onError: toast.error,
  });
  const del = useMutation({
    mutationFn: () => api.del<{ moved: number }>(`/campaigns/${id}`),
    onSuccess: (r) => { toast.success(`Campaign deleted. ${r.moved} leads moved to the default campaign.`); qc.invalidateQueries({ queryKey: ["campaigns"] }); qc.invalidateQueries({ queryKey: ["meta"] }); router.replace("/campaigns"); },
    onError: toast.error,
  });
  const test = useMutation({
    mutationFn: () => api.post<{ message: string }>(`/campaigns/${id}/test-mailbox`),
    onSuccess: (r) => toast.success(r.message),
    onError: toast.error,
  });

  if (list.error) return <ErrorState error={list.error} retry={list.refetch} />;
  if (!list.data || loadedFor !== (id || "new")) return <SkeletonRows rows={10} />;
  if (id && !camp) return <ErrorState error={new Error("This campaign doesn't exist any more.")} />;
  const noOffer = !isDefault && !f.one_liner.trim();
  const noTargets = !isDefault && !(split(f.niches).length && f.cities.trim()) && !split(f.search_terms).length && !split(f.hiring_keywords).length && !f.funding && !f.agency_reviews;

  return (
    <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <Link href="/campaigns" className="mb-3 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft className="size-3.5" /> Campaigns</Link>
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-[22px] font-semibold tracking-[-0.015em]">{id ? camp!.name : "New campaign"}</h1>
          <p className="mt-1 max-w-[70ch] text-[13px] text-muted">
            {isDefault ? "Your first campaign. Leave a field empty to use your main Settings." :
              "A separate website or offer. Only your name and postal address come from Settings; everything else here belongs to this business."}
          </p>
        </div>
        {id && !isDefault && <Button type="button" variant="ghost" className="text-danger" icon={<Trash2 className="size-4" />} loading={del.isPending}
          onClick={async () => { if (await confirm({ title: `Delete ${camp!.name}?`, body: "Its leads move to the default campaign. Leads in an active conversation block the delete; pause the campaign instead.", confirm: "Delete campaign", danger: true })) del.mutate(); }}>Delete</Button>}
      </div>

      <div className="space-y-4">
        <Panel title="Basics"><div className="divide-y divide-line">
          <Row label="Campaign name" htmlFor="c-name" hint="Usually the business or website name."><Input id="c-name" required value={f.name} onChange={set("name")} placeholder="e.g. Rank Studio" /></Row>
          <Row label="Running" hint="Paused: no new searches or cold emails. Replies and proposals still go out.">
            <span className="flex items-center gap-2 text-[13px]"><Switch label="Running" checked={f.status === "active"} onChange={(v) => setF({ ...f, status: v ? "active" : "paused" })} />{f.status === "active" ? "Running" : "Paused"}</span>
          </Row>
          <Row label="Prices and proposals" htmlFor="c-pricing" hint="The proposal builder only knows the Cloudesk Work price list. Other campaigns send their own quote by email.">
            <Select id="c-pricing" value={f.pricing} onChange={set("pricing")}>
              <option value="none">No price list (no proposal builder)</option>
              <option value="cloudesk">Cloudesk Work price list</option>
            </Select>
          </Row>
        </div></Panel>

        <Panel title="What you sell">
          {noOffer && <p className="mb-4 rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-[13px] text-amber">Write the one-line offer. Emails for this campaign are built from it.</p>}
          <div className="divide-y divide-line">
            {!isDefault && <Row label="Company name in emails" htmlFor="c-company" hint="Leave empty to use the campaign name."><Input id="c-company" value={f.company} onChange={set("company")} placeholder={f.name} /></Row>}
            {isDefault && <Row label="Company name in emails" htmlFor="c-company"><Input id="c-company" value={f.company} onChange={set("company")} placeholder={ph("company")} /></Row>}
            <Row label="Website" htmlFor="c-site"><Input id="c-site" inputMode="url" value={f.website} onChange={set("website")} placeholder={ph("website", "https://yourbusiness.com")} /></Row>
            <Row label="Offer in one or two lines" htmlFor="c-one" hint="What you do and for whom. The agents only say what's written here.">
              <Textarea id="c-one" value={f.one_liner} onChange={set("one_liner")} placeholder={ph("one_liner", "Local SEO for physiotherapy clinics, paid monthly, no lock-in.")} className="min-h-20" />
            </Row>
            <Row label="Facts the agents may use" htmlFor="c-proof" hint="One per line. Nothing outside this list is claimed. No invented clients or results.">
              <Textarea id="c-proof" value={f.proof_points} onChange={set("proof_points")} placeholder={isDefault ? "From Settings" : "Monthly report on rankings and calls\nCancel any month"} className="min-h-24" />
            </Row>
            <Row label="Text on the audit report" htmlFor="c-pitch" hint="The paragraph under the findings on the public audit page. Empty: the offer line is used.">
              <Textarea id="c-pitch" value={f.pitch} onChange={set("pitch")} className="min-h-20" />
            </Row>
            <Row label="Call to action" htmlFor="c-cta"><Input id="c-cta" value={f.call_to_action} onChange={set("call_to_action")} placeholder={ph("call_to_action", "Open to a quick call this week?")} /></Row>
            <Row label="Booking link" htmlFor="c-book"><Input id="c-book" inputMode="url" value={f.booking_link} onChange={set("booking_link")} placeholder={ph("booking_link", "https://calendly.com/you/15min")} /></Row>
            <Row label="Your name and title" htmlFor="c-sender">
              <div className="grid gap-2 sm:grid-cols-2">
                <Input id="c-sender" aria-label="Your name" value={f.sender_name} onChange={set("sender_name")} placeholder={main.sender_name ? `From Settings: ${main.sender_name}` : "Your name"} />
                <Input aria-label="Your title" value={f.sender_title} onChange={set("sender_title")} placeholder={ph("sender_title", "e.g. Founder, Rank Studio")} />
              </div>
            </Row>
            <Row label="Postal address" htmlFor="c-addr" hint="Required at the bottom of every cold email."><Input id="c-addr" value={f.postal_address} onChange={set("postal_address")} placeholder={main.postal_address ? `From Settings: ${main.postal_address}` : ""} /></Row>
            <Row label="Extra banned phrases" htmlFor="c-ban" hint="One per line, added to the ones in Settings."><Textarea id="c-ban" value={f.banned_phrases} onChange={set("banned_phrases")} className="min-h-16" /></Row>
          </div>
        </Panel>

        <Panel title="Who to find">
          {noTargets && <p className="mb-4 rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-[13px] text-amber">Nothing set up yet, so the Lead Hunter won&apos;t search for this campaign. You can still add or import leads by hand.</p>}
          {isDefault && <p className="mb-4 text-[13px] text-muted">Empty fields use the lead sources in Settings.</p>}
          <div className="divide-y divide-line">
            <Row label="Google Maps" hint="Business types and cities, one per line. Both are needed.">
              <div className="grid gap-2 sm:grid-cols-2">
                <Textarea aria-label="Business types" value={f.niches} onChange={set("niches")} placeholder={"physiotherapist\nchiropractor"} className="min-h-24" />
                <Textarea aria-label="Cities" value={f.cities} onChange={set("cities")} placeholder={"Leeds, UK\nAustin, TX"} className="min-h-24" />
              </div>
            </Row>
            <Row label="Job boards" hint="Companies posting these jobs. Countries as codes: US, GB, AU.">
              <div className="grid gap-2 sm:grid-cols-[1fr_140px]">
                <Textarea aria-label="Job search terms" value={f.search_terms} onChange={set("search_terms")} placeholder="marketing manager" className="min-h-16" />
                <Input aria-label="Countries" value={f.countries} onChange={set("countries")} placeholder="US, GB" />
              </div>
            </Row>
            <Row label="Hiring posts" hint="Remote-job boards and Hacker News, matched on these words." htmlFor="c-hire">
              <Input id="c-hire" value={f.hiring_keywords} onChange={set("hiring_keywords")} placeholder="seo, content" />
            </Row>
            {!isDefault && <Row label="Other sources">
              <div className="space-y-2">
                <Checkbox label="Funding news (startups that just raised)" checked={f.funding} onChange={(e) => setF({ ...f, funding: e.target.checked })} />
                <Checkbox label="Agency review CSVs from your import folder" checked={f.agency_reviews} onChange={(e) => setF({ ...f, agency_reviews: e.target.checked })} />
              </div>
            </Row>}
            <Row label="Ideal customer" htmlFor="c-ideal" hint="Claude uses this to decide who is a fit.">
              <Textarea id="c-ideal" value={f.ideal_customer} onChange={set("ideal_customer")} placeholder={isDefault ? "From Settings" : "Independent clinics with 1-3 locations. Not hospital groups."} className="min-h-20" />
            </Row>
            <Row label="Minimum audit score" htmlFor="c-min"><div className="w-28"><Input id="c-min" type="number" min={0} max={100} value={f.min_score} onChange={set("min_score")} placeholder="30" /></div></Row>
          </div>
        </Panel>

        <Panel title="Emails"><div className="divide-y divide-line">
          <Row label="Days between follow-ups" hint="After email 1, follow-up 1 and follow-up 2. Leave all empty for the Settings value.">
            <div className="flex items-center gap-2">{(["d1", "d2", "d3"] as const).map((k) => <div key={k} className="w-20"><Input aria-label={k} type="number" min={1} max={60} value={f[k]} onChange={set(k)} placeholder={{ d1: "3", d2: "4", d3: "7" }[k]} /></div>)}</div>
          </Row>
          <Row label="Daily email limit" htmlFor="c-limit" hint={f.own_mailbox ? "How many cold emails this mailbox sends a day, after warm-up." : "Only used with its own mailbox. On the main mailbox, the limit in Settings is shared by all campaigns."}>
            <div className="w-28"><Input id="c-limit" type="number" min={1} max={500} value={f.daily_limit} onChange={set("daily_limit")} placeholder="40" disabled={!f.own_mailbox} /></div>
          </Row>
        </div></Panel>

        <Panel title="Mailbox" action={id && f.own_mailbox && camp?.mailbox.smtp_host ? <Button type="button" size="sm" loading={test.isPending} onClick={() => test.mutate()}>Test sign-in</Button> : undefined}>
          <div className="mb-4 inline-flex rounded-[var(--radius-control)] border border-line p-0.5">
            {[[false, "Main mailbox"], [true, "Its own mailbox"]].map(([v, l]) => (
              <button key={String(v)} type="button" aria-pressed={f.own_mailbox === v} onClick={() => setF({ ...f, own_mailbox: v as boolean })}
                className={cx("rounded px-3 py-1 text-[13px] font-medium", f.own_mailbox === v ? "bg-ink text-white" : "text-muted hover:text-ink")}>{l as string}</button>
            ))}
          </div>
          <p className="mb-4 max-w-[70ch] text-[13px] text-muted">
            {f.own_mailbox ? "Sending from this business's own domain is better for delivery. Replies to this mailbox are read too." :
              "Emails go from the mailbox in Settings. You can still change the name people see."}
          </p>
          <div className="divide-y divide-line">
            <Row label="From name" htmlFor="m-name"><Input id="m-name" value={f.from_name} onChange={set("from_name")} placeholder="e.g. Asha from Rank Studio" /></Row>
            {f.own_mailbox && <>
              <Row label="From address" htmlFor="m-from" hint="Usually the same as the login."><Input id="m-from" type="email" value={f.from_email} onChange={set("from_email")} /></Row>
              <Row label="SMTP server and port" htmlFor="m-host">
                <div className="grid grid-cols-[1fr_96px] gap-2"><Input id="m-host" required value={f.smtp_host} onChange={set("smtp_host")} placeholder="smtp.gmail.com" /><Input aria-label="SMTP port" value={f.smtp_port} onChange={set("smtp_port")} placeholder="587" /></div>
              </Row>
              <Row label="Login" htmlFor="m-user"><Input id="m-user" required autoComplete="off" value={f.smtp_user} onChange={set("smtp_user")} /></Row>
              <Row label="App password" htmlFor="m-pass" hint={camp?.mailbox.password_unreadable ? "The saved password can't be read. Enter it again." : camp?.mailbox.password_set ? "Saved. Leave empty to keep it." : "Encrypted when saved, never shown again."}>
                <PasswordInput id="m-pass" autoComplete="new-password" value={f.smtp_password} onChange={set("smtp_password")} />
              </Row>
              <Row label="IMAP server and port" htmlFor="m-imap" hint="For reading replies. Empty: guessed from the SMTP server.">
                <div className="grid grid-cols-[1fr_96px] gap-2"><Input id="m-imap" value={f.imap_host} onChange={set("imap_host")} placeholder="imap.gmail.com" /><Input aria-label="IMAP port" value={f.imap_port} onChange={set("imap_port")} placeholder="993" /></div>
              </Row>
            </>}
          </div>
        </Panel>
      </div>

      <div className="sticky bottom-0 mt-4 flex items-center justify-end gap-2 bg-canvas/90 py-3 backdrop-blur">
        <Link href="/campaigns"><Button type="button">Cancel</Button></Link>
        <Button type="submit" variant="primary" loading={save.isPending}>{id ? "Save campaign" : "Create campaign"}</Button>
      </div>
    </form>
  );
}

export default function CampaignEditPage() {
  return <Suspense fallback={<SkeletonRows rows={10} />}><Editor /></Suspense>;
}
