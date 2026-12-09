"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, ChevronDown, Circle, Globe, Plus, Sparkles, Trash2, Upload, X } from "lucide-react";
import { api } from "@/lib/api";
import { fileProblem } from "@/lib/format";
import { CampaignLogo } from "@/components/campaign-logo";
import type { BusinessProfile, Campaign, Mailbox, CampaignsResponse, Formats, GoalOption, InboundSettings, Interest, PlaybookDraft, PriceItem, ProfileResponse, ReplyMode, Words } from "@/lib/campaigns";
import { Badge, Button, Checkbox, Field, Input, Panel, PasswordInput, Select, Textarea, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { HealthTag } from "@/components/mailbox-health";
import { InterestPanel, emptyInterest } from "@/components/interest-panel";
import { InboundPanel } from "@/components/inbound-panel";
import { FormatsPanel, emptyFormats } from "@/components/formats-panel";
import { DemandHints } from "@/components/demand";
import { SalesPlanPanel } from "@/components/sales-plan-panel";
import { LinkDns } from "@/components/integration-group";

const lines = (v?: string[]) => (v || []).join("\n");
const split = (v: string) => v.split(/\n|,/).map((x) => x.trim()).filter(Boolean);
const plural = (n: number, one: string, many: string) => (n ? `${n} ${n === 1 ? one : many}` : "");
const byLine = (v: string) => v.split("\n").map((x) => x.trim()).filter(Boolean);

type Form = {
  name: string; pricing: "cloudesk" | "list" | "none"; mode: "settings" | "auto" | "manual"; currency: string;
  website: string; company: string; one_liner: string; pitch: string; proof_points: string; sender_name: string; sender_title: string;
  booking_link: string; postal_address: string; call_to_action: string; banned_phrases: string; brand_link: string;
  price_list: PriceItem[];
  provider: string; link_url: string; instructions: string; razorpay_key_id: string; razorpay_key_secret: string; stripe_secret: string; stripe_webhook_secret: string; razorpay_webhook_secret: string;
  markets: string; niches: string; cities: string; search_terms: string; countries: string; hiring_keywords: string; funding: boolean; agency_reviews: boolean;
  ideal_customer: string; min_score: string; d1: string; d2: string;
  mailbox_ids: number[]; from_name: string; checks: string[]; reply_mailbox_ids: number[]; window: string; gap_minutes: string; verify_strict: boolean; link_domain: string; daily_leads: string; daily_auto: boolean;
  pb_type: string; contact_roles: string; angle: string; report: boolean; answers: BusinessProfile;
  interest: Interest;
  words: Partial<Words>;
  goal: string;
  inbound: InboundSettings;
  formats: Formats;
  ex_presets: string[]; ex_words: string;
};
const ANSWER_KEYS = ["customers", "deal_size", "regions", "buyers", "not_fit", "when_needed"] as const;

function toForm(c: Campaign | undefined, defaultMode: Form["mode"]): Form {
  const s = c?.settings || {}, o = s.offer || {}, h = s.hunter || {}, p = c?.payment;
  const d = s.sequence?.followup_days || [];
  return {
    name: c?.name || "", pricing: c?.pricing || "none", mode: c?.mode || defaultMode, currency: c?.currency || "USD",
    website: o.website || "", company: o.company || "", one_liner: o.one_liner || "", pitch: o.pitch || "", proof_points: lines(o.proof_points),
    sender_name: o.sender_name || "", sender_title: o.sender_title || "", booking_link: o.booking_link || "", postal_address: o.postal_address || "",
    call_to_action: o.call_to_action || "", banned_phrases: lines(o.banned_phrases), brand_link: o.brand_link || "",
    price_list: (c?.price_list || []).map((i) => ({ ...i })),
    provider: p?.provider || "", link_url: p?.link_url || "", instructions: p?.instructions || "", razorpay_key_id: p?.razorpay_key_id || "",
    razorpay_key_secret: "", stripe_secret: "", stripe_webhook_secret: "", razorpay_webhook_secret: "",
    markets: "", niches: lines(h.maps?.niches), cities: lines(h.maps?.cities), search_terms: lines(h.job_boards?.search_terms),
    countries: (h.job_boards?.countries || []).join(", "), hiring_keywords: lines(h.hiring?.keywords), funding: !!h.funding?.enabled,
    agency_reviews: !!h.agency_reviews?.enabled, ideal_customer: s.qualifier?.ideal_customer || "",
    min_score: s.qualifier?.min_score != null ? String(s.qualifier.min_score) : "",
    d1: d[0] ? String(d[0]) : "", d2: d.length ? String(d[d.length - 1]) : "",
    mailbox_ids: c?.mailbox_ids || [], from_name: s.sending?.from_name || "", checks: s.auditor?.checks || [],
    daily_leads: h.daily_leads ? String(h.daily_leads) : "", daily_auto: !!h.daily_auto, window: s.sending?.window || "morning", gap_minutes: s.sending?.gap_minutes ? String(s.sending.gap_minutes) : "3", verify_strict: !!s.sending?.verify_strict, link_domain: s.sending?.link_domain || "",
    reply_mailbox_ids: s.sending?.reply_mailbox_ids?.length ? s.sending.reply_mailbox_ids : s.sending?.reply_mailbox_id ? [s.sending.reply_mailbox_id] : [],
    pb_type: c?.playbook?.type || "", contact_roles: lines(c?.playbook?.contact_roles), angle: c?.playbook?.angle || "",
    report: c?.playbook ? !!c.playbook.report : false, answers: { ...(c?.profile || {}) },
    interest: emptyInterest(s.interest),
    words: { ...(s.words || {}) },
    goal: s.goal || "",
    inbound: { reply_mode: "first10", direct_proposal: false, form_link: "", address: "", ...(s.inbound || {}) },
    formats: emptyFormats(s.formats),
    ex_presets: [...(s.exclude?.presets || [])], ex_words: (s.exclude?.words || []).join("\n"),
  };
}

function toPayload(f: Form) {
  return {
    name: f.name, pricing: f.pricing, mode: f.mode, currency: f.currency, mailbox_ids: f.mailbox_ids,
    price_list: f.pricing === "list" ? f.price_list.filter((i) => i.name.trim()) : f.price_list.filter((i) => i.name.trim() && i.price !== ""),
    payment: { provider: f.pricing === "none" ? "" : f.provider, link_url: f.link_url, instructions: f.instructions,
      razorpay_key_id: f.razorpay_key_id, razorpay_key_secret: f.razorpay_key_secret, stripe_secret: f.stripe_secret,
      stripe_webhook_secret: f.stripe_webhook_secret, razorpay_webhook_secret: f.razorpay_webhook_secret },
    settings: {
      offer: { company: f.company, website: f.website, one_liner: f.one_liner, pitch: f.pitch, proof_points: byLine(f.proof_points),
        sender_name: f.sender_name, sender_title: f.sender_title, booking_link: f.booking_link, postal_address: f.postal_address,
        call_to_action: f.call_to_action, banned_phrases: byLine(f.banned_phrases), brand_link: f.brand_link },
      hunter: { maps: { niches: split(f.niches), cities: byLine(f.cities) }, job_boards: { search_terms: split(f.search_terms), countries: split(f.countries) },
        hiring: { keywords: split(f.hiring_keywords) }, funding: { enabled: f.funding }, agency_reviews: { enabled: f.agency_reviews }, daily_leads: f.daily_auto ? "0" : f.daily_leads || "0", daily_auto: f.daily_auto },
      qualifier: { ideal_customer: f.ideal_customer, min_score: f.min_score },
      sequence: { followup_days: f.d1 && f.d2 ? [f.d1, f.d2] : [] },
      sending: { from_name: f.from_name, reply_mailbox_ids: f.reply_mailbox_ids, window: f.window, gap_minutes: f.gap_minutes || "3", verify_strict: f.verify_strict, link_domain: f.link_domain.trim() },
      auditor: { checks: f.checks },
      interest: f.interest,
      words: f.words,
      goal: f.goal || null,
      inbound: f.inbound,
      formats: f.formats,
      exclude: { presets: f.ex_presets, words: split(f.ex_words) },
    },
    ...(f.pb_type ? { playbook: { type: f.pb_type, contact_roles: byLine(f.contact_roles), angle: f.angle, report: f.report, buyer: f.ideal_customer } } : {}),
    profile: { what_you_sell: f.one_liner, website: f.website, ...Object.fromEntries(ANSWER_KEYS.map((k) => [k, f.answers[k] || ""])) },
  };
}

/** The business's own domain from a web address or email: "https://www.shop.co.uk/x" -> "shop.co.uk". */
export function baseDomain(v: string): string {
  let host = (v || "").trim().toLowerCase();
  if (host.includes("@")) host = host.split("@").pop() || "";
  host = host.replace(/^https?:\/\//, "").split(/[/?#:]/)[0].replace(/^www\./, "");
  const parts = host.split(".").filter(Boolean);
  if (parts.length < 2) return "";
  const two = parts.slice(-2).join(".");
  return /^(co|com|org|net|ac|gov|edu)\.[a-z]{2}$/.test(two) && parts.length > 2 ? parts.slice(-3).join(".") : two;
}

function Row({ label, hint, children, htmlFor }: { label: string; hint?: string; children: React.ReactNode; htmlFor?: string }) {
  return (
    <div className="grid gap-2 py-4 first:pt-0 last:pb-0 md:grid-cols-[230px_1fr] md:gap-6">
      <div><label htmlFor={htmlFor} className="text-[13px] font-medium">{label}</label>{hint && <p className="mt-0.5 text-[12.5px] text-muted">{hint}</p>}</div>
      <div className="min-w-0 max-w-2xl">{children}</div>
    </div>
  );
}

export function Choice({ on, onClick, title, body }: { on: boolean; onClick: () => void; title: string; body: string }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={on}
      className={cx("rounded-[var(--radius-control)] border p-3 text-left transition-colors", on ? "border-pine bg-pine-tint/50" : "border-line hover:border-line-strong")}>
      <span className="flex items-center justify-between gap-2 text-[13.5px] font-medium">{title}{on && <Check className="size-4 text-pine" />}</span>
      <span className="mt-0.5 block text-[12.5px] text-muted">{body}</span>
    </button>
  );
}

/** Optional fields stay folded away so each page shows only what matters first. */
function More({ label, children, defaultOpen = false }: { label: string; children: React.ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="mt-4 border-t border-line pt-3">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between gap-3 rounded-[var(--radius-control)] py-1.5 text-left text-[13.5px] font-medium text-ink hover:text-pine">
        {label}<ChevronDown className={cx("size-4 shrink-0 text-muted transition-transform duration-200 motion-reduce:transition-none", open && "rotate-180")} />
      </button>
      {open && <div className="mt-3 animate-[fade_.2s_ease-out] divide-y divide-line motion-reduce:animate-none">{children}</div>}
    </div>
  );
}

/** Chips: type and press Enter (or a comma, when allowed) to add; Backspace or x to remove. Value is newline-joined. */
const EXCLUDE_PRESETS: [string, string][] = [
  ["government", "Government bodies and public agencies"],
  ["education", "Universities, colleges and schools"],
  ["junior", "Junior, intern, student or graduate roles"],
  ["recruiters", "Recruitment and staffing agencies"],
];

function TagInput({ value, onChange, label, placeholder, commas = true }: { value: string; onChange: (v: string) => void; label: string; placeholder?: string; commas?: boolean }) {
  const tags = value.split("\n").map((t) => t.trim()).filter(Boolean);
  const [draft, setDraft] = useState("");
  const add = (raw: string) => {
    const parts = raw.split(commas ? /[\n,]/ : /\n/).map((t) => t.trim()).filter(Boolean);
    if (parts.length) onChange([...new Set([...tags, ...parts])].join("\n"));
    setDraft("");
  };
  return (
    <div className="flex min-h-10 flex-wrap items-center gap-1.5 rounded-[var(--radius-control)] border border-line-strong bg-surface px-2 py-1.5 focus-within:border-pine focus-within:ring-2 focus-within:ring-pine/20">
      {tags.map((t) => (
        <span key={t} className="inline-flex items-center gap-1 rounded bg-pine-tint py-0.5 pl-2 pr-1 text-[13px] text-pine-deep">
          {t}<button type="button" aria-label={`Remove ${t}`} onClick={() => onChange(tags.filter((x) => x !== t).join("\n"))}
            className="grid size-4 place-items-center rounded text-pine hover:bg-pine/15"><X className="size-3" /></button>
        </span>
      ))}
      <input aria-label={label} value={draft} placeholder={tags.length ? "Add more" : placeholder}
        onChange={(e) => { const v = e.target.value; if (commas && v.includes(",")) add(v); else setDraft(v); }}
        onKeyDown={(e) => {
          if (e.key === "Enter") { e.preventDefault(); add(draft); }
          else if (e.key === "Backspace" && !draft && tags.length) onChange(tags.slice(0, -1).join("\n"));
        }}
        onBlur={() => draft && add(draft)}
        onPaste={(e) => { const t = e.clipboardData.getData("text"); if (t.includes("\n")) { e.preventDefault(); add(t); } }}
        className="min-w-[9rem] flex-1 bg-transparent px-1 py-0.5 text-[14px] outline-none placeholder:text-faint" />
    </div>
  );
}

const STEPS = [
  { id: "business", label: "Your business" },
  { id: "customers", label: "Prices and who buys" },
  { id: "sending", label: "Sending" },
];

export function CampaignForm({ data, campaign }: { data: CampaignsResponse; campaign?: Campaign }) {
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const wizard = !campaign;
  const isDefault = !!campaign?.is_default;
  const [step, setStep] = useState(0);
  const [f, setF] = useState<Form>(() => toForm(campaign, isDefault ? "settings" : "manual"));
  const fileRef = useRef<HTMLInputElement>(null);
  const topRef = useRef<HTMLDivElement>(null);
  useEffect(() => { setF(toForm(campaign, isDefault ? "settings" : "manual")); }, [campaign, isDefault]);

  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setF((x) => ({ ...x, [k]: e.target.value }));
  const main = data.main;
  const ph = (k: string, fallback = "") => (isDefault && main[k] ? `From Settings: ${main[k]}` : fallback);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["campaigns"] }); qc.invalidateQueries({ queryKey: ["meta"] }); };

  const prof = useQuery({ queryKey: ["profile"], queryFn: () => api.get<ProfileResponse>("/profile") });
  useEffect(() => {   // answers given for an earlier campaign are reused, never asked again
    const p = prof.data?.profile;
    if (p) setF((x) => ({ ...x, answers: { ...p, ...Object.fromEntries(Object.entries(x.answers).filter(([, v]) => v)) } }));
  }, [prof.data]);
  const [questions, setQuestions] = useState<{ id: string; question: string }[] | null>(null);
  const draft = useMutation({
    mutationFn: () => api.post<PlaybookDraft>("/campaigns/playbook-draft", { website: f.website, one_liner: f.one_liner || main.one_liner, profile: f.answers }),
    onSuccess: (r) => {
      const groupChecks = (data.checks?.groups && r.checks.flatMap((g) => data.checks!.groups[g] || [])) || [];
      setF((x) => ({ ...x, pb_type: r.playbook.type, contact_roles: r.playbook.contact_roles.join("\n"), angle: r.playbook.angle,
        report: r.playbook.report, ideal_customer: r.ideal_customer || x.ideal_customer, checks: groupChecks.length ? groupChecks : x.checks,
        niches: r.sources.maps && r.targets.niches.length ? r.targets.niches.join("\n") : r.sources.maps ? x.niches : "",
        cities: r.targets.cities.length ? r.targets.cities.join("\n") : x.cities,
        search_terms: r.sources.job_boards && r.targets.job_terms.length ? r.targets.job_terms.join("\n") : r.sources.job_boards ? x.search_terms : "",
        hiring_keywords: r.sources.hiring && r.targets.hiring_keywords.length ? r.targets.hiring_keywords.join(", ") : r.sources.hiring ? x.hiring_keywords : "",
        funding: !!r.sources.funding, agency_reviews: !!r.sources.agency_reviews,
        answers: { ...x.answers, ...Object.fromEntries(Object.entries(r.known).filter(([k]) => !x.answers[k as keyof BusinessProfile])) } }));
      setQuestions(r.questions);
      toast.success(r.questions.length ? "Draft ready. Answer the questions below to make it sharper." : "Draft ready. Check it and change anything that doesn't fit.");
    },
    onError: toast.error,
  });
  const pickType = (t: string) => {
    const pt = prof.data?.types[t];
    if (!pt) return;
    const groupChecks = data.checks ? pt.checks.flatMap((g) => data.checks!.groups[g] || []) : [];
    setF((x) => ({ ...x, pb_type: t, contact_roles: x.contact_roles || pt.contact_roles.join("\n"), angle: x.angle || pt.angle, report: pt.report,
      ideal_customer: x.ideal_customer || pt.buyer, checks: groupChecks.length ? groupChecks : x.checks,
      funding: pt.sources.funding ? true : x.funding, agency_reviews: pt.sources.agency_reviews ? true : x.agency_reviews }));
  };

  const importSite = useMutation({
    mutationFn: () => api.post<{ company: string; website: string; one_liner: string; proof_points: string[]; call_to_action: string; ideal_customer: string;
      currency: string; price_list: PriceItem[]; targets: { niches?: string[]; job_terms?: string[] }; source: string[]; used_ai: boolean; warning?: string }>(
      "/campaigns/import-website", { url: f.website }),
    onSuccess: (r) => {
      setF((x) => ({
        ...x, website: r.website || x.website, name: x.name || r.company, company: r.company || x.company, one_liner: r.one_liner || x.one_liner,
        proof_points: r.proof_points.length ? r.proof_points.join("\n") : x.proof_points, call_to_action: r.call_to_action || x.call_to_action,
        ideal_customer: r.ideal_customer || x.ideal_customer, currency: r.price_list.length ? r.currency : x.currency,
        price_list: r.price_list.length ? r.price_list : x.price_list, pricing: r.price_list.length && x.pricing === "none" ? "list" : x.pricing,
        niches: r.targets?.niches?.length ? r.targets.niches.join("\n") : x.niches,
        search_terms: r.targets?.job_terms?.length ? r.targets.job_terms.join("\n") : x.search_terms,
      }));
      toast.success(r.warning || (r.used_ai
        ? `Read ${r.source.length} page${r.source.length === 1 ? "" : "s"}${r.price_list.length ? ` and found ${r.price_list.length} prices` : ""}. Check everything before saving.`
        : "Filled in the name and description. AI reading of offers and prices is not available right now, so add those yourself."));
    },
    onError: toast.error,
  });
  const upload = useMutation({
    mutationFn: (file: File) => { const fd = new FormData(); fd.append("file", file); return api.upload<{ items: PriceItem[] }>("/campaigns/parse-price-list", fd); },
    onSuccess: (r) => { setF((x) => ({ ...x, pricing: "list", price_list: r.items })); toast.success(`${r.items.length} items loaded. Check them, then save.`); },
    onError: toast.error,
  });
  const save = useMutation({
    mutationFn: (start: boolean) => campaign
      ? api.patch<{ campaign: Campaign }>(`/campaigns/${campaign.id}`, toPayload(f))
      : api.post<{ campaign: Campaign }>("/campaigns", { ...toPayload(f), status: start ? "active" : undefined }),
    onSuccess: (r, start) => {
      refresh();
      setF((x) => ({ ...x, razorpay_key_secret: "", stripe_secret: "", stripe_webhook_secret: "", razorpay_webhook_secret: "" }));
      if (campaign) { toast.success("Campaign saved."); return; }
      toast.success(start ? `${r.campaign.name} is running.` : `${r.campaign.name} created. Start it from the list when you're ready.`);
      router.replace("/campaigns");
    },
    onError: toast.error,
  });
  const testPay = useMutation({ mutationFn: () => api.post<{ message: string }>(`/campaigns/${campaign!.id}/test-payment`), onSuccess: (r) => toast.success(r.message), onError: toast.error });
  const del = useMutation({
    mutationFn: () => api.del<{ moved: number }>(`/campaigns/${campaign!.id}`),
    onSuccess: (r) => { toast.success(`Campaign deleted. ${r.moved} leads moved to the default campaign.`); refresh(); router.replace("/campaigns"); },
    onError: toast.error,
  });

  const setItem = (i: number, k: keyof PriceItem, v: string) => setF((x) => ({ ...x, price_list: x.price_list.map((it, j) => (j === i ? { ...it, [k]: v } : it)) }));
  const noTargets = !(split(f.niches).length && f.cities.trim()) && !split(f.search_terms).length && !split(f.hiring_keywords).length && !f.funding && !f.agency_reviews;
  const stepProblem = (n: number): string | null => {
    if (n === 0 && !f.name.trim()) return "Give the campaign a name.";
    if (n === 0 && !isDefault && !f.one_liner.trim()) return "Write what you sell in one or two lines.";
    if (n === 1 && f.pricing === "list" && !f.price_list.some((i) => i.name.trim() && String(i.price).trim() !== "")) return "Add at least one item with a price, or choose no price list.";
    if (n === 1 && f.provider === "link" && !f.link_url.startsWith("https://")) return "The payment link must start with https://";
    if (n === 1 && f.provider === "manual" && !f.instructions.trim()) return "Write how the client should pay.";
    if (n === 1 && f.provider === "stripe" && !f.stripe_secret && !campaign?.payment.stripe_secret_set) return "Add the Stripe secret key.";
    if (n === 2 && f.interest.mode === "booking" && !f.interest.booking.weekdays.length) return "Pick at least one day when people can book a call.";
    if (n === 2 && f.interest.mode === "booking" && f.interest.booking.end <= f.interest.booking.start) return "Booking hours: the end time must be after the start time.";
    if (n === 2 && f.interest.mode === "booking" && f.interest.booking.meeting_link && !f.interest.booking.meeting_link.startsWith("https://")) return "The call link must start with https://";
    if (n === 2 && f.interest.mode === "link" && !f.booking_link.startsWith("https://")) return "Add your booking link (https://...).";
    if (n === 1 && f.provider === "razorpay" && !isDefault && (!f.razorpay_key_id || (!f.razorpay_key_secret && !campaign?.payment.razorpay_secret_set))) return "Add the Razorpay Key ID and Key Secret.";
    return null;
  };
  const go = (n: number) => {
    if (wizard) for (let i = 0; i < n; i++) { const p = stepProblem(i); if (p && n > step) { setStep(i); toast.error(new Error(p)); return; } }
    setStep(n);
    topRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const show = (n: number) => step === n;
  const boxes = data.mailboxes.filter((b) => b.role !== "replies");            // cold email mailboxes
  const hotBoxes = data.mailboxes.filter((b) => b.role === "replies");
  const hotChoices = [...hotBoxes, ...boxes.filter((b) => f.reply_mailbox_ids.includes(b.id))];   // an older pick of a cold one stays visible
  const chosenHot = f.reply_mailbox_ids.length ? hotChoices.filter((b) => f.reply_mailbox_ids.includes(b.id)) : hotBoxes.filter((b) => b.status === "active");
  const defaultBoxes = boxes.some((b) => b.is_main) ? boxes.filter((b) => b.is_main) : boxes.filter((b) => b.status === "active");
  const chosenBoxes = f.mailbox_ids.length ? boxes.filter((b) => f.mailbox_ids.includes(b.id)) : defaultBoxes;
  const site = baseDomain(f.website);
  // a mailbox of another business picked here: warn, don't block (some people keep one shared mailbox on purpose)
  const otherBoxes = site ? [...chosenBoxes, ...chosenHot].filter((b, i, all) => all.findIndex((x) => x.id === b.id) === i)
    .filter((b) => { const d = baseDomain(b.address || b.from_email || ""); return d && d !== site; }) : [];
  const linkSite = baseDomain(f.link_domain);

  const items = f.price_list.filter((i) => i.name.trim()).length;
  const summary: { label: string; value: React.ReactNode; done: boolean; step: number }[] = [
    { label: "Business", value: f.name || "Not named yet", done: !!f.name.trim(), step: 0 },
    { label: "Offer", value: f.one_liner || (isDefault ? "From Settings" : "Not written yet"), done: !!f.one_liner.trim() || isDefault, step: 0 },
    { label: "Prices", value: f.pricing === "list" ? `${items} item${items === 1 ? "" : "s"} in ${f.currency}` : f.pricing === "cloudesk" ? "Cloudesk Work price list" : "No price list", done: f.pricing !== "list" || items > 0, step: 1 },
    { label: "Payment", value: f.pricing === "none" ? "Not needed" : ({ razorpay: "Razorpay", stripe: "Stripe", link: "Payment link", manual: "Bank transfer", none: "No payment step", "": isDefault ? "As in Settings" : "Not chosen" } as Record<string, string>)[f.provider], done: f.pricing === "none" || !!f.provider || isDefault, step: 1 },
    { label: "Who buys", value: f.pb_type && prof.data?.types[f.pb_type] ? prof.data.types[f.pb_type].label.split(" (")[0] + (noTargets ? ", no sources yet" : "") : noTargets ? "Nothing yet" : [plural(split(f.niches).length, "business type", "business types"), plural(byLine(f.cities).length, "city", "cities"), plural(split(f.search_terms).length, "job title", "job titles")].filter(Boolean).join(", ") || "Set up", done: !noTargets, step: 1 },
    { label: "Mailboxes", value: chosenBoxes.map((b) => b.label).join(", ") || "None", done: chosenBoxes.length > 0, step: 2 },
    { label: "Email formats", value: f.formats.items.length ? `${f.formats.items.length} format${f.formats.items.length === 1 ? "" : "s"}${f.formats.approved ? ", approved" : ", not approved"}` : "AI writes each email", done: !f.formats.items.length || f.formats.approved, step: 2 },
    { label: "Interested leads", value: ({ booking: "Booking page", link: "Own booking link", ask_time: "Ask for a time", email_only: "Email only" } as Record<string, string>)[f.interest.mode || campaign?.interest_effective || (f.booking_link.startsWith("https://") ? "link" : "ask_time")], done: true, step: 2 },
    { label: "Mode", value: f.mode === "auto" ? "Autopilot" : f.mode === "manual" ? "Manual approval" : "As in Settings", done: true, step: 2 },
  ];
  const summaryList = (
    <ul className="space-y-0.5">
      {summary.map((r) => (
        <li key={r.label}>
          <button type="button" onClick={() => go(r.step)} className="flex w-full gap-2.5 rounded-[var(--radius-control)] px-1.5 py-1.5 text-left hover:bg-canvas">
            {r.done ? <Check className="mt-0.5 size-4 shrink-0 text-pine" /> : <Circle className="mt-0.5 size-4 shrink-0 text-line-strong" />}
            <span className="min-w-0"><span className="block text-[12px] text-muted">{r.label}</span><span className={cx("block truncate text-[13px]", !r.done && "text-muted")}>{r.value}</span></span>
          </button>
        </li>
      ))}
    </ul>
  );

  return (
    <form onSubmit={(e) => { e.preventDefault(); if (!wizard) save.mutate(false); }}>
      <div ref={topRef} className="scroll-mt-20" />
      <Link href="/campaigns" className="mb-3 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft className="size-3.5" /> Campaigns</Link>
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-[22px] font-semibold tracking-[-0.015em]">{campaign ? campaign.name : "Create a campaign"}</h1>
          <p className="mt-1 max-w-[72ch] text-[13px] text-muted">
            {wizard ? "One campaign for each website or offer you sell. Fill it from your website, then check and edit everything."
              : isDefault ? "Your first campaign. Empty fields use your main Settings."
              : "Only your name and postal address come from Settings; everything else belongs to this business."}
          </p>
        </div>
        {campaign && !isDefault && <Button type="button" variant="ghost" className="text-danger" icon={<Trash2 className="size-4" />} loading={del.isPending}
          onClick={async () => { if (await confirm({ title: `Delete ${campaign.name}?`, body: "Its leads move to the default campaign. Leads in an active conversation block the delete; stop the campaign instead.", confirm: "Delete campaign", danger: true })) del.mutate(); }}>Delete</Button>}
      </div>

      {(
        <ol className="mb-5 grid grid-cols-3 gap-2" aria-label={wizard ? "Steps" : "Sections"}>
          {STEPS.map((s, n) => (
            <li key={s.id}>
              <button type="button" onClick={() => go(n)} aria-current={step === n ? "step" : undefined}
                className={cx("w-full border-t-[3px] pt-2 text-left text-[12.5px] font-medium", n < step ? "border-pine text-pine" : n === step ? "border-ink text-ink" : "border-line text-muted hover:text-ink")}>
                <span className="num mr-1">{n + 1}</span>{s.label}
              </button>
            </li>
          ))}
        </ol>
      )}

      <div className={cx("grid gap-5", wizard && "lg:grid-cols-[minmax(0,1fr)_280px]")}>
      <div key={step} className="min-w-0 animate-[fade_.25s_ease-out] space-y-4 motion-reduce:animate-none">
        {show(0) && <Panel title="Your business">
          <div className="mb-5 rounded-[var(--radius-control)] border border-line bg-canvas p-3">
            <label htmlFor="c-site" className="text-[13px] font-medium">Your website</label>
            <p className="text-[12.5px] text-muted">We read the home page and the pricing, services and about pages, then fill in this campaign. Nothing is saved until you save.</p>
            <div className="mt-2 flex flex-col gap-2 sm:flex-row">
              <div className="min-w-0 flex-1"><Input id="c-site" inputMode="url" value={f.website} onChange={set("website")} placeholder={ph("website", "yourbusiness.com")} /></div>
              <Button type="button" icon={<Globe className="size-4" />} loading={importSite.isPending} disabled={!f.website.trim()} onClick={() => importSite.mutate()}>Fill from website</Button>
            </div>
          </div>
          <div className="divide-y divide-line">
            <Row label="Campaign name" htmlFor="c-name" hint="Usually the business or website name."><Input id="c-name" required value={f.name} onChange={set("name")} placeholder="e.g. Rank Studio" /></Row>
            <Row label="Offer in one or two lines" htmlFor="c-one" hint="What you do and for whom. The agents only say what's written here.">
              <Textarea id="c-one" value={f.one_liner} onChange={set("one_liner")} placeholder={ph("one_liner", "Local SEO for physiotherapy clinics, paid monthly, no lock-in.")} className="min-h-20" />
            </Row>
          </div>
          <More label="More details: facts, booking link, signature (optional)">
            <Row label="Company name in emails" htmlFor="c-company" hint={isDefault ? undefined : "Empty: the campaign name."}><Input id="c-company" value={f.company} onChange={set("company")} placeholder={isDefault ? ph("company") : f.name} /></Row>
            <Row label="Facts the agents may use" htmlFor="c-proof" hint="One per line. Nothing outside this list is claimed, and no clients or results are invented.">
              <Textarea id="c-proof" value={f.proof_points} onChange={set("proof_points")} placeholder={isDefault ? "From Settings" : "Monthly report on rankings and calls\nCancel any month"} className="min-h-24" />
            </Row>
            <Row label="Text on the audit report" htmlFor="c-pitch" hint="Shown under the findings on the public audit page. Empty: the offer line."><Textarea id="c-pitch" value={f.pitch} onChange={set("pitch")} className="min-h-16" /></Row>
            <Row label="Call to action" htmlFor="c-cta"><Input id="c-cta" value={f.call_to_action} onChange={set("call_to_action")} placeholder={ph("call_to_action", "Open to a quick call this week?")} /></Row>
            <Row label="Your name and title" htmlFor="c-sender">
              <div className="grid gap-2 sm:grid-cols-2">
                <Input id="c-sender" aria-label="Your name" value={f.sender_name} onChange={set("sender_name")} placeholder={main.sender_name ? `From Settings: ${main.sender_name}` : "Your name"} />
                <Input aria-label="Your title" value={f.sender_title} onChange={set("sender_title")} placeholder={ph("sender_title", "e.g. Founder, Rank Studio")} />
              </div>
            </Row>
            <Row label="Postal address" htmlFor="c-addr" hint="Required at the bottom of every cold email."><Input id="c-addr" value={f.postal_address} onChange={set("postal_address")} placeholder={main.postal_address ? `From Settings: ${main.postal_address}` : ""} /></Row>
            <Row label="Link your business name to" htmlFor="c-brand" hint="Your business name becomes a link in every email. Empty: this campaign's website. Starts with https://."><Input id="c-brand" value={f.brand_link} onChange={set("brand_link")} placeholder={main.brand_link ? `From Settings: ${main.brand_link}` : "https://www.yourbusiness.com"} /></Row>
            <Row label="Extra banned phrases" htmlFor="c-ban" hint="One per line, added to the ones in Settings."><Textarea id="c-ban" value={f.banned_phrases} onChange={set("banned_phrases")} className="min-h-14" /></Row>
          </More>
        </Panel>}

        {show(1) && <Panel title="Prices and payment">
          <div className="grid gap-2 sm:grid-cols-3">
            <Choice on={f.pricing === "list"} onClick={() => setF({ ...f, pricing: "list" })} title="My price list" body="Proposals are built from your items, with a payment link." />
            <Choice on={f.pricing === "none"} onClick={() => setF({ ...f, pricing: "none" })} title="No price list" body="You send your own quote by email." />
            {(isDefault || campaign?.pricing === "cloudesk") && <Choice on={f.pricing === "cloudesk"} onClick={() => setF({ ...f, pricing: "cloudesk" })} title="Cloudesk Work price list" body="Roles, packages and all Cloudesk Work discounts." />}
          </div>

          {f.pricing === "list" && (
            <div className="mt-5">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-[13.5px] font-semibold">Price list</h3>
                <div className="flex flex-wrap items-center gap-2">
                  <div className="w-28"><Select aria-label="Currency" value={f.currency} onChange={set("currency")}>{data.currencies.map((c) => <option key={c}>{c}</option>)}</Select></div>
                  <input ref={fileRef} type="file" accept=".xlsx,.csv" className="hidden" onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (!file) return; const bad = fileProblem(file, [".xlsx", ".csv"], 2); if (bad) toast.error(bad); else upload.mutate(file); }} />
                  <Button type="button" size="sm" icon={<Upload className="size-3.5" />} loading={upload.isPending} onClick={() => fileRef.current?.click()}>Upload Excel or CSV</Button>
                </div>
              </div>
              <p className="mb-3 text-[12.5px] text-muted">Columns we understand: name, price, billing (one-time, hourly, weekly, monthly, yearly), description. Excel (.xlsx, no macros) or CSV, up to 2 MB; files are checked for viruses first. Or fill it from your website above.</p>
              <div className="overflow-x-auto rounded-[var(--radius-control)] border border-line">
                <table className="w-full min-w-[640px] text-[13px]">
                  <thead className="bg-canvas text-[12px] text-muted"><tr>
                    <th className="px-2 py-2 text-left font-medium">Item</th><th className="w-28 px-2 py-2 text-left font-medium">Price ({f.currency})</th>
                    <th className="w-36 px-2 py-2 text-left font-medium">Billing</th><th className="px-2 py-2 text-left font-medium">Description</th><th className="w-10" /></tr></thead>
                  <tbody className="divide-y divide-line">
                    {f.price_list.map((it, i) => (
                      <tr key={i}>
                        <td className="p-1.5"><Input aria-label={`Item ${i + 1} name`} value={it.name} onChange={(e) => setItem(i, "name", e.target.value)} /></td>
                        <td className="p-1.5"><Input aria-label={`Item ${i + 1} price`} inputMode="decimal" value={String(it.price)} onChange={(e) => setItem(i, "price", e.target.value)} /></td>
                        <td className="p-1.5"><Select aria-label={`Item ${i + 1} billing`} value={it.billing} onChange={(e) => setItem(i, "billing", e.target.value)}>
                          {Object.entries(data.billing).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></td>
                        <td className="p-1.5"><Input aria-label={`Item ${i + 1} description`} value={it.description} onChange={(e) => setItem(i, "description", e.target.value)} /></td>
                        <td className="p-1.5"><Button type="button" variant="ghost" size="sm" aria-label={`Remove item ${i + 1}`} icon={<Trash2 className="size-3.5" />}
                          onClick={() => setF((x) => ({ ...x, price_list: x.price_list.filter((_, j) => j !== i) }))} /></td>
                      </tr>
                    ))}
                    {!f.price_list.length && <tr><td colSpan={5} className="px-3 py-6 text-center text-muted">No items yet. Add one, upload a file, or fill from your website.</td></tr>}
                  </tbody>
                </table>
              </div>
              <Button type="button" size="sm" variant="ghost" className="mt-2" icon={<Plus className="size-3.5" />}
                onClick={() => setF((x) => ({ ...x, price_list: [...x.price_list, { name: "", price: "", billing: "one_time", description: "" }] }))}>Add item</Button>
              {data.max_extra_discount > 0 && <p className="mt-1 text-[12.5px] text-muted">On a proposal you can give up to {data.max_extra_discount}% off (set in Settings).</p>}
            </div>
          )}

          {f.pricing !== "none" && (
            <div className="mt-6 border-t border-line pt-5">
              <h3 className="text-[13.5px] font-semibold">How clients pay</h3>
              <p className="mb-3 text-[12.5px] text-muted">Razorpay and Stripe mark the deal won when the client pays, and charge weekly, monthly or yearly items automatically as a subscription. With a link or bank transfer you press Mark as paid, and the client gets a reminder email before each next payment.</p>
              <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-5">
                {isDefault && <Choice on={f.provider === ""} onClick={() => setF({ ...f, provider: "" })} title="As in Settings" body="Razorpay keys from Integrations." />}
                <Choice on={f.provider === "razorpay"} onClick={() => setF({ ...f, provider: "razorpay" })} title="Razorpay" body="Your own Razorpay keys." />
                <Choice on={f.provider === "stripe"} onClick={() => setF({ ...f, provider: "stripe" })} title="Stripe" body="Your Stripe secret key." />
                <Choice on={f.provider === "link"} onClick={() => setF({ ...f, provider: "link" })} title="My payment link" body="PayPal, Wise, your checkout page." />
                <Choice on={f.provider === "manual"} onClick={() => setF({ ...f, provider: "manual" })} title="Bank transfer" body="Instructions on the proposal." />
                {!isDefault && <Choice on={f.provider === "" || f.provider === "none"} onClick={() => setF({ ...f, provider: "none" })} title="No payment step" body="Proposal only." />}
              </div>
              <div className="mt-4 max-w-xl space-y-3">
                {f.provider === "razorpay" && <>
                  <Field label="Key ID" htmlFor="p-rk" hint={isDefault ? "Empty: the key in Settings." : undefined}><Input id="p-rk" autoComplete="off" value={f.razorpay_key_id} onChange={set("razorpay_key_id")} placeholder="rzp_live_..." /></Field>
                  <Field label="Key Secret" htmlFor="p-rs" hint={campaign?.payment.razorpay_secret_set ? "Saved. Leave empty to keep it." : "Encrypted when saved, never shown again."}><PasswordInput id="p-rs" autoComplete="new-password" value={f.razorpay_key_secret} onChange={set("razorpay_key_secret")} /></Field>
                </>}
                {f.provider === "stripe" && <Field label="Secret key" htmlFor="p-ss" hint={campaign?.payment.stripe_secret_set ? "Saved. Leave empty to keep it." : "Dashboard, Developers, API keys. A restricted key with Payment Links and Checkout access works."}>
                  <PasswordInput id="p-ss" autoComplete="new-password" value={f.stripe_secret} onChange={set("stripe_secret")} placeholder="sk_live_..." /></Field>}
                {f.provider === "link" && <Field label="Payment page" htmlFor="p-link"><Input id="p-link" inputMode="url" value={f.link_url} onChange={set("link_url")} placeholder="https://paypal.me/yourbusiness" /></Field>}
                {f.provider === "manual" && <Field label="How to pay" htmlFor="p-ins" hint="Shown on the proposal and in the email."><Textarea data-private="" id="p-ins" value={f.instructions} onChange={set("instructions")} className="min-h-24" placeholder={"Bank: ...\nAccount name: ...\nIBAN / account number: ..."} /></Field>}
                {(f.provider === "stripe" || f.provider === "razorpay") && <WebhookSetup provider={f.provider} campaign={campaign}
                  value={f.provider === "stripe" ? f.stripe_webhook_secret : f.razorpay_webhook_secret}
                  onChange={(v) => setF((x) => (f.provider === "stripe" ? { ...x, stripe_webhook_secret: v } : { ...x, razorpay_webhook_secret: v }))} />}
                {campaign && ["razorpay", "stripe"].includes(f.provider) && (campaign.payment.provider === f.provider) &&
                  <Button type="button" size="sm" loading={testPay.isPending} onClick={() => testPay.mutate()}>Test saved keys</Button>}
              </div>
            </div>
          )}
        </Panel>}

        {show(1) && (campaign?.id
          ? <SalesPlanPanel campaignId={campaign.id} />
          : <Panel title="Sales plan"><p className="text-[13px] text-muted">Save the campaign first to build its sales plan.</p></Panel>)}

        {show(1) && <Panel title="Who buys from you">
          <div className="mb-5 rounded-[var(--radius-control)] border border-line bg-canvas p-3">
            <p className="text-[13px] font-medium">Let AI set this up from your website</p>
            <p className="text-[12.5px] text-muted">It reads your site and your answers, then fills in who buys, how to spot them, where to find them and who to write to. You check and change it.</p>
            <div className="mt-2"><Button type="button" icon={<Sparkles className="size-4" />} loading={draft.isPending} onClick={() => draft.mutate()} disabled={!(f.one_liner || main.one_liner)}>Draft who buys from you</Button></div>
          </div>
          {prof.data && <div className="mb-4">
            <p className="mb-2 text-[13px] font-medium">What you sell</p>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {(prof.data.order || Object.keys(prof.data.types)).map((id) => [id, prof.data!.types[id]] as const).filter(([, t]) => t).map(([id, t]) => (
                <button key={id} type="button" onClick={() => pickType(id)} aria-pressed={f.pb_type === id}
                  className={cx("rounded-[var(--radius-control)] border px-3 py-2 text-left text-[13px] focus-visible:outline-2 focus-visible:outline-pine",
                    f.pb_type === id ? "border-pine bg-pine-tint" : "border-line hover:border-pine")}>{t.label}</button>
              ))}
            </div>
          </div>}
          <AnswerBox questions={questions || prof.data?.questions || []} answers={f.answers} onChange={(a) => setF((x) => ({ ...x, answers: a }))} />
          <div className="divide-y divide-line">
            <Row label="Who to write to" hint="Job titles of the person who decides. Press Enter after each.">
              <TagInput label="Who to write to" commas={false} value={f.contact_roles} onChange={(v) => setF((x) => ({ ...x, contact_roles: v }))} placeholder="e.g. Founder" />
            </Row>
            <Row label="First line of the email" htmlFor="c-angle" hint="What the email opens with. Best: the reason they need you now.">
              <Textarea id="c-angle" value={f.angle} onChange={set("angle")} placeholder="e.g. Open with the developer role they are hiring for." className="min-h-16" />
            </Row>
            <Row label="Website report"><Checkbox label="Link a free report about their website in the first email" checked={f.report} onChange={(e) => setF((x) => ({ ...x, report: e.target.checked }))} /></Row>
          </div>
          {noTargets && <p className="mb-4 rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-[13px] text-amber">Nothing set up yet, so the Lead Hunter won&apos;t search for this campaign. You can still add or import leads by hand.</p>}
          <div className="divide-y divide-line">
            <Row label="Business types" hint="Searched on Google Maps. Type one and press Enter.">
              <TagInput label="Business types" value={f.niches} onChange={(v) => setF((x) => ({ ...x, niches: v }))} placeholder="e.g. physiotherapist" />
            </Row>
            {campaign?.id && <DemandHints campaignId={campaign.id} have={split(f.niches)} onAdd={(b) => setF((x) => ({ ...x, niches: [...split(x.niches), b].join("\n") }))} />}
            <Row label="Cities" hint="Press Enter after each city.">
              <TagInput label="Cities" commas={false} value={f.cities} onChange={(v) => setF((x) => ({ ...x, cities: v }))} placeholder="e.g. Leeds, UK" />
            </Row>
            <Row label="Ideal customer" htmlFor="c-ideal" hint="Claude uses this to decide who is a fit.">
              <Textarea id="c-ideal" value={f.ideal_customer} onChange={set("ideal_customer")} placeholder={isDefault ? "From Settings" : "Independent clinics with 1-3 locations. Not hospital groups."} className="min-h-20" />
            </Row>
            <Row label="Never email these" hint="Leads that match are skipped, even on autopilot, and their waiting emails are cancelled.">
              <div className="space-y-3">
                <div className="grid gap-2 sm:grid-cols-2">
                  {EXCLUDE_PRESETS.map(([id, text]) => (
                    <label key={id} className="flex items-start gap-2 text-[13.5px]">
                      <input type="checkbox" className="mt-1" checked={f.ex_presets.includes(id)}
                        onChange={(e) => setF((x) => ({ ...x, ex_presets: e.target.checked ? [...x.ex_presets, id] : x.ex_presets.filter((p) => p !== id) }))} />
                      {text}
                    </label>
                  ))}
                </div>
                <TagInput label="Never email these" commas={false} value={f.ex_words} onChange={(v) => setF((x) => ({ ...x, ex_words: v }))}
                  placeholder="e.g. careers@, .gov, Maximus, internship" />
                <p className="text-[12px] text-muted">Your own words are checked against the company name, email, website and the job they're hiring for. careers@ means that inbox; .gov means websites and emails ending in .gov.</p>
              </div>
            </Row>
          </div>
          {data.checks && <AuditChecks checks={data.checks} value={f.checks} onChange={(v) => setF((x) => ({ ...x, checks: v }))} />}
          <div className="divide-y divide-line">
            <Row label="New leads per day" htmlFor="c-daily" hint="Every morning, while the campaign runs, it searches until it has this many new leads (or its searches run out).">
              <div className="space-y-2">
                <Checkbox label="As many as my mailboxes can email (recommended)" checked={f.daily_auto} onChange={(e) => setF((x) => ({ ...x, daily_auto: e.target.checked }))} />
                {f.daily_auto ? <p className="text-[12.5px] text-muted">Keeps about two days of first emails waiting, based on the daily limit of this campaign&apos;s mailboxes and how many leads usually pass the checks. Add mailboxes and it finds more.</p>
                  : <Input id="c-daily" type="number" inputMode="numeric" min={0} max={2000} value={f.daily_leads} onChange={set("daily_leads")} placeholder="Empty: one normal search a day" className="max-w-64" />}
              </div>
            </Row>
          </div>
          <More label="More sources: job boards, hiring posts, funding news">
            <Row label="Job boards" hint="Companies posting these jobs. Countries as codes: US, GB, AU.">
              <div className="grid gap-2 sm:grid-cols-[1fr_140px]">
                <TagInput label="Job search terms" value={f.search_terms} onChange={(v) => setF((x) => ({ ...x, search_terms: v }))} placeholder="e.g. marketing manager" />
                <Input aria-label="Countries" value={f.countries} onChange={set("countries")} placeholder="US, GB" />
              </div>
            </Row>
            <Row label="Hiring posts" hint="Remote-job boards and Hacker News, matched on these words."><TagInput label="Hiring keywords" value={f.hiring_keywords.split(/,\s*/).join("\n")} onChange={(v) => setF((x) => ({ ...x, hiring_keywords: v.split("\n").join(", ") }))} placeholder="e.g. seo" /></Row>
            {!isDefault && <Row label="Other sources"><div className="space-y-2">
              <Checkbox label="Funding news (startups that just raised)" checked={f.funding} onChange={(e) => setF({ ...f, funding: e.target.checked })} />
              <Checkbox label="Agency review CSVs from your import folder" checked={f.agency_reviews} onChange={(e) => setF({ ...f, agency_reviews: e.target.checked })} />
            </div></Row>}
            <Row label="Minimum audit score" htmlFor="c-min"><div className="w-28"><Input id="c-min" type="number" min={0} max={100} value={f.min_score} onChange={set("min_score")} placeholder="30" /></div></Row>
          </More>
        </Panel>}

        {show(2) && <Panel title="Mailboxes" action={<Link href="/mailboxes" className="text-[13px] font-medium text-pine underline underline-offset-2">Add or edit mailboxes</Link>}>
          <p className="mb-4 max-w-[72ch] text-[13px] text-muted">Email accounts are set up once in Mailboxes (left menu). Here you only pick which ones this campaign uses, so each campaign or business can have its own.</p>
          <BoxPicker title="Cold email mailboxes" hint="Pick one or more. Cold emails are spread across them, each within its own daily limit; a lead always hears from the same one."
            items={boxes} chosen={chosenBoxes} perDay
            onToggle={(id, on) => setF((x) => { const cur = x.mailbox_ids.length ? x.mailbox_ids : defaultBoxes.map((m) => m.id);
              return { ...x, mailbox_ids: on ? [...new Set([...cur, id])] : cur.filter((i) => i !== id) }; })}
            empty="No cold email mailbox yet. Add one in Mailboxes to send cold emails." />
          {!chosenBoxes.length && boxes.length > 0 && <p className="mt-2 text-[13px] text-danger">Pick at least one cold email mailbox, or this campaign can&apos;t send.</p>}
          {chosenBoxes.some((b) => b.is_main) && (
            <div className="mt-4 max-w-md"><Field label="From name on the main mailbox" htmlFor="c-from" hint="What people see for this campaign, e.g. Asha from Rank Studio.">
              <Input id="c-from" value={f.from_name} onChange={set("from_name")} placeholder={main.sender_name || ""} /></Field></div>
          )}
          <div className="mt-4 grid max-w-xl gap-3 sm:grid-cols-2">
            <Field label="When cold emails go" htmlFor="c-window" hint="In each lead's own time zone, on weekdays.">
              <Select id="c-window" value={f.window} onChange={set("window")}>
                <option value="morning">Their morning, 9:00 to 11:30</option>
                <option value="workday">Their working day, 9:00 to 17:30</option>
              </Select>
            </Field>
            <Field label="Minutes between emails" htmlFor="c-gap" hint="From each mailbox. 3 or more looks like a person writing.">
              <Input id="c-gap" type="number" inputMode="numeric" min={1} max={30} value={f.gap_minutes} onChange={set("gap_minutes")} />
            </Field>
          </div>
          <div className="mt-3"><Checkbox label="Only email addresses the email checker confirmed (fewer leads, fewer bounces)" checked={f.verify_strict}
            onChange={(e) => setF((x) => ({ ...x, verify_strict: e.target.checked }))} /></div>
          <div className="mt-6">
            <BoxPicker title="Hot leads emails" hint="When someone replies, answers, proposals and payment emails come from these, in the same thread. With more than one, new hot leads are shared between them and each lead keeps the person who first answered. They never send this campaign's cold emails."
              items={hotChoices} chosen={chosenHot}
              onToggle={(id, on) => setF((x) => { const cur = x.reply_mailbox_ids.length ? x.reply_mailbox_ids : hotBoxes.filter((b) => b.status === "active").map((b) => b.id);
                return { ...x, reply_mailbox_ids: on ? [...new Set([...cur, id])] : cur.filter((i) => i !== id) }; })}
              empty="No hot leads email yet. Replies go from the cold mailbox that first wrote to the lead. Add one in Mailboxes, Hot leads email." />
            {hotChoices.length > 0 && !chosenHot.length && <p className="mt-2 text-[12.5px] text-muted">None picked: replies go from the cold mailbox that first wrote to the lead.</p>}
            {chosenHot.some((b) => b.role !== "replies") && <p className="mt-2 text-[12.5px] text-amber">A cold email mailbox is picked for hot leads. In this campaign it answers hot leads only.</p>}
          </div>
          {otherBoxes.length > 0 && (
            <p role="status" className="mt-3 max-w-[72ch] rounded-[var(--radius-control)] border border-amber/40 bg-amber-tint px-3 py-2 text-[12.5px] text-amber">
              {otherBoxes.map((b) => b.address || b.from_email).join(", ")} {otherBoxes.length > 1 ? "are" : "is"} not on {site}, this campaign&apos;s website.
              People will get this business&apos;s emails from another domain, which confuses them and spam filters. Pick a mailbox on {site} unless you share one on purpose.
            </p>)}
          <More label="Follow-up timing">
            <Row label="Days before each follow-up" hint="Two follow-ups: days after email 1, then days after the follow-up. Empty: 3 and 7.">
              <div className="flex items-center gap-2">{(["d1", "d2"] as const).map((k) => <div key={k} className="w-20"><Input aria-label={k === "d1" ? "Days to the follow-up" : "Days to the last follow-up"} type="number" min={1} max={60} value={f[k]} onChange={set(k)} placeholder={{ d1: "3", d2: "7" }[k]} /></div>)}</div>
            </Row>
          </More>
        </Panel>}

        {show(2) && <Panel title="Links in emails">
          <p className="mb-3 max-w-[72ch] text-[13px] text-muted">Unsubscribe, report, proposal, payment and booking links in this campaign&apos;s emails open on this address.
            Running another business on its own domain? Give it its own, e.g. https://link.{site || "yourbusiness.com"}. Empty: the Public address in Settings, Integrations.</p>
          <div className="max-w-md"><Field label="Link address" htmlFor="c-linkdomain" hint="Optional. On this business's own domain.">
            <Input id="c-linkdomain" inputMode="url" value={f.link_domain} onChange={set("link_domain")} placeholder={`https://link.${site || "yourbusiness.com"}`} /></Field></div>
          {f.link_domain.trim() && site && linkSite && linkSite !== site && (
            <p className="mt-2 text-[12.5px] text-amber">{linkSite} is not this campaign&apos;s website ({site}). Links on another business&apos;s domain look odd to people and to spam filters.</p>)}
          {campaign && (campaign.settings.sending?.link_domain || "") === f.link_domain.trim() && f.link_domain.trim()
            ? <LinkDns campaignId={campaign.id} />
            : f.link_domain.trim() ? <p className="mt-2 text-[12.5px] text-muted">Save the campaign, then this shows the DNS record to add and checks it.</p> : null}
        </Panel>}

        {show(2) && (campaign
          ? <CampaignLogo campaignId={campaign.id} company={f.company || ""} />
          : <Panel title="Logo in emails"><p className="text-[13px] text-muted">You can add your logo after the campaign is created.</p></Panel>)}

        {show(2) && <FormatsPanel value={f.formats} onChange={(formats) => setF((x) => ({ ...x, formats }))} stats={campaign?.format_stats}
          savedApproved={campaign?.formats_approved && f.formats.approved}
          draftPayload={() => { const p = toPayload(f); return { campaign_id: campaign?.id, settings: p.settings, playbook: p.playbook }; }} />}

        {show(2) && <GoalPanel goal={f.goal} inbound={f.inbound} pricing={f.pricing}
          onChange={(goal, inbound) => setF((x) => ({ ...x, goal, inbound }))} />}

        {show(2) && <InterestPanel value={f.interest} onChange={(interest) => setF((x) => ({ ...x, interest }))} effective={campaign?.interest_effective}
          bookingLink={f.booking_link} onBookingLink={(booking_link) => setF((x) => ({ ...x, booking_link }))} />}

        {show(2) && campaign?.id && <InboundPanel campaignId={campaign.id} />}

        {show(2) && <WordsPanel value={f.words} onChange={(words) => setF((x) => ({ ...x, words }))} />}

        {show(2) && <Panel title="Autopilot or manual">
          <div className="grid gap-2 sm:grid-cols-3">
            <Choice on={f.mode === "manual"} onClick={() => setF({ ...f, mode: "manual" })} title="Manual approval" body="Every email and reply waits for you in Today and Emails." />
            <Choice on={f.mode === "auto"} onClick={() => setF({ ...f, mode: "auto" })} title="Autopilot" body="Emails go out on their own. Sensitive replies still come to you." />
            {isDefault && <Choice on={f.mode === "settings"} onClick={() => setF({ ...f, mode: "settings" })} title="As in Settings" body={`Currently ${data.autopilot ? "autopilot" : "manual"}.`} />}
          </div>
          {wizard && <div className="mt-5 lg:hidden">{summaryList}</div>}
        </Panel>}
      </div>
      {wizard && (
        <aside aria-label="Campaign summary" className="hidden lg:block">
          <div className="sticky top-20 rounded-[var(--radius-panel)] border border-line bg-surface p-4">
            <h2 className="text-[13.5px] font-semibold">Your campaign</h2>
            <p className="mb-3 text-[12px] text-muted">Fills in as you go. Click a line to change it.</p>
            {summaryList}
          </div>
        </aside>
      )}
      </div>

      <div className="sticky bottom-0 z-10 mt-4 flex flex-wrap items-center justify-end gap-2 border-t border-line bg-canvas/95 py-3 backdrop-blur">
        {wizard ? <>
          {step > 0 && <Button type="button" onClick={() => go(step - 1)}>Back</Button>}
          {step < STEPS.length - 1 ? <Button type="button" variant="primary" onClick={() => { const p = stepProblem(step); if (p) toast.error(new Error(p)); else go(step + 1); }}>Next: {STEPS[step + 1].label}</Button> : <>
            <Button type="button" loading={save.isPending && save.variables === false} disabled={!chosenBoxes.length} onClick={() => save.mutate(false)}>Create campaign</Button>
            <Button type="button" variant="primary" loading={save.isPending && save.variables === true} disabled={!chosenBoxes.length} onClick={() => save.mutate(true)}>Create and start</Button>
          </>}
        </> : <>
          <Link href="/campaigns"><Button type="button">Cancel</Button></Link>
          <Button type="submit" variant="primary" loading={save.isPending} disabled={!chosenBoxes.length}>Save campaign</Button>
        </>}
      </div>
    </form>
  );
}


