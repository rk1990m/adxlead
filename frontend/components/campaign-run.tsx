"use client";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Job } from "@/lib/api";
import { useJob } from "@/lib/hooks";
import { Button, Dialog, Field, Input } from "@/components/ui";
import { JobBar } from "@/components/shared";
import { useToast } from "@/components/ui/feedback";

type SendingState = { status: string; autopilot_paused: boolean; ready_leads: number; waiting_approval: number; queued: number; sent_today: number;
  per_day: number; mailboxes: number; gap_minutes: number; window: "morning" | "workday"; find_today: number | null };

type Preview = { emails: { id: number; to: string; company: string; name: string; subject: string; body: string; status: string }[];
  waiting: number; ready_leads: number };

const REFRESH = [["campaigns"], ["leads"], ["overview"], ["today"], ["meta"]];

/** The campaign's Find leads button: how many, then a background search + quality check with progress. */
export function FindLeads({ campaignId, name }: { campaignId: number; name: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" onClick={() => setOpen(true)}>Find leads</Button>
      {open && <FindDialog campaignId={campaignId} name={name} onClose={() => setOpen(false)} />}
    </>
  );
}

function FindDialog({ campaignId, name, onClose }: { campaignId: number; name: string; onClose: () => void }) {
  const toast = useToast();
  const info = useQuery({ queryKey: ["find-cap", campaignId], queryFn: () => api.get<{ cap: number }>(`/campaigns/${campaignId}/find`) });
  const cap = info.data?.cap ?? 0;
  const [count, setCount] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId, REFRESH);
  const want = Math.max(1, Math.min(cap || 1, Number(count) || Math.min(cap, 200)));
  const start = useMutation({
    mutationFn: () => api.post<{ job: Job }>(`/campaigns/${campaignId}/find`, { count: want }),
    onSuccess: (r) => setJobId(r.job.id),
    onError: toast.error,
  });
  const done = job && job.status !== "running";
  const res = (job?.result || {}) as { new_leads?: number; ready?: number; asked?: number };
  return (
    <Dialog open onClose={onClose} title={`Find leads for ${name}`}
      footer={jobId ? <Button variant={done ? "primary" : "ghost"} onClick={onClose}>{done ? "Done" : "Keep it running and close"}</Button> : <>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" loading={start.isPending} disabled={!cap} onClick={() => start.mutate()}>Find {want.toLocaleString()} leads</Button>
      </>}>
      {!jobId ? (
        <div className="space-y-3 text-[13.5px]">
          <p className="text-muted">Searches the businesses already in the database first, then Google Maps and the job boards this campaign uses. Each website is checked, emails are found and leads that don&apos;t fit are left out.</p>
          {info.isLoading ? null : cap > 0 ? (
            <Field label="How many new leads" hint={`Up to ${cap.toLocaleString()} at a time on your plan.`} htmlFor="find-count">
              <Input id="find-count" type="number" inputMode="numeric" min={1} max={cap} value={count} placeholder={String(Math.min(cap, 200))}
                onChange={(e) => setCount(e.target.value)} />
            </Field>
          ) : <p role="alert" className="rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-amber">Your plan has no new leads left right now.</p>}
          <p className="text-[12.5px] text-muted">More business types and cities find more leads. Big searches can take a while; you can close this and keep working.</p>
        </div>
      ) : (
        <div className="space-y-3 text-[13.5px]">
          <JobBar job={job} />
          {done && job?.status === "done" && <p>
            {res.new_leads ? `${res.new_leads.toLocaleString()} new leads found, ${(res.ready ?? 0).toLocaleString()} ready to email.` : "No new leads this time."}
            {res.asked && (res.new_leads ?? 0) < res.asked ? " Add more business types or cities to the campaign to find more." : ""}
          </p>}
        </div>
      )}
    </Dialog>
  );
}

/** The campaign's Start sending button: approve the waiting emails and let them go out one every few minutes. */
export function StartSending({ campaignId, name }: { campaignId: number; name: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" variant="primary" onClick={() => setOpen(true)}>Start sending</Button>
      {open && <SendDialog campaignId={campaignId} name={name} onClose={() => setOpen(false)} />}
    </>
  );
}

