"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed, Copy, PauseCircle } from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button, Checkbox, EmptyState, ErrorState, Field, Input, Panel, SkeletonRows, Textarea, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { ago } from "@/lib/format";

type DnsRecord = { type: string; name: string; value: string; priority?: number; for: string };
type Domain = { domain: string; status: "pending" | "verified" | "failed"; mail_from: string; mail_from_status: string | null;
  error: string | null; checked_at: string | null; records: DnsRecord[] };
type Counts = Record<"queued" | "sent" | "delivered" | "bounced" | "complained" | "skipped" | "failed", number>;
type NewsCampaign = { id: number; subject: string; status: string; note: string | null; total: number; audience: string[];
  created_at: string; finished_at: string | null; counts: Counts };
type Overview = {
  ready: boolean; domain: Domain | null; stage: string; stage_text: string; paused_reason: string | null; stage_left: number | null;
  allowance: { monthly: number | null; used: number; monthly_left: number | null; credits: number; left: number | null };
  audiences: { id: string; label: string }[]; audience_counts: Record<string, number>; campaigns: NewsCampaign[];
  link_domain: boolean; postal_address: boolean; list: { active: number; unsubscribed: number; bounced: number };
};

const STATUS: Record<string, string> = { draft: "Draft", sending: "Sending", waiting: "Waiting", sent: "Sent", stopped: "Stopped" };
const fmt = (n: number) => n.toLocaleString("en-IN");

/** AdxLead Bulk: newsletters to people who already know you, from your own domain, through AdxLead's sending. */
export function NewsletterPanel() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["newsletter"], queryFn: () => api.get<Overview>("/newsletter"), refetchInterval: 60_000 });
  const set = (o: Overview) => qc.setQueryData(["newsletter"], o);
  const inv = () => qc.invalidateQueries({ queryKey: ["newsletter"] });

  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  if (!q.data) return <SkeletonRows rows={6} />;
  const o = q.data;
  const verified = o.domain?.status === "verified";

  return (
    <div className="space-y-5">
      <Panel>
        <div className="max-w-[72ch] space-y-2 text-[13.5px]">
          <h2 className="flex flex-wrap items-center gap-2 text-[15px] font-semibold">Newsletters
            {o.stage === "paused" ? <Badge tone="bg-amber-tint text-amber"><PauseCircle className="size-3" /> Paused</Badge>
              : <Badge tone="bg-sunken text-ink">{o.stage_text}</Badge>}</h2>
          <p className="text-muted">One email to many people at once: your clients, people who replied to you, people who contacted you first and people who booked a call. It goes from your own domain. Leads you only found and cold-emailed are never included.</p>
          <p className="text-muted">
            {o.allowance.left === null ? "No monthly limit on your account."
              : <>This month: {fmt(o.allowance.used)} sent, {fmt(o.allowance.monthly_left ?? 0)} of {fmt(o.allowance.monthly ?? 0)} included emails left
                {o.allowance.credits > 0 && <>, plus {fmt(o.allowance.credits)} from packs</>}.</>}
          </p>
          {o.stage !== "full" && o.stage !== "paused" && <p className="text-muted">New accounts send {o.stage === "test1" ? "100" : "200"} emails first. If under 3% bounce and nobody marks them as spam, the next step opens 24 hours later.</p>}
          {o.paused_reason && <p className="text-danger">{o.paused_reason} AdxLead reviews paused accounts and replies by email.</p>}
          {!o.ready && <p className="text-amber">Sending isn&apos;t switched on for AdxLead yet. You can set up your domain now.</p>}
        </div>
      </Panel>

      <DomainStep o={o} onChange={set} />
      <ListStep o={o} onChange={set} inv={inv} />
      {verified && <Compose o={o} onCreated={set} />}
      {verified && <History o={o} onChange={set} inv={inv} />}
    </div>
  );
}

function StepCard({ n, title, done, help, children }: { n: number; title: string; done: boolean; help?: string; children: React.ReactNode }) {
  return (
    <Panel>
      <h3 className="mb-1 flex items-center gap-2 text-[14px] font-semibold">
        {done ? <CheckCircle2 className="size-4 text-pine" aria-hidden /> : <CircleDashed className="size-4 text-muted" aria-hidden />}
        <span>{n}. {title}</span>
      </h3>
      {help && <p className="mb-3 max-w-[72ch] text-[13px] text-muted">{help}</p>}
      {children}
    </Panel>
  );
}