const CHECK_GROUPS: { id: string; title: string; body: string }[] = [
  { id: "website", title: "Website problems", body: "For selling websites, redesigns, SEO. Speed, mobile, security, old code." },
  { id: "automation", title: "Missing automation", body: "For AI agents and chatbots. No chat, no online booking, no WhatsApp." },
  { id: "marketing", title: "Marketing gaps", body: "For ads and social media. No visitor tracking, no social links." },
];

function AuditChecks({ checks, value, onChange }: { checks: { groups: Record<string, string[]>; labels: Record<string, string> }; value: string[]; onChange: (v: string[]) => void }) {
  const on = value.length ? value : checks.groups.website;
  const toggle = (code: string) => onChange(on.includes(code) ? on.filter((c) => c !== code) : [...on, code]);
  const pick = (g: string) => onChange(Array.from(new Set(checks.groups[g])));
  const all = Array.from(new Set(Object.values(checks.groups).flat()));
  return (
    <div className="border-t border-line py-4">
      <p className="text-[13.5px] font-medium">What to look for on their website</p>
      <p className="mb-3 text-[12.5px] text-muted">The audit and the first email mention only these. Pick a starting set, then adjust.</p>
      <div className="mb-3 grid gap-2 sm:grid-cols-3">
        {CHECK_GROUPS.map((g) => {
          const active = checks.groups[g.id].every((c) => on.includes(c)) && on.length === checks.groups[g.id].length;
          return (
            <button key={g.id} type="button" onClick={() => pick(g.id)} aria-pressed={active}
              className={cx("rounded-[var(--radius-control)] border px-3 py-2 text-left text-[12.5px] focus-visible:outline-2 focus-visible:outline-pine",
                active ? "border-pine bg-pine-tint" : "border-line hover:border-pine")}>
              <b className="block text-[13px] font-medium text-ink">{g.title}</b><span className="text-muted">{g.body}</span>
            </button>
          );
        })}
      </div>
      <div className="grid gap-1.5 sm:grid-cols-2">
        {all.map((code) => <Checkbox key={code} label={checks.labels[code] || code} checked={on.includes(code)} onChange={() => toggle(code)} />)}
      </div>
    </div>
  );
}


