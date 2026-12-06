"use client";
import Link from "next/link";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Loader2, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import type { Job, Lead, Message } from "@/lib/api";
import { CATEGORY_LABEL, dateTime, messageLabel, SOURCE_LABEL } from "@/lib/format";
import { Badge, Button, Checkbox, Input, ScorePill, StatusBadge, Textarea, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

// ------------------------------------------------------------------ email preview / editor
export function EmailCard({ m, showLead = false, invalidate = [] }: { m: Message; showLead?: boolean; invalidate?: string[][] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [editing, setEditing] = useState(false);
  const [subject, setSubject] = useState(m.subject || "");
  const [body, setBody] = useState(m.body || "");
  const pending = ["draft", "escalated", "approved"].includes(m.status);
  const act = useMutation({
    mutationFn: (action: string) => api.post<{ sent?: boolean }>(`/messages/${m.id}`, { action, subject, body }),
    onSuccess: (r, action) => {
      setEditing(false);
      toast.success(action === "approve" ? (m.kind === "reply" ? (r.sent ? "Reply sent." : "Reply approved. Couldn't send right now, so it goes out on the next run.") : "Approved. It goes out in the campaign's sending time.")
        : action === "skip" ? "Email won't be sent." : "Changes saved.");
      [["today"], ["inbox"], ["campaign"], ["lead", String(m.lead_id)], ["nav-counts"], ["notifications"], ...invalidate].forEach((k) => qc.invalidateQueries({ queryKey: k }));
    },
    onError: toast.error,
  });
  return (
    <article className="overflow-hidden rounded-[var(--radius-panel)] border border-line bg-surface">
      <header className="flex flex-wrap items-center gap-2 border-b border-line bg-canvas/60 px-4 py-2.5">
        <Badge tone="bg-surface border border-line text-ink">{messageLabel(m)}</Badge>
        <StatusBadge status={m.status} label={m.status === "escalated" ? "Needs you" : m.status === "approved" ? "Scheduled" : undefined} />
        {m.category && <Badge>{CATEGORY_LABEL[m.category] || m.category}</Badge>}
        {m.quality != null && <span title="Quality score from the automatic checks and a second AI (0-100)">
          <Badge tone={m.quality >= 75 ? "bg-pine-tint text-pine" : m.quality >= 60 ? "bg-amber-tint text-amber" : "bg-danger-tint text-danger"}>Quality {m.quality}</Badge></span>}
        {showLead && m.company && <Link href={`/leads/view?id=${m.lead_id}`} className="text-[13px] font-medium hover:text-pine">{m.company}</Link>}
        <span className="ml-auto text-[12px] text-muted">
          {m.status === "sent" ? `Sent ${dateTime(m.sent_at)}` : m.scheduled_at && m.status === "approved" ? `Sends ${dateTime(m.scheduled_at)}` : dateTime(m.created_at)}
        </span>
      </header>
      {m.note && <p className="flex items-start gap-2 border-b border-line bg-amber-tint px-4 py-2 text-[13px] text-amber"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" />{m.note}</p>}
      <div className="px-4 py-3">
        {editing ? (
          <div className="space-y-2">
            <Input aria-label="Subject" value={subject} onChange={(e) => setSubject(e.target.value)} />
            <Textarea aria-label="Email text" value={body} onChange={(e) => setBody(e.target.value)} className="min-h-56 font-[inherit]" />
          </div>
        ) : (
          <>
            <div className="mb-2 grid grid-cols-[56px_1fr] gap-y-0.5 text-[12.5px]">
              <span className="text-muted">To</span><span className="truncate">{m.contact_name ? `${m.contact_name} <${m.email}>` : m.email || "–"}</span>
              <span className="text-muted">Subject</span><span className="font-medium">{m.subject || "(same thread)"}</span>
            </div>
            <pre className="max-h-[340px] overflow-y-auto whitespace-pre-wrap font-[inherit] text-[13.5px] leading-relaxed text-ink">{m.body}</pre>
          </>
        )}
      </div>
      {pending && (
        <footer className="flex flex-wrap gap-2 border-t border-line px-4 py-2.5">
          {m.status !== "approved" && <Button size="sm" variant="primary" loading={act.isPending && act.variables === "approve"} onClick={() => act.mutate("approve")}>{m.kind === "reply" ? "Approve and send" : "Approve"}</Button>}
          {editing
            ? <Button size="sm" loading={act.isPending && act.variables === "save"} onClick={() => act.mutate("save")}>Save changes</Button>
            : <Button size="sm" onClick={() => setEditing(true)}>Edit</Button>}
          {editing && <Button size="sm" variant="ghost" onClick={() => { setEditing(false); setSubject(m.subject || ""); setBody(m.body || ""); }}>Cancel</Button>}
          <Button size="sm" variant="ghost" className="ml-auto text-danger"
            onClick={async () => { if (await confirm({ title: "Don't send this email?", body: "It will be skipped. The rest of the sequence continues.", confirm: "Don't send", danger: true })) act.mutate("skip"); }}>
            Don&apos;t send
          </Button>
        </footer>
      )}
    </article>
  );
}

// ------------------------------------------------------------------ job progress
export function JobBar({ job }: { job: Job | undefined }) {
  if (!job) return null;
  const result = job.result ? Object.entries(job.result).filter(([k]) => k !== "lead_ids").map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join(" · ") : "";
  return (
    <div role="status" className={cx("flex items-center gap-3 rounded-[var(--radius-control)] border px-4 py-2.5 text-[13px]",
      job.status === "running" ? "border-sky/30 bg-sky-tint text-sky" : job.status === "done" ? "border-pine/30 bg-pine-tint text-pine-deep" : "border-danger/30 bg-danger-tint text-danger")}>
      {job.status === "running" ? <Loader2 className="size-4 animate-spin" /> : job.status === "done" ? <CheckCircle2 className="size-4" /> : <XCircle className="size-4" />}
      <span className="font-medium">{job.label}</span>
      <span className="min-w-0 flex-1 truncate">{job.status === "running" ? job.progress || "Starting…" : job.status === "done" ? result || "Done" : job.error}</span>
    </div>
  );
}

// ------------------------------------------------------------------ lead table
export function LeadTable({ leads, selected, onSelect, compact }: {
  leads: Lead[]; selected?: Set<number>; onSelect?: (ids: Set<number>) => void; compact?: boolean;
}) {
  const all = selected && leads.length > 0 && leads.every((l) => selected.has(l.id));
  const toggle = (id: number) => {
    if (!selected || !onSelect) return;
    const s = new Set(selected);
    if (s.has(id)) s.delete(id); else s.add(id);
    onSelect(s);
  };
  return (
    <>
      {/* desktop table */}
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-line text-[12px] text-muted">
            <tr>
              {onSelect && <th className="w-10 px-4 py-2"><Checkbox aria-label="Select all" checked={!!all} onChange={() => onSelect(all ? new Set() : new Set(leads.map((l) => l.id)))} /></th>}
              <th className="px-3 py-2 font-medium">Company</th>
              <th className="px-3 py-2 font-medium">Contact</th>
              {!compact && <th className="px-3 py-2 font-medium">Phone</th>}
              <th className="px-3 py-2 font-medium">Source</th>
              {!compact && <th className="px-3 py-2 font-medium">Location</th>}
              <th className="px-3 py-2 font-medium">Score</th>
              <th className="px-3 py-2 font-medium">Status</th>
              <th className="px-3 py-2 font-medium">Found</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {leads.map((l) => (
              <tr key={l.id} className={cx("hover:bg-canvas/70", selected?.has(l.id) && "bg-pine-tint/40")}>
                {onSelect && <td className="px-4 py-2"><Checkbox aria-label={`Select ${l.company}`} checked={!!selected?.has(l.id)} onChange={() => toggle(l.id)} /></td>}
                <td className="max-w-[260px] px-3 py-2">
                  <Link href={`/leads/view?id=${l.id}`} className="block truncate font-medium hover:text-pine">{l.company}</Link>
                  <span className="block truncate text-[12px] text-muted">{l.domain || "no website"}</span>
                </td>
                <td className="max-w-[220px] px-3 py-2">
                  <span className="block truncate">{l.contact_name || <span className="text-faint">–</span>}</span>
                  <span className="block truncate text-[12px] text-muted">{l.email || "no email"}</span>
                </td>
                {!compact && <td className="px-3 py-2 text-muted">{l.phone || "–"}</td>}
                <td className="px-3 py-2 text-muted">{SOURCE_LABEL[l.source] || l.source}</td>
                {!compact && <td className="max-w-[160px] truncate px-3 py-2 text-muted">{l.city || l.country || "–"}</td>}
                <td className="px-3 py-2"><ScorePill score={l.score} /></td>
                <td className="px-3 py-2"><StatusBadge status={l.status} /></td>
                <td className="whitespace-nowrap px-3 py-2 text-muted">{dateTime(l.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {/* mobile cards */}
      <ul className="divide-y divide-line md:hidden">
        {leads.map((l) => (
          <li key={l.id} className="flex items-start gap-3 px-4 py-3">
            {onSelect && <Checkbox aria-label={`Select ${l.company}`} checked={!!selected?.has(l.id)} onChange={() => toggle(l.id)} />}
            <Link href={`/leads/view?id=${l.id}`} className="min-w-0 flex-1">
              <div className="flex items-center justify-between gap-2"><span className="truncate font-medium">{l.company}</span><StatusBadge status={l.status} /></div>
              <div className="truncate text-[12.5px] text-muted">{l.email || l.domain || "–"}</div>
              <div className="mt-1 flex items-center gap-3 text-[12px] text-muted"><ScorePill score={l.score} />{SOURCE_LABEL[l.source] || l.source}</div>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}
