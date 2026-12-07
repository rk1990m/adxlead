"use client";
import { Attachments } from "@/components/attachments";
import { useMeta } from "@/lib/hooks";
import Link from "next/link";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, FileText, Pencil, RefreshCcw, Sparkles, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import type { Audit, DealRow, EventRow, Lead, Message } from "@/lib/api";
import { CATEGORY_LABEL, dateTime, eventLabel, messageLabel, money, SOURCE_LABEL, STATUS_LABEL, safeHref } from "@/lib/format";
import { Badge, Button, Dialog, EmptyState, ErrorState, Field, Input, Panel, ScorePill, Select, SkeletonRows, StatusBadge, Tabs, Textarea, cx } from "@/components/ui";
import { EmailCard } from "@/components/shared";
import { HealthRing, IssueBreakdown, ReportActions, health } from "@/components/audit";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { useAuth } from "@/components/providers";
import { LostReasonDialog } from "@/components/lost-reason";

type Detail = { lead: Lead; report_url: string | null; audit: Audit | null; messages: Message[]; events: EventRow[]; deals: DealRow[];
  notes: { id: number; body: string; created_at: string }[] };

const STAGE_FLOW = ["new", "audited", "ready", "in_sequence", "replied", "interested", "meeting_booked", "proposal_sent", "won"];