function WebhookSetup({ provider, campaign, value, onChange }: { provider: "stripe" | "razorpay"; campaign?: Campaign; value: string; onChange: (v: string) => void }) {
  const url = campaign?.payment.webhook_urls?.[provider];
  const saved = provider === "stripe" ? campaign?.payment.stripe_webhook_set : campaign?.payment.razorpay_webhook_set;
  const events = provider === "stripe"
    ? "checkout.session.completed, invoice.paid, invoice.payment_failed, customer.subscription.updated, customer.subscription.deleted"
    : "payment_link.paid, subscription.charged, subscription.pending, subscription.halted, subscription.cancelled";
  return (
    <div className="rounded-[var(--radius-control)] border border-line p-3 text-[13px]">
      <p className="font-medium">Instant payment updates (optional)</p>
      <p className="mt-1 text-muted">Without this, payments are checked every 15 minutes. With it, renewals, failed payments and cancellations show in your pipeline at once.</p>
      {url ? <>
        <p className="mt-2 text-muted">In {provider === "stripe" ? "Stripe: Developers, Webhooks, Add endpoint" : "Razorpay: Settings, Webhooks, Add new webhook"}, paste this address and choose these events:</p>
        <code className="mt-1 block break-all rounded bg-sunken px-2 py-1 text-[12px]">{url}</code>
        <p className="mt-1 text-[12px] text-muted">{events}</p>
        <div className="mt-2"><Field label={provider === "stripe" ? "Signing secret" : "Webhook secret"} htmlFor={`wh-${provider}`}
          hint={saved ? "Saved. Leave empty to keep it." : provider === "stripe" ? "Starts with whsec_. Shown after you add the endpoint." : "The secret you typed in Razorpay."}>
          <PasswordInput id={`wh-${provider}`} autoComplete="new-password" value={value} onChange={(e) => onChange(e.target.value)} /></Field></div>
      </> : <p className="mt-2 text-muted">Save the campaign first to get its webhook address.</p>}
    </div>
  );
}


