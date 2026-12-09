"use client";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Sparkles, X } from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button, ErrorState, Field, Input, Panel, Select, SkeletonRows, Switch, Textarea } from "@/components/ui";
import { useToast } from "@/components/ui/feedback";
import { SalesPlanSuggestions } from "@/components/sales-plan-suggestions";

// ------------------------------------------------------------------ types (mirror salesagent/salesplan.py::clean)
export type PlanBuyer = { name: string; why: string; search_terms: string[] };
export type PlanMarket = { country: string; cities: string[]; language: string; local_terms: string[] };
export type PlanSignal = { name: string; look_for: string[] };
export type PlanQuestion = { id: string; question: string };
export type PlanSources = { maps: boolean; job_boards: boolean; hiring: boolean; funding: boolean; agency_reviews: boolean };
export type SalesPlan = {
  summary: string; offer: string; model: "b2b" | "b2c" | "both"; like: string;
  buyers: PlanBuyer[]; markets: PlanMarket[]; contact_roles: string[]; fit_words: string[]; not_fit: string[];
  signals: PlanSignal[]; job_roles: string[]; angle: string; goal: string; facts: string[];
  questions: PlanQuestion[]; report: boolean; sources: PlanSources;
  approved: boolean; approved_at: string; updated_at: string;
};
type PlanResponse = { plan: SalesPlan | null; examples: string[]; goals: { id: string; label: string }[] };
type DraftBody = { notes?: string; answers?: Record<string, string>; feedback?: string };

const SOURCE_LABEL: Record<keyof PlanSources, string> = {
  maps: "Google Maps and local business directories",
  job_boards: "Job boards (LinkedIn, Indeed and others)",
  hiring: "Remote job sites and tech hiring posts",
  funding: "Funding news",
  agency_reviews: "Agency review lists (Clutch, G2 files you upload)",
};
const SOURCE_KEYS = Object.keys(SOURCE_LABEL) as (keyof PlanSources)[];
const MODEL_LABEL: Record<SalesPlan["model"], string> = { b2b: "to businesses", b2c: "to people (consumers)", both: "to businesses and to people" };

// Limits from clean(): kept here so the editor never offers more than the server keeps.
const MAX = { search_terms: 6, cities: 6, local_terms: 6, contact_roles: 6, fit_words: 12, not_fit: 8, facts: 12, job_roles: 6, look_for: 8 };

function day(iso: string) {
  const d = new Date(iso);
  return isNaN(d.getTime()) ? iso : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function Chips({ items, empty = "None yet" }: { items: string[]; empty?: string }) {
  if (!items.length) return <span className="text-[13px] text-faint">{empty}</span>;
  return (
    <span className="flex flex-wrap gap-1.5">
      {items.map((t) => <span key={t} className="rounded bg-sunken px-1.5 py-0.5 text-[12.5px] text-ink">{t}</span>)}
    </span>
  );
}

/** Editable chip list: type and press Enter (or Add); remove with the x. */
function ChipEditor({ label, items, onChange, max, placeholder }: { label: string; items: string[]; onChange: (v: string[]) => void; max: number; placeholder?: string }) {
  const [text, setText] = useState("");
  const add = () => {
    const v = text.trim();
    if (!v || items.some((x) => x.toLowerCase() === v.toLowerCase()) || items.length >= max) { setText(""); return; }
    onChange([...items, v]);
    setText("");
  };
  return (
    <div className="space-y-1.5">
      <p className="text-[12.5px] font-medium text-ink">{label} <span className="font-normal text-faint">({items.length}/{max})</span></p>
      {items.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {items.map((t) => (
            <span key={t} className="inline-flex items-center gap-1 rounded bg-sunken py-0.5 pl-1.5 pr-0.5 text-[12.5px]">
              {t}
              <button type="button" aria-label={`Remove ${t}`} onClick={() => onChange(items.filter((x) => x !== t))} className="rounded p-0.5 text-muted hover:bg-line hover:text-ink"><X className="size-3" /></button>
            </span>
          ))}
        </div>
      )}
      {items.length < max && (
        <div className="flex gap-1.5">
          <Input aria-label={`Add to ${label}`} value={text} placeholder={placeholder || "Type and press Enter"} className="h-8 w-64 max-w-full"
            onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
          <Button type="button" size="sm" icon={<Plus className="size-3.5" />} onClick={add} disabled={!text.trim()}>Add</Button>
        </div>
      )}
    </div>
  );
}

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <div className="border-t border-line py-3.5 first:border-t-0 first:pt-0">
      <h3 className="text-[13.5px] font-semibold text-ink">{title}</h3>
      {note && <p className="mt-0.5 text-[12.5px] text-muted">{note}</p>}
      <div className="mt-2 text-[13.5px] text-ink">{children}</div>
    </div>
  );
}