function DomainStep({ o, onChange }: { o: Overview; onChange: (o: Overview) => void }) {
  const toast = useToast();
  const [value, setValue] = useState("");
  const add = useMutation({
    mutationFn: () => api.post<{ domain: Domain }>("/newsletter/domain", { domain: value }),
    onSuccess: (r) => { onChange({ ...o, domain: r.domain }); setValue(""); toast.success("Domain added. Now add the records below to your DNS."); },
    onError: toast.error,
  });
  const check = useMutation({
    mutationFn: () => api.post<{ domain: Domain }>("/newsletter/domain/check", {}),
    onSuccess: (r) => { onChange({ ...o, domain: r.domain }); r.domain.status === "verified" ? toast.success("Verified. You can send newsletters now.") : toast.success("Not verified yet. DNS changes can take up to an hour."); },
    onError: toast.error,
  });
  const d = o.domain;
  const copy = (t: string) => navigator.clipboard?.writeText(t).then(() => toast.success("Copied."));
  return (
    <StepCard n={1} title="Your sending domain" done={d?.status === "verified"}
      help="Newsletters go from an address on your own domain. We suggest a subdomain like news.yourbusiness.com, so your normal email keeps its own reputation.">
      {(!d || d.status === "failed") && (
        <form className="flex max-w-xl flex-col gap-2 sm:flex-row sm:items-end" onSubmit={(e) => { e.preventDefault(); if (value.trim()) add.mutate(); }}>
          <div className="flex-1"><Field label="Domain" htmlFor="news-domain" hint="Only the domain, without https:// or an email address">
            <Input id="news-domain" placeholder="news.yourbusiness.com" value={value} onChange={(e) => setValue(e.target.value)} />
          </Field></div>
          <Button type="submit" variant="primary" loading={add.isPending} disabled={!value.trim()}>Add domain</Button>
        </form>
      )}
      {d && (
        <div className="space-y-3">
          <p className="flex flex-wrap items-center gap-2 text-[13px]">
            <span className="font-medium">{d.domain}</span>
            {d.status === "verified" ? <Badge tone="bg-pine-tint text-pine">Verified</Badge>
              : d.status === "failed" ? <Badge tone="bg-amber-tint text-amber">Not verified</Badge> : <Badge tone="bg-sunken text-muted">Waiting for DNS</Badge>}
            {d.checked_at && <span className="text-muted">checked {ago(d.checked_at)}</span>}
          </p>
          {d.error && <p className="text-[13px] text-danger">{d.error}</p>}
          {d.status !== "verified" && <>
            <p className="max-w-[72ch] text-[13px] text-muted">Add these records where your domain&apos;s DNS is managed (GoDaddy, Hostinger, Cloudflare...). In most panels the name is only the part before your main domain. Then press Check.</p>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-[13px]">
                <thead className="text-muted"><tr><th className="py-1.5 pr-3 font-medium">Type</th><th className="py-1.5 pr-3 font-medium">Name</th><th className="py-1.5 pr-3 font-medium">Value</th><th className="py-1.5 font-medium">For</th></tr></thead>
                <tbody>
                  {d.records.map((r) => (
                    <tr key={r.type + r.name + r.value} className="border-t border-line align-top">
                      <td className="py-2 pr-3">{r.type}</td>
                      <td className="py-2 pr-3"><CopyText text={r.name} onCopy={copy} /></td>
                      <td className="py-2 pr-3"><CopyText text={r.value} onCopy={copy} />{r.priority !== undefined && <span className="text-muted"> priority {r.priority}</span>}</td>
                      <td className="py-2 text-muted">{r.for}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Button variant="primary" loading={check.isPending} onClick={() => check.mutate()}>Check</Button>
          </>}
        </div>
      )}
    </StepCard>
  );
}

function CopyText({ text, onCopy }: { text: string; onCopy: (t: string) => void }) {
  return (
    <button type="button" onClick={() => onCopy(text)} className="group inline-flex max-w-full items-start gap-1 break-all text-left hover:text-pine" aria-label={`Copy ${text}`}>
      <span>{text}</span><Copy className="mt-0.5 size-3.5 shrink-0 text-muted group-hover:text-pine" aria-hidden />
    </button>
  );
}

function ListStep({ o, onChange, inv }: { o: Overview; onChange: (o: Overview) => void; inv: () => void }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [file, setFile] = useState<File | null>(null);
  const [consent, setConsent] = useState("");
  const [agreed, setAgreed] = useState(false);
  const up = useMutation({
    mutationFn: () => { const fd = new FormData(); fd.append("file", file as File); fd.append("consent", consent); fd.append("confirm", agreed ? "yes" : "");
      return api.upload<{ added: number; duplicates: number; skipped: number; unsubscribed_or_bounced: number; list: Overview["list"] }>("/newsletter/contacts", fd); },
    onSuccess: (r) => { onChange({ ...o, list: r.list }); setFile(null); inv();
      toast.success(`${fmt(r.added)} added${r.duplicates ? `, ${fmt(r.duplicates)} already on the list` : ""}${r.skipped ? `, ${fmt(r.skipped)} without a valid email` : ""}${r.unsubscribed_or_bounced ? `, ${fmt(r.unsubscribed_or_bounced)} left out (unsubscribed or bounced)` : ""}.`); },
    onError: toast.error,
  });
  const clear = useMutation({
    mutationFn: () => api.post<{ list: Overview["list"] }>("/newsletter/contacts/clear", { confirm: true }),
    onSuccess: (r) => { onChange({ ...o, list: r.list }); inv(); toast.success("List deleted."); }, onError: toast.error,
  });
  return (
    <StepCard n={2} title="Your own list (optional)" done={o.list.active > 0}
      help="Add people who agreed to hear from you outside AdxLead, such as newsletter sign-ups on your website. Never bought, rented or copied lists: those bounce and get reported, and sending stops for your account.">
      <p className="mb-3 text-[13px]">{fmt(o.list.active)} people on your list{o.list.unsubscribed ? `, ${fmt(o.list.unsubscribed)} unsubscribed` : ""}{o.list.bounced ? `, ${fmt(o.list.bounced)} bounced` : ""}.</p>
      <form className="grid max-w-2xl gap-3" onSubmit={(e) => { e.preventDefault(); up.mutate(); }}>
        <Field label="CSV file" htmlFor="nl-csv" hint="Columns: email (needed), name, company. Up to 20,000 rows, 5 MB.">
          <Input id="nl-csv" type="file" accept=".csv,text/csv" onChange={(e) => setFile(e.target.files?.[0] || null)} />
        </Field>
        <Field label="How did these people agree?" htmlFor="nl-consent" hint="Kept with each contact, e.g. 'Signed up for our newsletter on our website, 2025-2026'">
          <Input id="nl-consent" value={consent} maxLength={300} onChange={(e) => setConsent(e.target.value)} />
        </Field>
        <Checkbox checked={agreed} onChange={(e) => setAgreed(e.target.checked)}
          label="Everyone on this list agreed to get emails from my business, and I can show how." />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="primary" loading={up.isPending} disabled={!file || consent.trim().length < 10 || !agreed}>Upload list</Button>
          {o.list.active > 0 && <Button type="button" variant="ghost" className="text-danger" loading={clear.isPending} onClick={async () => {
            if (await confirm({ title: "Delete your uploaded list?", body: "People who unsubscribed stay blocked. Clients and people who replied aren't affected.", confirm: "Delete list", danger: true })) clear.mutate();
          }}>Delete list</Button>}
        </div>
      </form>
    </StepCard>
  );
}

function Compose({ o, onCreated }: { o: Overview; onCreated: (o: Overview) => void }) {
  const toast = useToast();
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [fromName, setFromName] = useState("");
  const [local, setLocal] = useState("news");
  const [replyTo, setReplyTo] = useState("");
  const [aud, setAud] = useState<string[]>(["clients", "replied"]);
  const total = aud.reduce((n, a) => n + (o.audience_counts[a] || 0), 0);
  const create = useMutation({
    mutationFn: () => api.post<{ id: number; overview: Overview }>("/newsletter/campaigns",
      { subject, body, audience: aud, from_name: fromName, from_local: local, reply_to: replyTo }),
    onSuccess: (r) => { onCreated(r.overview); setSubject(""); setBody(""); toast.success("Saved as a draft. Send yourself a test, then send it below."); },
    onError: toast.error,
  });
  const missing = [!o.link_domain && "your link domain (Settings, Integrations, Website)", !o.postal_address && "your postal address (Settings, Your business)"].filter(Boolean);
  return (
    <StepCard n={3} title="Write a newsletter" done={false} help="Plain text works best for inbox placement. {first_name} and {company} are filled in for each person. Your postal address and an unsubscribe link are added at the bottom.">
      {missing.length > 0 && <p className="mb-3 text-[13px] text-amber">Before sending you need {missing.join(" and ")}.</p>}
      <form className="grid max-w-2xl gap-3" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
        <fieldset>
          <legend className="mb-1.5 text-[13px] font-medium">Who gets it</legend>
          <div className="grid gap-1.5">
            {o.audiences.map((a) => (
              <Checkbox key={a.id} checked={aud.includes(a.id)} onChange={(e) => setAud(e.target.checked ? [...aud, a.id] : aud.filter((x) => x !== a.id))}
                label={<span>{a.label} <span className="text-muted">({fmt(o.audience_counts[a.id] || 0)})</span></span>} />
            ))}
          </div>
          <p className="mt-1 text-[12.5px] text-muted">Up to {fmt(total)} people (anyone in two groups gets it once).</p>
        </fieldset>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="From name" htmlFor="nl-from"><Input id="nl-from" placeholder="Rohit from Cloudesk Work" value={fromName} onChange={(e) => setFromName(e.target.value)} /></Field>
          <Field label="From address" htmlFor="nl-local" hint={`${local || "news"}@${o.domain?.domain}`}><Input id="nl-local" value={local} onChange={(e) => setLocal(e.target.value)} /></Field>
        </div>
        <Field label="Replies go to (optional)" htmlFor="nl-reply" hint="Your normal mailbox, so replies reach you"><Input id="nl-reply" type="email" value={replyTo} onChange={(e) => setReplyTo(e.target.value)} /></Field>
        <Field label="Subject" htmlFor="nl-subject"><Input id="nl-subject" value={subject} maxLength={200} onChange={(e) => setSubject(e.target.value)} /></Field>
        <Field label="Email" htmlFor="nl-body"><Textarea id="nl-body" rows={10} value={body} onChange={(e) => setBody(e.target.value)} placeholder={"Hi {first_name},\n\n..."} /></Field>
        <div><Button type="submit" variant="primary" loading={create.isPending} disabled={!subject.trim() || !body.trim() || !aud.length}>Save draft</Button></div>
      </form>
    </StepCard>
  );
}

function History({ o, onChange, inv }: { o: Overview; onChange: (o: Overview) => void; inv: () => void }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [testTo, setTestTo] = useState<Record<number, string>>({});
  const test = useMutation({
    mutationFn: (id: number) => api.post<{ message: string }>(`/newsletter/campaigns/${id}/test`, { to: testTo[id] || "" }),
    onSuccess: (r) => toast.success(r.message), onError: toast.error,
  });
  const send = useMutation({
    mutationFn: (id: number) => api.post<{ overview: Overview }>(`/newsletter/campaigns/${id}/send`, { confirm: true }),
    onSuccess: (r) => { onChange(r.overview); toast.success("Sending. It goes out over the next minutes."); }, onError: toast.error,
  });
  const stop = useMutation({
    mutationFn: (id: number) => api.post<{ overview: Overview }>(`/newsletter/campaigns/${id}/stop`, {}),
    onSuccess: (r) => { onChange(r.overview); toast.success("Stopped. Nobody else gets it."); }, onError: toast.error,
  });
  if (!o.campaigns.length) return <Panel><EmptyState title="No newsletters yet" body="Write one above. It's saved as a draft until you send it." /></Panel>;
  return (
    <Panel title="Your newsletters" pad={false}>
      <ul className="divide-y divide-line">
        {o.campaigns.map((c) => {
          const sent = c.counts.sent + c.counts.delivered + c.counts.bounced + c.counts.complained;
          return (
            <li key={c.id} className="space-y-2 px-4 py-3 text-[13px]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-medium">{c.subject}</p>
                <Badge tone={cx(c.status === "sent" ? "bg-pine-tint text-pine" : c.status === "waiting" ? "bg-amber-tint text-amber" : "bg-sunken text-ink")}>{STATUS[c.status] || c.status}</Badge>
              </div>
              <p className="text-muted">{fmt(sent)} of {fmt(c.total)} sent, {fmt(c.counts.bounced)} bounced, {fmt(c.counts.complained)} spam reports{c.counts.skipped ? `, ${fmt(c.counts.skipped)} skipped` : ""}. Created {ago(c.created_at)}.</p>
              {c.note && <p className="text-amber">{c.note}</p>}
              {c.status === "draft" && (
                <div className="flex flex-wrap items-end gap-2">
                  <div className="w-64"><Field label="Send a test to" htmlFor={`t-${c.id}`}><Input id={`t-${c.id}`} type="email" placeholder="you@yourbusiness.com" value={testTo[c.id] || ""} onChange={(e) => setTestTo({ ...testTo, [c.id]: e.target.value })} /></Field></div>
                  <Button size="sm" loading={test.isPending && test.variables === c.id} disabled={!testTo[c.id]} onClick={() => test.mutate(c.id)}>Send test</Button>
                  <Button size="sm" variant="primary" loading={send.isPending && send.variables === c.id} onClick={async () => {
                    if (await confirm({ title: `Send to ${fmt(c.total)} people?`, body: "It goes out over the next minutes from your domain. People who unsubscribed or bounced are skipped.", confirm: "Send newsletter" })) send.mutate(c.id);
                  }}>Send newsletter</Button>
                </div>
              )}
              {["draft", "sending", "waiting"].includes(c.status) && (
                <Button size="sm" variant="ghost" className="text-danger" loading={stop.isPending && stop.variables === c.id} onClick={async () => {
                  if (await confirm({ title: "Stop this newsletter?", body: "Nobody else gets it. Emails already sent can't be taken back.", confirm: "Stop", danger: true })) stop.mutate(c.id);
                }}>Stop</Button>
              )}
            </li>
          );
        })}
      </ul>
      <div className="px-4 pb-3"><Button size="sm" variant="ghost" onClick={inv}>Refresh</Button></div>
    </Panel>
  );
}