function AnswerBox({ questions, answers, onChange }: { questions: { id: string; question: string }[]; answers: BusinessProfile; onChange: (a: BusinessProfile) => void }) {
  const open = questions.filter((q) => !answers[q.id as keyof BusinessProfile]);
  const [show, setShow] = useState(false);
  if (!questions.length) return null;
  return (
    <div className="mb-5 rounded-[var(--radius-control)] border border-line">
      <button type="button" onClick={() => setShow((s) => !s)} aria-expanded={show}
        className="flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left text-[13px] focus-visible:outline-2 focus-visible:outline-pine">
        <span><b className="font-medium">About your customers</b> <span className="text-muted">{open.length ? `${open.length} question${open.length === 1 ? "" : "s"} left. Answers are saved for all your campaigns.` : "All answered. Saved for all your campaigns."}</span></span>
        <ChevronDown className={cx("size-4 shrink-0 transition-transform", show && "rotate-180")} aria-hidden />
      </button>
      {show && <div className="space-y-3 border-t border-line px-3 py-3">
        {questions.map((q) => (
          <Field key={q.id} label={q.question} htmlFor={`ans-${q.id}`}>
            {q.id === "customers" || q.id === "when_needed" || q.id === "not_fit"
              ? <Textarea id={`ans-${q.id}`} rows={q.id === "customers" ? 4 : 2} value={answers[q.id as keyof BusinessProfile] as string || ""}
                  onChange={(e) => onChange({ ...answers, [q.id]: e.target.value })} />
              : <Input id={`ans-${q.id}`} value={answers[q.id as keyof BusinessProfile] as string || ""}
                  onChange={(e) => onChange({ ...answers, [q.id]: e.target.value })} />}
          </Field>
        ))}
      </div>}
    </div>
  );
}