function LeadView() {
  const id = useSearchParams().get("id");
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const { me } = useAuth();
  const [tab, setTab] = useState("overview");
  const [editing, setEditing] = useState(false);
  const key = ["lead", String(id)];
  const { data, isLoading, error, refetch } = useQuery({ queryKey: key, queryFn: () => api.get<Detail>(`/leads/${id}`), enabled: !!id });
  const refresh = () => { qc.invalidateQueries({ queryKey: key }); qc.invalidateQueries({ queryKey: ["leads"] }); };

  const audit = useMutation({ mutationFn: () => api.post(`/leads/${id}/audit`), onSuccess: () => { refresh(); toast.success("Audit finished."); setTab("audit"); }, onError: toast.error });
  const qualify = useMutation({
    mutationFn: () => api.post<{ ok: boolean }>(`/leads/${id}/qualify`),
    onSuccess: (r) => { refresh(); toast.success(r.ok ? "Qualified. Email 1 will be scheduled on the next run." : "Not a fit. See the reason in Qualification."); setTab("qualification"); },
    onError: toast.error,
  });
  const status = useMutation({ mutationFn: (s: string) => api.patch(`/leads/${id}`, { status: s }), onSuccess: () => { refresh(); toast.success("Status updated."); }, onError: toast.error });
  const [losing, setLosing] = useState(false);
  const lose = useMutation({ mutationFn: (reason: string) => api.patch(`/leads/${id}`, { status: "lost", lost_reason: reason }),
    onSuccess: () => { setLosing(false); refresh(); toast.success("Marked lost."); }, onError: toast.error });
  const { data: meta } = useMeta();
  const move = useMutation({ mutationFn: (cid: string) => api.patch(`/leads/${id}`, { campaign_id: Number(cid) }), onSuccess: () => { refresh(); toast.success("Moved to the other campaign."); }, onError: toast.error });
  const del = useMutation({ mutationFn: () => api.del(`/leads/${id}`), onSuccess: () => { qc.invalidateQueries({ queryKey: ["leads"] }); toast.success("Lead deleted."); router.push("/leads"); }, onError: toast.error });
  const bulkQ = useQuery({ queryKey: ["bulk"], queryFn: () => api.get<{ ready: boolean; provider: string }>("/bulk") });
  const toBulk = useMutation({ mutationFn: () => api.post<{ message: string }>(`/leads/${id}/bulk`, { confirm: true }),
    onSuccess: (r) => { toast.success(r.message); qc.invalidateQueries({ queryKey: ["bulk"] }); refetch(); }, onError: toast.error });
  const erase = useMutation({ mutationFn: () => api.post<{ scope?: string }>(`/leads/${id}/erase`, { confirm: true }), onSuccess: (r: { scope?: string }) => { qc.invalidateQueries({ queryKey: ["leads"] }); toast.success(r.scope === "account" ? "This person's data was deleted from your account." : "This person's data was deleted everywhere."); router.push("/leads"); }, onError: toast.error });

  if (!id) return <EmptyState title="No lead selected" action={<Link href="/leads"><Button>Back to leads</Button></Link>} />;
  if (error) return <ErrorState error={error} retry={refetch} />;
  if (isLoading || !data) return <SkeletonRows rows={10} />;
  const { lead } = data;
  const inbound = data.messages.filter((m) => m.kind === "inbound");
  const camps = meta?.campaigns || [];
  const camp = camps.find((c) => c.id === lead.campaign_id) || camps.find((c) => c.is_default);
  const canPropose = !camp || camp.pricing !== "none";
  const movable = ["new", "audited", "ready", "disqualified", "lost", "nurture", "skipped"].includes(lead.status);
  const outgoing = data.messages.filter((m) => m.kind !== "inbound");
  const stageIdx = STAGE_FLOW.indexOf(lead.status);

  return (
    <>
      <Link href="/leads" className="mb-3 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft className="size-3.5" /> Leads</Link>
      <div className="mb-5 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="truncate text-[22px] font-semibold tracking-[-0.015em]">{lead.company}</h1>
            <StatusBadge status={lead.status} />
          </div>
          <p className="mt-1 text-[13px] text-muted">
            {lead.website ? <a href={safeHref(lead.website)} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-pine">{lead.domain}<ExternalLink className="size-3" /></a> : "No website"}
            {" · "}{SOURCE_LABEL[lead.source] || lead.source}{lead.city ? ` · ${lead.city}` : ""}
            {lead.phone ? <> · <a href={`tel:${lead.phone.replace(/[^\d+]/g, "")}`} className="hover:text-pine">{lead.phone}</a></> : null}
          </p>
          <Socials json={lead.socials} />
        </div>
        <div className="flex flex-wrap gap-2">
          {lead.website && <Button icon={<RefreshCcw className="size-4" />} loading={audit.isPending} onClick={() => audit.mutate()}>{data.audit ? "Re-run audit" : "Run audit"}</Button>}
          {lead.status === "audited" && <Button icon={<Sparkles className="size-4" />} loading={qualify.isPending} onClick={() => qualify.mutate()}>Qualify</Button>}
          {["replied", "interested", "meeting_booked", "proposal_sent"].includes(lead.status) && (canPropose
            ? <Link href={`/proposals/edit?lead=${lead.id}`}><Button variant="primary" icon={<FileText className="size-4" />}>Create proposal</Button></Link>
            : <span className="self-center text-[12.5px] text-muted" title="This campaign has no price list">Send your quote by email ({camp?.name} has no price list)</span>)}
          <Select aria-label="Move to stage" className="w-auto" value="" onChange={async (e) => {
            const s = e.target.value;
            if (!s) return;
            if (s === "ready" && !(await confirm({ title: "Mark as qualified?", body: "Email 1 will be scheduled for this lead on the next run.", confirm: "Mark qualified" }))) return;
            if (s === "lost") { setLosing(true); return; }
            status.mutate(s);
          }}>
            <option value="">Move to…</option>
            {["ready", "interested", "meeting_booked", "won", "nurture", "lost", "disqualified", "unsubscribed"].filter((s) => s !== lead.status)
              .map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
          </Select>
          <LostReasonDialog company={lead.company} open={losing} onClose={() => setLosing(false)} busy={lose.isPending} onPick={(r) => lose.mutate(r)} />
          {lead.email && bulkQ.data?.ready && inbound.length > 0 && !["unsubscribed", "bounced"].includes(lead.status) &&
            <Button loading={toBulk.isPending} onClick={async () => {
              const svc = bulkQ.data?.provider === "brevo" ? "Brevo" : "Mailchimp";
              if (await confirm({ title: `Add ${lead.email} to your ${svc} list?`, body: `Only if this person agreed to get your newsletters or offers, for example they asked for it or replied yes. They can unsubscribe in ${svc} at any time.`, confirm: "They agreed, add them" })) toBulk.mutate();
            }}>Add to bulk email list</Button>}
          {lead.email && <Button variant="ghost" className="text-danger"
            onClick={async () => { if (await confirm({ title: `Delete ${lead.email}'s data?`, body: me?.is_admin ? "Use this when the person asks for their data to be deleted. The address is removed from every account and from the shared company database, and it can never be added again. This can't be undone." : "Use this when the person asks for their data to be deleted. The address is removed from every campaign in your account and is never emailed by your account again. This can't be undone.", confirm: "Delete their data", danger: true })) erase.mutate(); }}>Data request</Button>}
          <Button variant="ghost" aria-label="Delete lead" className="text-danger" icon={<Trash2 className="size-4" />}
            onClick={async () => { if (await confirm({ title: `Delete ${lead.company}?`, body: "The audit, emails, notes and proposals for this lead are deleted. This can't be undone.", confirm: "Delete", danger: true })) del.mutate(); }} />
        </div>
      </div>

      {(lead.status === "bounced" || (!lead.email && ["audited", "ready", "new"].includes(lead.status))) && (
        <div role="status" className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-[var(--radius-panel)] border border-line bg-surface px-4 py-3 text-[13.5px]">
          <span>{lead.status === "bounced" ? "Emails to this company bounced and no other address is known." : "No email address found for this company yet."} If you find a real one (their website, LinkedIn), add it and emailing starts again.</span>
          <Button size="sm" variant="primary" onClick={() => setEditing(true)}>Add email</Button>
        </div>
      )}

      {stageIdx >= 0 && (
        <ol className="mb-5 flex overflow-x-auto rounded-[var(--radius-panel)] border border-line bg-surface text-[12px]" aria-label="Sales stage">
          {STAGE_FLOW.map((s, i) => (
            <li key={s} className={cx("flex-1 whitespace-nowrap border-r border-line px-3 py-2 text-center last:border-0",
              i < stageIdx ? "text-pine" : i === stageIdx ? "bg-pine-tint font-semibold text-pine-deep" : "text-faint")}>{STATUS_LABEL[s]}</li>
          ))}
        </ol>
      )}

      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "overview", label: "Overview" }, { id: "audit", label: "Website audit" }, { id: "qualification", label: "Qualification" },
        { id: "emails", label: "Emails", count: outgoing.length }, { id: "conversations", label: "Conversations", count: inbound.length },
        { id: "timeline", label: "Timeline" }, { id: "proposals", label: "Proposals", count: data.deals.length }, { id: "notes", label: "Notes", count: data.notes.length },
      ]} />

      <div className="mt-5">
        {tab === "overview" && (
          <div className="grid gap-4 lg:grid-cols-3">
            <Panel title="Company" action={<Button size="sm" variant="ghost" icon={<Pencil className="size-3.5" />} onClick={() => setEditing(true)}>Edit</Button>}>
              <dl className="grid grid-cols-[110px_1fr] gap-y-2 text-[13px]">
                <dt className="text-muted">Contact</dt><dd>{lead.contact_name || "–"}{lead.contact_role ? `, ${lead.contact_role}` : ""}</dd>
                <dt className="text-muted">Email</dt><dd className="break-all">{lead.email || "–"}{lead.email && lead.email_kind && <span className="ml-2 text-[12px] text-muted">{lead.email_kind === "person" ? "(a person's own address)" : "(shared inbox)"}</span>}</dd>
                <dt className="text-muted">Phone</dt><dd>{lead.phone || "–"}</dd>
                <dt className="text-muted">Location</dt><dd>{[lead.city, lead.country].filter(Boolean).join(", ") || "–"}</dd>
                <dt className="text-muted">Lead score</dt><dd><ScorePill score={lead.score} /></dd>
                <dt className="text-muted">Found</dt><dd>{dateTime(lead.created_at)}</dd>
                {camps.length > 1 && <>
                  <dt className="self-center text-muted">Campaign</dt>
                  <dd>{movable ? (
                    <Select aria-label="Campaign" value={String(camp?.id ?? "")} disabled={move.isPending} className="h-8 text-[13px]"
                      onChange={async (e) => { const v = e.target.value; const to = camps.find((c) => String(c.id) === v);
                        if (to && await confirm({ title: `Move to ${to.name}?`, body: "Future emails for this lead will speak for that business.", confirm: "Move" })) move.mutate(v); }}>
                      {camps.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                    </Select>) : <span title="In a conversation: can't move now">{camp?.name}</span>}</dd>
                </>}
              </dl>
            </Panel>
            <Panel title="Why they're a lead">
              <p className="text-[13.5px] leading-relaxed">{lead.signal || lead.fit_reason || "No signal recorded yet. Run the qualifier to get a reason."}</p>
              {lead.signal_url && <a href={safeHref(lead.signal_url)} target="_blank" rel="noopener noreferrer" className="mt-2 inline-flex items-center gap-1 text-[13px] text-pine hover:underline">Source <ExternalLink className="size-3" /></a>}
            </Panel>
            <Panel title="Next step">
              <NextStep lead={lead} messages={data.messages} deals={data.deals} />
            </Panel>
            <CallCard leadId={lead.id} />
          </div>
        )}

        {tab === "audit" && (data.audit ? (
          <Panel>
            <div className="mb-5 flex flex-wrap items-center gap-4">
              <HealthRing value={health(data.audit.issues)} size={64} />
              <div className="text-[13px] text-muted">
                <div>Audited {dateTime(data.audit.created_at)} · {data.audit.issues.length} issues</div>
                {data.audit.facts.load_seconds != null && <div>Homepage loaded in {String(data.audit.facts.load_seconds)}s{data.audit.facts.platform ? ` · built on ${String(data.audit.facts.platform)}` : ""}</div>}
                <div>Prospect opened the report {lead.audit_views} time{lead.audit_views === 1 ? "" : "s"}</div>
              </div>
              <div className="ml-auto"><ReportActions url={data.report_url} /></div>
            </div>
            <IssueBreakdown issues={data.audit.issues} />
            <p className="mt-5 text-[13px] text-muted">Emails found: {data.audit.facts.emails_found?.join(", ") || "none"}</p>
          </Panel>
        ) : <Panel><EmptyState title="Not audited yet" action={lead.website ? <Button variant="primary" loading={audit.isPending} onClick={() => audit.mutate()}>Run audit</Button> : undefined} body={lead.website ? undefined : "Add a website to audit this lead."} /></Panel>)}

        {tab === "qualification" && (
          <Panel>
            <dl className="grid grid-cols-[150px_1fr] gap-y-2.5 text-[13.5px]">
              <dt className="text-muted">Result</dt>
              <dd>{["new", "audited"].includes(lead.status) ? "Not qualified yet" : lead.status === "disqualified" ? <Badge tone="bg-danger-tint text-danger">Not a fit</Badge> : <Badge tone="bg-pine-tint text-pine">Good fit</Badge>}</dd>
              <dt className="text-muted">Reason</dt><dd>{lead.fit_reason || "–"}</dd>
              <dt className="text-muted">Decision maker</dt><dd>{lead.contact_name ? `${lead.contact_name}${lead.contact_role ? ` (${lead.contact_role})` : ""}` : "Not found on the website"}</dd>
              <dt className="text-muted">Lead score</dt><dd><ScorePill score={lead.score} /></dd>
              <dt className="text-muted">FITS score</dt><dd><FitsLine lead={lead} /></dd>
            </dl>
            {lead.status === "audited" && <Button className="mt-4" variant="primary" loading={qualify.isPending} onClick={() => qualify.mutate()}>Qualify now</Button>}
          </Panel>
        )}

        {tab === "emails" && (outgoing.length ? <div className="space-y-3">{outgoing.map((m) => <EmailCard key={m.id} m={{ ...m, email: lead.email || undefined, contact_name: lead.contact_name || undefined }} />)}</div>
          : <Panel><EmptyState title="No emails yet" body={lead.status === "ready" ? "Email 1 is written and scheduled on the next run." : "Emails start after the lead is qualified."} /></Panel>)}

        {tab === "conversations" && <Conversation lead={lead} messages={data.messages} />}

        {tab === "timeline" && (
          <Panel pad={false}>
            {data.events.length ? <ol className="divide-y divide-line">{data.events.map((e) => (
              <li key={e.id} className="flex gap-4 px-4 py-2.5 text-[13px]">
                <span className="w-32 shrink-0 text-muted">{dateTime(e.created_at)}</span>
                <span className="min-w-0"><span className="font-medium">{eventLabel(e.type)}</span>{e.detail && <span className="block truncate text-[12.5px] text-muted">{e.detail}</span>}</span>
              </li>))}</ol> : <EmptyState title="No activity yet" />}
          </Panel>
        )}

        {tab === "proposals" && (
          <Panel pad={false} action={<Link href={`/proposals/edit?lead=${lead.id}`}><Button size="sm" variant="primary">New proposal</Button></Link>} title="Proposals">
            {data.deals.length ? <ul className="divide-y divide-line">{data.deals.map((d) => (
              <li key={d.id} className="flex items-center justify-between gap-3 px-4 py-3">
                <div><Link href={`/proposals/edit?id=${d.id}`} className="font-medium hover:text-pine">{d.package} · {d.billing} · {d.seats} seat{d.seats === 1 ? "" : "s"}</Link>
                  <div className="text-[12.5px] text-muted">Created {dateTime(d.created_at)} · opened {d.views}×</div></div>
                <div className="text-right"><div className="num font-medium">{money(d.first_payment)}</div><StatusBadge status={d.status} label={{ draft: "Draft", sent: "Sent", paid: "Paid" }[d.status]} /></div>
              </li>))}</ul> : <EmptyState title="No proposals yet" body="Create one after your sales call." />}
          </Panel>
        )}

        {tab === "notes" && <Notes leadId={lead.id} notes={data.notes} />}
      </div>
      <EditLead lead={lead} open={editing} onClose={() => setEditing(false)} onSaved={refresh} />
    </>
  );
}