/** The campaign's Sales Plan: drafted by AI from the website + the owner's words, checked and approved by the owner. */
export function SalesPlanPanel({ campaignId }: { campaignId: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const key = ["sales-plan", campaignId];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<PlanResponse>(`/campaigns/${campaignId}/sales-plan`) });
  const plan = q.data?.plan || null;

  const [notes, setNotes] = useState("");
  const [feedback, setFeedback] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [editing, setEditing] = useState(false);
  const [edit, setEdit] = useState<SalesPlan | null>(null);
  useEffect(() => { setEdit(plan ? structuredClone(plan) : null); }, [plan]);

  const store = (p: SalesPlan) => qc.setQueryData<PlanResponse>(key, (old) => ({ examples: [], goals: [], ...(old || {}), plan: p }));

  const draft = useMutation({
    mutationFn: (body: DraftBody) => api.post<{ plan: SalesPlan }>(`/campaigns/${campaignId}/sales-plan/draft`, body),
    onSuccess: (r, body) => {
      store(r.plan);
      if (body.feedback) setFeedback("");
      if (body.answers) setAnswers({});
      setEditing(false);
      toast.success("Plan updated. Check it and approve it when it looks right.");
    },
    onError: (e) => toast.error(e),
  });
  const save = useMutation({
    mutationFn: (v: { approve: boolean }) => api.put<{ plan: SalesPlan }>(`/campaigns/${campaignId}/sales-plan`, { plan: edit, approve: v.approve }),
    onSuccess: (r, v) => {
      store(r.plan);
      setEditing(false);
      toast.success(v.approve ? "Plan approved. The agents now follow it." : "Changes saved. Approve the plan to use it.");
    },
    onError: (e) => toast.error(e),
  });

  if (q.isLoading) return <Panel title="Sales plan"><SkeletonRows rows={4} /></Panel>;
  if (q.isError) return <Panel title="Sales plan" pad={false}><ErrorState error={q.error} retry={() => q.refetch()} /></Panel>;

  const busy = draft.isPending || save.isPending;
  const thinking = draft.isPending && (
    <p role="status" className="mt-3 rounded-[var(--radius-control)] bg-pine-tint/50 px-3 py-2 text-[13px] text-ink">
      Reading your website and your words. This usually takes 20 to 40 seconds, keep this page open.
    </p>
  );

  // ---------------------------------------------------------------- no plan yet
  if (!plan || !edit) {
    return (
      <Panel title="Sales plan">
        <p className="mb-3 max-w-[72ch] text-[13px] text-muted">
          We read your website and what you tell us, then write a plan: who buys from you, where they are, who to write to and what to say. You check it before anything is sent.
        </p>
        <Field label="Tell us about your business in your own words (what you sell, to whom, where)" htmlFor="sp-notes">
          <Textarea id="sp-notes" value={notes} maxLength={2000} onChange={(e) => setNotes(e.target.value)} disabled={draft.isPending}
            placeholder="For example: we export fresh apples from Himachal to importers and supermarkets in Dubai and Singapore." />
        </Field>
        <div className="mt-3">
          <Button type="button" variant="primary" icon={<Sparkles className="size-4" />} loading={draft.isPending}
            onClick={() => draft.mutate({ notes: notes.trim() })}>Understand my business</Button>
        </div>
        {thinking}
      </Panel>
    );
  }

  // ---------------------------------------------------------------- plan
  const p = editing ? edit : plan;
  const set = (patch: Partial<SalesPlan>) => setEdit((x) => (x ? { ...x, ...patch } : x));
  const dirty = JSON.stringify(edit) !== JSON.stringify(plan);
  const goals = q.data?.goals || [];
  const goalLabel = goals.find((g) => g.id === plan.goal)?.label || plan.goal;
  const sourcesOn = SOURCE_KEYS.filter((k) => p.sources[k]);

  const status = plan.approved
    ? <Badge tone="bg-pine-tint text-pine">Approved{plan.approved_at ? ` ${day(plan.approved_at)}` : ""}</Badge>
    : <Badge tone="bg-amber-tint text-amber">Not approved yet</Badge>;

  return (
    <Panel title="Sales plan" action={status}>
      {!plan.approved && (
        <p className="mb-4 rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-[13px] text-amber">
          {plan.approved_at
            ? `This plan changed after you approved it on ${day(plan.approved_at)}. The agents use it again once you approve it.`
            : "The agents use this plan only after you approve it. Check it below."}
        </p>
      )}
      {editing && plan.approved && dirty && (
        <p className="mb-4 rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-[13px] text-amber">
          Saving these changes means the plan needs approving again.
        </p>
      )}

      <div>
        <Section title="Here's what we understood">
          {plan.summary ? <p className="max-w-[72ch] leading-relaxed">{plan.summary}</p> : <span className="text-faint">No summary yet.</span>}
        </Section>

        <Section title="You sell">
          <p>{plan.offer || <span className="text-faint">Not clear yet.</span>}</p>
          <p className="mt-1 text-[12.5px] text-muted">Selling {MODEL_LABEL[plan.model]}.</p>
        </Section>

        <Section title="Your buyers">
          {!p.buyers.length ? <span className="text-faint">No buyer types yet.</span> : (
            <ul className="space-y-3">
              {p.buyers.map((b, i) => (
                <li key={b.name + i}>
                  <p className="font-medium">{b.name}</p>
                  {b.why && <p className="text-[12.5px] text-muted">{b.why}</p>}
                  <div className="mt-1.5">
                    {editing
                      ? <ChipEditor label="We search for" items={b.search_terms} max={MAX.search_terms}
                          onChange={(v) => set({ buyers: p.buyers.map((x, j) => (j === i ? { ...x, search_terms: v } : x)) })} />
                      : <Chips items={b.search_terms} empty="No search words" />}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="Where">
          {!p.markets.length ? <span className="text-faint">No countries yet.</span> : (
            <ul className="space-y-3">
              {p.markets.map((m, i) => (
                <li key={m.country + i}>
                  <p className="font-medium">{m.country}{m.language && m.language !== "en" && <span className="ml-1.5 text-[12.5px] font-normal text-muted">language: {m.language}</span>}</p>
                  {editing ? (
                    <div className="mt-1.5 space-y-2.5">
                      <ChipEditor label="Cities" items={m.cities} max={MAX.cities} onChange={(v) => set({ markets: p.markets.map((x, j) => (j === i ? { ...x, cities: v } : x)) })} />
                      <ChipEditor label="Local words we search for" items={m.local_terms} max={MAX.local_terms} onChange={(v) => set({ markets: p.markets.map((x, j) => (j === i ? { ...x, local_terms: v } : x)) })} />
                    </div>
                  ) : (
                    <div className="mt-1 space-y-1">
                      <div className="flex flex-wrap items-baseline gap-2"><span className="text-[12.5px] text-muted">Cities</span><Chips items={m.cities} empty="Whole country" /></div>
                      {m.local_terms.length > 0 && <div className="flex flex-wrap items-baseline gap-2"><span className="text-[12.5px] text-muted">Local words</span><Chips items={m.local_terms} /></div>}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="Who we'll write to">
          {editing ? <ChipEditor label="Roles" items={p.contact_roles} max={MAX.contact_roles} onChange={(v) => set({ contact_roles: v })} placeholder="For example: Purchase Manager" />
            : <Chips items={p.contact_roles} />}
        </Section>

        <Section title="How we spot a good buyer">
          {editing ? (
            <div className="space-y-3">
              <ChipEditor label="Good signs on their website" items={p.fit_words} max={MAX.fit_words} onChange={(v) => set({ fit_words: v })} />
              <ChipEditor label="Not a fit" items={p.not_fit} max={MAX.not_fit} onChange={(v) => set({ not_fit: v })} />
            </div>
          ) : (
            <div className="space-y-2">
              <div><p className="mb-1 text-[12.5px] text-muted">Good signs on their website</p><Chips items={p.fit_words} /></div>
              <div><p className="mb-1 text-[12.5px] text-muted">Not a fit</p><Chips items={p.not_fit} empty="Nothing ruled out" /></div>
            </div>
          )}
        </Section>

        <Section title="Signs they need you now">
          {!p.signals.length ? <span className="text-faint">No signs listed.</span> : (
            <ul className="space-y-2">
              {p.signals.map((s, i) => (
                <li key={s.name + i}>
                  <p className="font-medium">{s.name}</p>
                  {s.look_for.length > 0 && <div className="mt-1"><Chips items={s.look_for} /></div>}
                </li>
              ))}
            </ul>
          )}
          {(editing || p.job_roles.length > 0) && (
            <div className="mt-3">
              {editing ? <ChipEditor label="Job posts that show they need you" items={p.job_roles} max={MAX.job_roles} onChange={(v) => set({ job_roles: v })} />
                : <><p className="mb-1 text-[12.5px] text-muted">Job posts that show they need you</p><Chips items={p.job_roles} /></>}
            </div>
          )}
        </Section>

        <Section title="First email will talk about">
          {editing
            ? <Textarea aria-label="First email will talk about" value={p.angle} maxLength={500} onChange={(e) => set({ angle: e.target.value })} className="min-h-20" />
            : <p className="max-w-[72ch]">{p.angle || <span className="text-faint">Not set.</span>}</p>}
        </Section>

        <Section title="Goal">
          {editing ? (
            <Select aria-label="Goal" value={p.goal} onChange={(e) => set({ goal: e.target.value })} className="w-72 max-w-full">
              <option value="">No goal set</option>
              {goals.map((g) => <option key={g.id} value={g.id}>{g.label}</option>)}
            </Select>
          ) : <p>{goalLabel || <span className="text-faint">No goal set.</span>}</p>}
        </Section>

        <Section title="Facts we may use in emails" note="Emails only make claims from this list. Anything not here is never said about your business.">
          {editing ? <ChipEditor label="Facts" items={p.facts} max={MAX.facts} onChange={(v) => set({ facts: v })} placeholder="For example: Shipping since 2012" />
            : !p.facts.length ? <span className="text-faint">No facts yet. Emails will stay general.</span>
            : <ul className="list-disc space-y-1 pl-5">{p.facts.map((f) => <li key={f}>{f}</li>)}</ul>}
        </Section>

        <Section title="Website report">
          {editing ? (
            <label className="inline-flex items-center gap-2.5">
              <Switch checked={p.report} onChange={(v) => set({ report: v })} label="Link a website report in the first email" />
              <span>Link a short report on their website in the first email</span>
            </label>
          ) : <p>{p.report ? "The first email links a short report on their website." : "Off. The first email has no website report."}</p>}
        </Section>

        <Section title="Where we look for buyers">
          {editing ? (
            <div className="space-y-2">
              {SOURCE_KEYS.map((k) => (
                <label key={k} className="flex items-center gap-2.5">
                  <Switch checked={p.sources[k]} onChange={(v) => set({ sources: { ...p.sources, [k]: v } })} label={SOURCE_LABEL[k]} />
                  <span>{SOURCE_LABEL[k]}</span>
                </label>
              ))}
            </div>
          ) : sourcesOn.length ? <ul className="list-disc space-y-0.5 pl-5">{sourcesOn.map((k) => <li key={k}>{SOURCE_LABEL[k]}</li>)}</ul>
            : <span className="text-faint">No lead sources on.</span>}
        </Section>
      </div>

      {/* ------------------------------------------------ actions */}
      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
        {editing ? <>
          <Button type="button" variant="primary" loading={save.isPending && save.variables?.approve} disabled={busy} onClick={() => save.mutate({ approve: true })}>Save and approve</Button>
          <Button type="button" loading={save.isPending && !save.variables?.approve} disabled={busy || !dirty} onClick={() => save.mutate({ approve: false })}>Save changes</Button>
          <Button type="button" variant="ghost" disabled={busy} onClick={() => { setEdit(structuredClone(plan)); setEditing(false); }}>Cancel</Button>
        </> : <>
          {!plan.approved && <Button type="button" variant="primary" loading={save.isPending} disabled={busy} onClick={() => save.mutate({ approve: true })}>Looks right, use this plan</Button>}
          <Button type="button" disabled={busy} onClick={() => setEditing(true)}>Change details</Button>
        </>}
      </div>

      {/* ------------------------------------------------ questions */}
      {plan.questions.length > 0 && !editing && (
        <div className="mt-5 rounded-[var(--radius-control)] border border-line bg-canvas p-3">
          <p className="text-[13px] font-medium">A few things we couldn't tell from your website</p>
          <div className="mt-2.5 space-y-3">
            {plan.questions.map((qn) => (
              <Field key={qn.id} label={qn.question} htmlFor={`sp-q-${qn.id}`}>
                <Input id={`sp-q-${qn.id}`} value={answers[qn.id] || ""} maxLength={500} disabled={draft.isPending}
                  onChange={(e) => setAnswers((a) => ({ ...a, [qn.id]: e.target.value }))} />
              </Field>
            ))}
          </div>
          <div className="mt-3">
            <Button type="button" icon={<Sparkles className="size-4" />} loading={draft.isPending && !!draft.variables?.answers} disabled={busy || !Object.values(answers).some((v) => v.trim())}
              onClick={() => draft.mutate({ answers: Object.fromEntries(Object.entries(answers).filter(([, v]) => v.trim()).map(([k, v]) => [k, v.trim()])) })}>Update plan</Button>
          </div>
        </div>
      )}

      {/* ------------------------------------------------ correct it in words */}
      {!editing && (
        <div className="mt-5">
          <Field label="Anything wrong? Tell us in your words" htmlFor="sp-feedback" hint="For example: we don't sell to hotels, and our main market is Germany.">
            <Textarea id="sp-feedback" value={feedback} maxLength={2000} onChange={(e) => setFeedback(e.target.value)} disabled={draft.isPending} className="min-h-20" />
          </Field>
          <div className="mt-2">
            <Button type="button" icon={<Sparkles className="size-4" />} loading={draft.isPending && !!draft.variables?.feedback} disabled={busy || !feedback.trim()}
              onClick={() => draft.mutate({ feedback: feedback.trim() })}>Fix the plan</Button>
          </div>
        </div>
      )}
      {thinking}

      {plan.approved && !editing && <div className="mt-5"><SalesPlanSuggestions campaignId={campaignId} /></div>}
    </Panel>
  );
}