function BoxPicker({ title, hint, items, chosen, onToggle, empty, perDay }: {
  title: string; hint: string; items: Mailbox[]; chosen: Mailbox[]; onToggle: (id: number, on: boolean) => void; empty: string; perDay?: boolean;
}) {
  const picked = new Set(chosen.map((b) => b.id));
  return (
    <fieldset>
      <legend className="text-[14px] font-semibold">{title} <span className="num font-normal text-muted">{picked.size ? `${picked.size} picked` : ""}</span></legend>
      <p className="mb-2 max-w-[72ch] text-[13px] text-muted">{hint}</p>
      {items.length ? (
        <ul className="divide-y divide-line rounded-[var(--radius-control)] border border-line">
          {items.map((b) => (
            <li key={b.id} className="flex items-center gap-3 px-3 py-2.5">
              <input type="checkbox" id={`${perDay ? "mb" : "hot"}-${b.id}`} checked={picked.has(b.id)} className="size-4 accent-[var(--color-pine)]"
                onChange={(e) => onToggle(b.id, e.target.checked)} />
              <label htmlFor={`${perDay ? "mb" : "hot"}-${b.id}`} className="min-w-0 flex-1 cursor-pointer">
                <span className="flex flex-wrap items-center gap-2 text-[13.5px] font-medium">{b.label}
                  {b.is_main && <Badge tone="bg-sunken text-muted">Main</Badge>}
                  {!b.configured && <Badge tone="bg-amber-tint text-amber">Not set up</Badge>}
                  {b.status === "paused" && <Badge tone="bg-amber-tint text-amber">Paused</Badge>}
                  {b.in_plan === false && <Badge tone="bg-amber-tint text-amber">Not in your plan</Badge>}</span>
                <span className="block truncate text-[12.5px] text-muted">{b.address || "No address yet"}</span>
                {perDay && <HealthTag m={b} />}
              </label>
              {perDay && <span className="num shrink-0 text-[12.5px] text-muted">{b.cap_today}/day</span>}
            </li>
          ))}
        </ul>
      ) : <p className="rounded-[var(--radius-control)] border border-dashed border-line px-3 py-3 text-[13px] text-muted">{empty}</p>}
    </fieldset>
  );
}