function NextStep({ lead, messages, deals }: { lead: Lead; messages: Message[]; deals: DealRow[] }) {
  const scheduled = messages.find((m) => m.status === "approved" && m.kind !== "inbound");
  const waiting = messages.find((m) => ["escalated", "draft"].includes(m.status));
  const draft = deals.find((d) => d.status === "draft");
  let text = "Nothing to do. The agent is handling this lead.";
  if (waiting) text = "A reply is waiting for your approval (see Conversations).";
  else if (draft) text = "A proposal draft is ready for you to review and send.";
  else if (lead.status === "meeting_booked") text = "After your call, create the proposal.";
  else if (scheduled) text = `${messageLabel(scheduled)} goes out ${scheduled.scheduled_at ? dateTime(scheduled.scheduled_at) : "on the next run"}.`;
  else if (lead.status === "audited") text = "Qualify this lead to start emailing.";
  else if (lead.status === "proposal_sent") text = "Waiting for payment. Follow-ups go out automatically.";
  return <p className="text-[13.5px] leading-relaxed">{text}</p>;
}

function Conversation({ lead, messages }: { lead: Lead; messages: Message[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [text, setText] = useState("");
  const thread = messages.filter((m) => m.status === "sent" || m.kind === "inbound");
  const pending = messages.filter((m) => m.kind === "reply" && ["escalated", "draft", "approved"].includes(m.status));
  const send = useMutation({
    mutationFn: () => api.post(`/leads/${lead.id}/reply`, { body: text }),
    onSuccess: () => { setText(""); qc.invalidateQueries({ queryKey: ["lead", String(lead.id)] }); toast.success("Reply queued. It goes out on the next run."); },
    onError: toast.error,
  });
  if (!messages.some((m) => m.kind === "inbound")) return <Panel><EmptyState title="No replies yet" body="When the prospect replies, the conversation shows here." /></Panel>;
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <Panel title="Conversation" pad={false}>
        <ol className="max-h-[620px] space-y-3 overflow-y-auto p-4">{thread.map((m) => (
          <li key={m.id} className={cx("max-w-[92%] rounded-[var(--radius-panel)] border px-3.5 py-2.5", m.kind === "inbound" ? "border-line bg-canvas" : "ml-auto border-pine/20 bg-pine-tint/40")}>
            <div className="mb-1 flex items-center gap-2 text-[12px] text-muted">
              <b className="font-medium text-ink">{m.kind === "inbound" ? lead.contact_name || lead.email : "You"}</b>
              {m.category && <Badge>{CATEGORY_LABEL[m.category] || m.category}</Badge>}
              <span className="ml-auto">{dateTime(m.sent_at || m.created_at)}</span>
            </div>
            <pre className="whitespace-pre-wrap font-[inherit] text-[13.5px] leading-relaxed">{m.body}</pre>
            {m.kind === "inbound" && <Attachments json={m.attachments} />}
          </li>))}</ol>
      </Panel>
      <div className="space-y-3">
        {pending.map((m) => <EmailCard key={m.id} m={{ ...m, email: lead.email || undefined, contact_name: lead.contact_name || undefined }} />)}
        <Panel title="Write your own reply">
          <Textarea aria-label="Your reply" value={text} onChange={(e) => setText(e.target.value)} placeholder="Your signature is added automatically." className="min-h-32" />
          <div className="mt-2 flex justify-end"><Button variant="primary" disabled={!text.trim()} loading={send.isPending} onClick={() => send.mutate()}>Send reply</Button></div>
        </Panel>
      </div>
    </div>
  );
}

function Notes({ leadId, notes }: { leadId: number; notes: { id: number; body: string; created_at: string }[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [text, setText] = useState("");
  const inv = () => qc.invalidateQueries({ queryKey: ["lead", String(leadId)] });
  const add = useMutation({ mutationFn: () => api.post(`/leads/${leadId}/notes`, { body: text }), onSuccess: () => { setText(""); inv(); }, onError: toast.error });
  const del = useMutation({ mutationFn: (id: number) => api.del(`/notes/${id}`), onSuccess: inv, onError: toast.error });
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
      <Panel pad={false}>
        {notes.length ? <ul className="divide-y divide-line">{notes.map((n) => (
          <li key={n.id} className="group px-4 py-3">
            <div className="flex items-center justify-between text-[12px] text-muted">{dateTime(n.created_at)}
              <button className="opacity-0 hover:text-danger group-hover:opacity-100 focus:opacity-100" onClick={() => del.mutate(n.id)} aria-label="Delete note"><Trash2 className="size-3.5" /></button></div>
            <p className="mt-1 whitespace-pre-wrap text-[13.5px]">{n.body}</p>
          </li>))}</ul> : <EmptyState title="No notes yet" body="Keep call notes, objections and next steps here." />}
      </Panel>
      <Panel title="Add a note">
        <Textarea aria-label="Note" value={text} onChange={(e) => setText(e.target.value)} />
        <Button className="mt-2 w-full" variant="primary" disabled={!text.trim()} loading={add.isPending} onClick={() => add.mutate()}>Save note</Button>
      </Panel>
    </div>
  );
}

function EditLead({ lead, open, onClose, onSaved }: { lead: Lead; open: boolean; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [f, setF] = useState({ company: lead.company, contact_name: lead.contact_name || "", contact_role: lead.contact_role || "", email: lead.email || "", phone: lead.phone || "", website: lead.website || "", city: lead.city || "" });
  const m = useMutation({ mutationFn: () => api.patch(`/leads/${lead.id}`, f), onSuccess: () => { onSaved(); onClose(); toast.success("Lead updated."); }, onError: toast.error });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Dialog open={open} onClose={onClose} title="Edit lead" footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={m.isPending} onClick={() => m.mutate()}>Save changes</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Company" htmlFor="ec"><Input id="ec" value={f.company} onChange={set("company")} /></Field>
        <Field label="Website" htmlFor="ew"><Input id="ew" value={f.website} onChange={set("website")} /></Field>
        <Field label="Contact name" htmlFor="en"><Input id="en" value={f.contact_name} onChange={set("contact_name")} /></Field>
        <Field label="Role" htmlFor="er"><Input id="er" value={f.contact_role} onChange={set("contact_role")} /></Field>
        <Field label="Email" htmlFor="ee"><Input id="ee" type="email" value={f.email} onChange={set("email")} /></Field>
        <Field label="Phone" htmlFor="ep"><Input id="ep" value={f.phone} onChange={set("phone")} /></Field>
        <Field label="City" htmlFor="ey"><Input id="ey" value={f.city} onChange={set("city")} /></Field>
      </div>
    </Dialog>
  );
}

export default function LeadPage() {
  return <Suspense fallback={<SkeletonRows rows={10} />}><LeadView /></Suspense>;
}


const NETWORKS: Record<string, string> = { linkedin: "LinkedIn", facebook: "Facebook", instagram: "Instagram", x: "X", youtube: "YouTube", tiktok: "TikTok" };

/** The business's own social media pages, found on its website. */
function Socials({ json }: { json?: string | null }) {
  let list: [string, string][] = [];
  try { list = Object.entries(json ? (JSON.parse(json) as Record<string, string>) : {}); } catch { list = []; }
  if (!list.length) return null;
  return (
    <p className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[13px]">
      {list.map(([k, url]) => <a key={k} href={safeHref(url)} target="_blank" rel="noopener noreferrer nofollow" className="inline-flex items-center gap-1 text-pine hover:underline">{NETWORKS[k] || k}<ExternalLink className="size-3" /></a>)}
    </p>
  );
}


const FITS_LABELS: Record<string, string> = { hot: "Hot", follow_up: "Follow up", nurture: "Nurture", recycle: "Recycle" };

function FitsLine({ lead }: { lead: Lead }) {
  if (lead.fits == null) return <>–</>;
  let d: Record<string, number | string> = {};
  try { d = JSON.parse(lead.fits_detail || "{}"); } catch { d = {}; }
  const tier = typeof d.tier === "string" ? FITS_LABELS[d.tier] : undefined;
  return (
    <span>
      {lead.fits}/100{tier ? ` · ${tier}` : ""}
      <span className="block text-muted text-[12.5px]">
        Firmographics {d.firmographics ?? "–"} · Intent {d.intent ?? "–"} · Timing {d.timing ?? "–"} · Solution {d.solution ?? "–"} (each out of 25)
      </span>
    </span>
  );
}


type CallInfo = { call: { id: number; status: string; start_at: string; end_at: string | null; lead_tz: string | null; note: string | null;
  outcome: string | null; can_mark: boolean } | null; prep: { text: string; made_at: string } | null };

function CallCard({ leadId }: { leadId: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const key = ["lead-call", String(leadId)];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<CallInfo>(`/leads/${leadId}/call`) });
  const inv = () => { qc.invalidateQueries({ queryKey: key }); qc.invalidateQueries({ queryKey: ["lead", String(leadId)] }); };
  const prep = useMutation({ mutationFn: () => api.post(`/leads/${leadId}/call/prep`), onSuccess: () => { inv(); toast.success("Call brief ready."); }, onError: toast.error });
  const [held, setHeld] = useState(false);
  const [notes, setNotes] = useState("");
  const [next, setNext] = useState("");
  const mark = useMutation({ mutationFn: (outcome: string) => api.post(`/bookings/${q.data?.call?.id}/outcome`, outcome === "held" ? { outcome, notes, next_step: next } : { outcome }),
    onSuccess: (_r, outcome) => { inv(); setHeld(false);
      toast.success(outcome === "no_show" ? "Marked. A friendly email to pick a new time is on its way (or waiting for your approval)."
        : notes.trim() ? "Saved. The recap email is drafted - check it in Today if it waits for you." : "Marked as held."); },
    onError: toast.error });
  if (q.isLoading) return <Panel title="Call" className="lg:col-span-3"><SkeletonRows rows={2} /></Panel>;
  if (q.error) return <Panel title="Call" className="lg:col-span-3"><ErrorState error={q.error} retry={() => q.refetch()} /></Panel>;
  const call = q.data?.call;
  if (!call) return null;
  const outcome = call.outcome === "held" ? "Call happened" : call.outcome === "no_show" ? "They didn't show" : call.status === "cancelled" ? "Cancelled" : null;
  return (
    <Panel title="Call" className="lg:col-span-3"
      action={call.status === "booked" && !call.outcome ? <Button size="sm" variant="ghost" icon={<Sparkles className="size-3.5" />} loading={prep.isPending} onClick={() => prep.mutate()}>{q.data?.prep ? "Refresh brief" : "Make call brief"}</Button> : undefined}>
      <p className="text-[13.5px]">{dateTime(call.start_at)}{outcome && <span className="ml-2"><Badge>{outcome}</Badge></span>}</p>
      {call.can_mark && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" variant="primary" onClick={() => setHeld(true)}>Call happened</Button>
          <Button size="sm" loading={mark.isPending && mark.variables === "no_show"} onClick={() => mark.mutate("no_show")}>They didn&apos;t show</Button>
        </div>
      )}
      <Dialog open={held} onClose={() => setHeld(false)} title="How did the call go?"
        footer={<><Button onClick={() => setHeld(false)}>Cancel</Button><Button variant="primary" loading={mark.isPending} onClick={() => mark.mutate("held")}>{notes.trim() ? "Save and draft recap" : "Mark as held"}</Button></>}>
        <Field label="Call notes (optional)" htmlFor="call-notes" hint="One point per line. With notes, AdxLead drafts a short recap email to them.">
          <Textarea id="call-notes" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder={"2 React developers\nstart in January\nCFO approves the budget"} />
        </Field>
        <Field label="Next step" htmlFor="call-next" hint="A date in it means the recap waits for your OK.">
          <Input id="call-next" value={next} onChange={(e) => setNext(e.target.value)} placeholder="I'll send the proposal by Thursday" />
        </Field>
      </Dialog>
      {q.data?.prep ? (
        <div className="mt-3">
          <p className="text-[12px] text-muted">Call brief, made {dateTime(q.data.prep.made_at)}</p>
          <pre className="mt-1 whitespace-pre-wrap font-sans text-[13px] leading-relaxed">{q.data.prep.text}</pre>
        </div>
      ) : call.status === "booked" && !call.outcome ? <p className="mt-2 text-[13px] text-muted">The call brief comes with your reminder an hour before the call, or make it now.</p> : null}
    </Panel>
  );
}