function SendDialog({ campaignId, name, onClose }: { campaignId: number; name: string; onClose: () => void }) {
  const toast = useToast();
  const q = useQuery({ queryKey: ["sending", campaignId], queryFn: () => api.get<SendingState>(`/campaigns/${campaignId}/sending`) });
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId, [...REFRESH, ["sending", String(campaignId)]]);
  const [seen, setSeen] = useState(0);
  const pv = useMutation({ mutationFn: () => api.post<Preview>(`/campaigns/${campaignId}/sending-preview`, {}), onError: toast.error });
  const go = useMutation({
    mutationFn: () => api.post<{ job: Job }>(`/campaigns/${campaignId}/start-sending`, { confirm: true }),
    onSuccess: (r) => setJobId(r.job.id),
    onError: toast.error,
  });
  const s = q.data;
  const total = s ? s.ready_leads + s.waiting_approval + s.queued : 0;
  const days = s && s.per_day ? Math.ceil(total / s.per_day) : 0;
  const res = (job?.result || {}) as Partial<SendingState> & { approved?: number };
  const done = job && job.status !== "running";
  return (
    <Dialog open onClose={onClose} title={`Start sending: ${name}`}
      footer={jobId ? <Button variant="primary" onClick={onClose}>{done ? "Done" : "Close"}</Button> : <>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" loading={go.isPending} disabled={!s || !s.mailboxes} onClick={() => go.mutate()}>{total ? "Approve and start sending" : "Start campaign"}</Button>
      </>}>
      {!s ? null : !jobId ? (
        <div className="space-y-3 text-[13.5px]">
          <ul className="space-y-1">
            <li>{s.ready_leads.toLocaleString()} leads ready for a first email</li>
            <li>{s.waiting_approval.toLocaleString()} emails waiting for your approval</li>
            <li>{s.queued.toLocaleString()} already approved and waiting to go</li>
          </ul>
          {s.autopilot_paused && <p className="rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-amber">Sending is paused for the whole account. The emails are written and approved now, and go out once you turn on the Autopilot switch at the top.</p>}
          {!total && <p className="text-muted">Nothing to send yet. Starting the campaign lets it look for leads every day and email the ones that fit, at the pace below. Or press Find leads first.</p>}
          {!s.mailboxes ? <p role="alert" className="rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-amber">This campaign has no active mailbox. Add one on the Mailboxes page first.</p> : <>
            <p>{total ? "Every waiting email is approved. Then one" : "One"} email goes from each mailbox every {s.gap_minutes} minute{s.gap_minutes === 1 ? "" : "s"}, {s.window === "workday" ? "during the lead's working day (9:00 to 17:30)" : "in the lead's morning (9:00 to 11:30)"} on weekdays, up to {s.per_day.toLocaleString()} a day{s.mailboxes > 1 ? ` across ${s.mailboxes} mailboxes` : ""}.</p>
            {s.find_today !== null && <p className="text-muted">{s.find_today ? `Tomorrow morning's search will look for about ${s.find_today.toLocaleString()} new leads to keep these mailboxes busy.` : "Enough leads are waiting for these mailboxes, so the morning search will skip until they are sent."}</p>}
            {days > 1 && <p className="text-muted">At that pace these take about {days} working days. Add mailboxes to send more each day.</p>}
            {total > 0 && (!pv.data ? (
              <Button size="sm" loading={pv.isPending} onClick={() => pv.mutate()}>See the first emails before sending</Button>
            ) : pv.data.emails.length === 0 ? <p className="text-muted">No email could be written yet (the leads may be waiting for a check). Nothing was sent.</p> : (
              <div className="rounded-[var(--radius-control)] border border-line">
                <div className="flex items-center justify-between gap-2 border-b border-line px-3 py-2 text-[12.5px]">
                  <span>Email {seen + 1} of {pv.data.emails.length} shown{pv.data.waiting > pv.data.emails.length ? ` (${pv.data.waiting.toLocaleString()} written so far)` : ""}</span>
                  <span className="flex gap-1">
                    <Button size="sm" variant="ghost" disabled={seen === 0} onClick={() => setSeen(seen - 1)}>Previous</Button>
                    <Button size="sm" variant="ghost" disabled={seen >= pv.data.emails.length - 1} onClick={() => setSeen(seen + 1)}>Next</Button>
                  </span>
                </div>
                {(() => { const e = pv.data.emails[Math.min(seen, pv.data.emails.length - 1)]; return (
                  <div className="space-y-1 px-3 py-2">
                    <p className="text-[12.5px] text-muted">To {e.name ? `${e.name}, ` : ""}{e.company} &lt;{e.to}&gt;</p>
                    <p className="font-medium">{e.subject}</p>
                    <pre className="max-h-64 overflow-y-auto whitespace-pre-wrap font-[inherit] text-[13px]">{e.body}</pre>
                  </div>); })()}
                <p className="border-t border-line px-3 py-2 text-[12.5px] text-muted">Nothing has been sent. To change an email, edit it on the Emails page; the campaign&apos;s email formats change all of them.</p>
              </div>
            ))}
            <p className="text-[12.5px] text-muted">Follow-ups are written and sent the same way later. You can pause the campaign at any time.</p>
          </>}
        </div>
      ) : (
        <div className="space-y-3 text-[13.5px]">
          <JobBar job={job} />
          {done && job?.status === "done" && s.autopilot_paused && <p role="alert" className="rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-amber">Sending is paused for the whole account (the Autopilot switch at the top). Read the emails on the Emails page, then turn the switch on to send.</p>}
          {done && job?.status === "done" && <p>{(res.approved ?? 0).toLocaleString()} emails approved. {(res.queued ?? 0).toLocaleString()} are lined up and go out one every {s.gap_minutes} minutes from each mailbox.</p>}
        </div>
      )}
    </Dialog>
  );
}