const WORD_PRESETS: Record<string, Words> = {
  "Standard": { lead: "Lead", interested: "Interested", meeting_booked: "Meeting booked", won: "Won" },
  "Clinic": { lead: "Patient", interested: "Enquiry", meeting_booked: "Appointment", won: "Booked" },
  "Agency": { lead: "Prospect", interested: "Interested", meeting_booked: "Discovery call", won: "Client" },
  "Real estate": { lead: "Buyer", interested: "Enquiry", meeting_booked: "Viewing", won: "Closed" },
  "Shop": { lead: "Customer", interested: "Interested", meeting_booked: "Demo", won: "Paid" },
};
const WORD_KEYS: [keyof Words, string][] = [["lead", "A lead is called"], ["interested", "Interested"], ["meeting_booked", "Call booked"], ["won", "Won"]];

/** The campaign's own words for its pipeline (only labels change). */
const REPLY_MODES: [ReplyMode, string, string][] = [
  ["first10", "First 10 wait for me", "The first 10 replies to people who contact you wait for your approval, then they go on their own."],
  ["instant", "Answer at once", "Replies go out the moment they pass the safety and quality checks."],
  ["always", "Always ask me", "Every reply to someone who contacts you waits for your approval."]];

function GoalPanel({ goal, inbound, pricing, onChange }: { goal: string; inbound: InboundSettings; pricing: string;
  onChange: (goal: string, inbound: InboundSettings) => void }) {
  const q = useQuery({ queryKey: ["goals"], queryFn: () => api.get<{ goals: GoalOption[] }>("/goals"), staleTime: 3600_000 });
  const cur = q.data?.goals.find((g) => g.id === goal);
  const set = (patch: Partial<InboundSettings>) => onChange(goal, { ...inbound, ...patch });
  return (
    <Panel title="Goal and replies">
      <p className="mb-3 max-w-[72ch] text-[13px] text-muted">What a win is for this campaign. Replies offer the next step for it (a proposal, a booking, a reservation, a call back) and the pipeline uses its words unless you set your own below.</p>
      <Field label="Goal" htmlFor="c-goal">
        <Select id="c-goal" value={goal} onChange={(e) => onChange(e.target.value, inbound)}>
          <option value="">Not set (replies suggest a call)</option>
          {(q.data?.goals || []).map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
        </Select>
      </Field>
      {cur && <p className="mt-2 text-[12.5px] text-muted">A win: {cur.won}.{cur.needs.length > 0 && <> Needs {cur.needs.join(" and ")} - until it&apos;s set up, replies only ask the lead for details and you get a note.</>}</p>}
      {(goal === "admission" || goal === "event" || goal === "donation") && (
        <div className="mt-3 max-w-xl"><Field label="Registration / form link" htmlFor="c-formlink" hint="Your own page where people sign up or pay. Starts with https://">
          <Input id="c-formlink" value={inbound.form_link} onChange={(e) => set({ form_link: e.target.value })} placeholder="https://yourschool.com/apply" /></Field></div>)}
      {goal === "site_visit" && (
        <div className="mt-3 max-w-xl"><Field label="Visit address" htmlFor="c-addr">
          <Input id="c-addr" maxLength={300} value={inbound.address} onChange={(e) => set({ address: e.target.value })} /></Field></div>)}
      <fieldset className="mt-4">
        <legend className="text-[13px] font-medium">Replies to people who contact you</legend>
        <div className="mt-2 grid gap-2 sm:grid-cols-3">
          {REPLY_MODES.map(([id, title, body]) => <Choice key={id} on={inbound.reply_mode === id} onClick={() => set({ reply_mode: id })} title={title} body={body} />)}
        </div>
      </fieldset>
      <div className="mt-4">
        <Checkbox label="Direct proposal: when someone asks for one item on my price list, send the proposal with the payment link at once"
          checked={inbound.direct_proposal} disabled={pricing !== "list"} onChange={(e) => set({ direct_proposal: e.target.checked })} />
        <p className="mt-1 max-w-[72ch] pl-6 text-[12.5px] text-muted">{pricing !== "list" ? "Needs this campaign's own price list (Pricing above)." :
          "List price only, no extra discount, and only for people who contacted you (never uploaded or suspicious leads). Discount, contract or NDA questions always come to you. Off: the proposal is drafted for you to send."}</p>
      </div>
    </Panel>
  );
}

function WordsPanel({ value, onChange }: { value: Partial<Words>; onChange: (v: Partial<Words>) => void }) {
  const cur = { ...WORD_PRESETS.Standard, ...value };
  return (
    <Panel title="Your pipeline words">
      <p className="mb-3 max-w-[72ch] text-[13px] text-muted">Shown on the Sales Pipeline when this campaign is picked. A dentist might say Patient, Appointment and Booked.</p>
      <div className="mb-3 flex flex-wrap gap-2">{Object.entries(WORD_PRESETS).map(([name, w]) => (
        <Button key={name} size="sm" variant={WORD_KEYS.every(([k]) => cur[k] === w[k]) ? "primary" : "ghost"} onClick={() => onChange({ ...w })}>{name}</Button>))}</div>
      <div className="grid max-w-xl gap-3 sm:grid-cols-2">{WORD_KEYS.map(([k, label]) => (
        <Field key={k} label={label} htmlFor={`w-${k}`}><Input id={`w-${k}`} maxLength={30} value={cur[k]} onChange={(e) => onChange({ ...cur, [k]: e.target.value })} /></Field>))}</div>
    </Panel>
  );
}
