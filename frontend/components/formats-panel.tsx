"use client";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { CheckCircle2, ChevronDown, Plus, Sparkles, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import type { EmailFormat, Formats } from "@/lib/campaigns";
import { Badge, Button, Checkbox, Field, Input, Panel, Textarea, cx } from "@/components/ui";
import { useToast } from "@/components/ui/feedback";

const STEPS: { k: keyof EmailFormat["steps"]; label: string; subject: boolean }[] = [
  { k: "1", label: "First email", subject: true }, { k: "2", label: "Follow-up", subject: false },
  { k: "4", label: "Last follow-up", subject: false },        // step 3 is no longer sent (two follow-ups, owner 2026-12-08)
  { k: "5", label: "Check-in after a few months", subject: true },
];
const TOKENS = ["first_name", "company", "city", "business_type", "role", "signal", "audit_link", "my_name", "my_company"];

export function emptyFormats(f?: Partial<Formats>): Formats {
  return { items: f?.items || [], personal_line: !!f?.personal_line, approved: !!f?.approved };
}

function blank(n: number): EmailFormat {
  const s = { subject: "", body: "Hi {first_name},\n\n" };
  return { id: `f${n}`, name: `Format ${n}`, steps: { "1": { ...s }, "2": { ...s }, "3": { ...s }, "4": { ...s }, "5": { ...s } } };
}

/** 4-5 email sequences the user approves once; every lead then gets one of them, filled in, without AI per email. */
export function FormatsPanel({ value, onChange, draftPayload, stats, savedApproved }: {
  value: Formats; onChange: (v: Formats) => void; draftPayload: () => object;
  stats?: Record<string, { sent: number; replied: number; interested: number }>; savedApproved?: boolean;
}) {
  const toast = useToast();
  const [open, setOpen] = useState<string | null>(null);
  const edit = (items: EmailFormat[]) => onChange({ ...value, items, approved: false });   // any edit needs a new approval
  const draft = useMutation({
    mutationFn: (starter: boolean) => api.post<{ items: EmailFormat[] }>("/campaigns/formats/draft", { ...draftPayload(), starter, count: 4 }),
    onSuccess: (r) => { edit(r.items); setOpen(r.items[0]?.id || null); toast.success("Formats ready. Read them, change anything, then approve."); },
    onError: toast.error,
  });
  const setStep = (i: number, k: keyof EmailFormat["steps"], field: "subject" | "body", v: string) =>
    edit(value.items.map((f, j) => (j === i ? { ...f, steps: { ...f.steps, [k]: { ...f.steps[k], [field]: v } } } : f)));
  const ready = value.items.length > 0 && value.items.every((f) => f.steps["1"].subject.trim() && f.steps["1"].body.trim());

  return (
    <Panel title="Cold email formats" action={value.items.length ? (value.approved
      ? <Badge tone="bg-pine-tint text-pine">Approved{savedApproved ? "" : ", save to use"}</Badge>
      : <Badge tone="bg-amber-tint text-amber">Not approved</Badge>) : undefined}>
      <p className="mb-3 max-w-[72ch] text-[13px] text-muted">
        Write 4 or 5 email sequences once and approve them. Every lead then gets one of them with its own name and company filled in,
        and you see which one gets replies. Without approved formats, the AI writes each email itself.
      </p>
      <div className="mb-4 flex flex-wrap gap-2">
        <Button type="button" icon={<Sparkles className="size-4" />} loading={draft.isPending && draft.variables === false} onClick={() => draft.mutate(false)}>
          {value.items.length ? "Write new formats with AI" : "Write 4 formats with AI"}</Button>
        <Button type="button" variant="ghost" loading={draft.isPending && draft.variables === true} onClick={() => draft.mutate(true)}>Start from basic formats</Button>
        {value.items.length < 5 && value.items.length > 0 && <Button type="button" variant="ghost" icon={<Plus className="size-4" />}
          onClick={() => { const f = blank(value.items.length + 1); edit([...value.items, f]); setOpen(f.id); }}>Add format</Button>}
      </div>

      {value.items.length > 0 && (
        <>
          <p className="mb-2 text-[12.5px] text-muted">Placeholders: {TOKENS.map((t) => <code key={t} className="mr-1.5 rounded bg-sunken px-1">{`{${t}}`}</code>)}
            <code className="rounded bg-sunken px-1">{"{signal}"}</code> is why you write now, already worded, for example &quot;you&apos;re hiring a React Developer&quot;. A line with <code className="rounded bg-sunken px-1">{"{signal}"}</code> or <code className="rounded bg-sunken px-1">{"{audit_link}"}</code> is left out when a lead has none. Your signature, postal address and unsubscribe line are added to every email.</p>
          <ul className="space-y-2">{value.items.map((f, i) => {
            const st = stats?.[f.id];
            const isOpen = open === f.id;
            return (
              <li key={f.id} className="rounded-[var(--radius-control)] border border-line">
                <button type="button" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : f.id)}
                  className="flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left">
                  <span className="min-w-0">
                    <span className="block truncate text-[13.5px] font-medium">{f.name}</span>
                    <span className="block truncate text-[12.5px] text-muted">{f.steps["1"].subject || "No subject yet"}</span>
                  </span>
                  <span className="flex shrink-0 items-center gap-3 text-[12px] text-muted">
                    {st && <span>{st.sent} sent · {st.replied} replied · {st.interested} interested</span>}
                    <ChevronDown className={cx("size-4 transition-transform", isOpen && "rotate-180")} aria-hidden />
                  </span>
                </button>
                {isOpen && (
                  <div className="space-y-4 border-t border-line p-3">
                    <div className="flex items-end gap-2">
                      <div className="flex-1"><Field label="Name (only you see it)" htmlFor={`fn-${f.id}`}>
                        <Input id={`fn-${f.id}`} value={f.name} onChange={(e) => edit(value.items.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} /></Field></div>
                      <Button type="button" variant="ghost" className="text-danger" icon={<Trash2 className="size-4" />}
                        onClick={() => edit(value.items.filter((_, j) => j !== i))}>Remove</Button>
                    </div>
                    {STEPS.map((s) => (
                      <div key={s.k} className="space-y-2">
                        <p className="text-[13px] font-medium">{s.label}</p>
                        {s.subject && <Input aria-label={`${s.label} subject`} placeholder="Subject" value={f.steps[s.k].subject} onChange={(e) => setStep(i, s.k, "subject", e.target.value)} />}
                        <Textarea aria-label={`${s.label} text`} className="min-h-28" value={f.steps[s.k].body} onChange={(e) => setStep(i, s.k, "body", e.target.value)} />
                      </div>
                    ))}
                  </div>
                )}
              </li>
            );
          })}</ul>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Checkbox checked={value.personal_line} onChange={(e) => onChange({ ...value, personal_line: e.target.checked, approved: value.approved })}
              label={<span className="text-[13px]">Add one personal opening line per lead, written by AI from their public listing</span>} />
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button type="button" variant="primary" icon={<CheckCircle2 className="size-4" />} disabled={!ready || value.approved}
              onClick={() => onChange({ ...value, approved: true })}>{value.approved ? "Approved" : "Approve these formats"}</Button>
            <span className="text-[12.5px] text-muted">Approved formats go out as written, also on autopilot. Changing one needs a new approval.</span>
          </div>
        </>
      )}
    </Panel>
  );
}
