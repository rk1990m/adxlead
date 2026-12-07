"use client";
import Link from "next/link";
import { Fragment, Suspense, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MailPlus } from "lucide-react";
import { api } from "@/lib/api";
import { useCampaignFilter, useDebounced } from "@/lib/hooks";
import { ago, STATUS_LABEL } from "@/lib/format";
import { CampaignFilter } from "@/components/campaign-select";
import { Badge, Button, EmptyState, ErrorState, Input, PageHeader, Panel, ScorePill, Select, SkeletonRows } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

type Item = { id: number; name: string; company: string; email: string; phone: string; origin: Origin; source: string; source_label: string;
  ad_name: string; need: string; answers: Record<string, string>; utm: Record<string, string>; fits: number | null; status: string;
  campaign_name: string; received_at: string; response_minutes: number | null; why_held: string[] };
type Origin = "verified" | "received" | "uploaded" | "suspicious";
type ReportRow = { source: string; source_label: string; ad_name: string; leads: number; engaged: number; won: number; held: number };

const ORIGIN: Record<Origin, { label: string; tone: string; mark: string; hint: string }> = {
  verified: { label: "Verified", tone: "bg-pine-tint text-pine", mark: "✓", hint: "Google Ads with your key, HubSpot, or a form on your own site" },
  received: { label: "Received", tone: "bg-sunken text-ink", mark: "☑", hint: "Zapier / Make, a Google Sheet or email: we can't prove where it came from" },
  uploaded: { label: "Uploaded", tone: "bg-sunken text-muted", mark: "↑", hint: "Added by you; never answered as inbound" },
  suspicious: { label: "Suspicious", tone: "bg-amber-tint text-amber", mark: "!", hint: "Held: nothing sent until you check it" } };

function speed(m: number | null) {
  if (m === null) return "not answered yet";
  if (m < 1) return "answered in under a minute";
  if (m < 60) return `answered in ${m} min`;
  if (m < 60 * 24) return `answered in ${Math.round(m / 60)} h`;
  return `answered in ${Math.round(m / 1440)} days`;
}

function InboundView() {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [campaign] = useCampaignFilter();
  const [origin, setOrigin] = useState("");
  const [source, setSource] = useState("");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const dq = useDebounced(q);
  const f = new URLSearchParams();
  if (campaign) f.set("campaign", campaign);
  if (origin) f.set("origin", origin);
  if (source) f.set("source", source);
  if (status) f.set("status", status);
  if (dq) f.set("q", dq);
  const list = useQuery({ queryKey: ["inbound", f.toString()], placeholderData: keepPreviousData,
    queryFn: () => api.get<{ items: Item[]; sources: { id: string; label: string }[] }>(`/inbound?${f.toString()}`) });
  const report = useQuery({ queryKey: ["inbound-report", campaign], queryFn: () => api.get<{ rows: ReportRow[]; days: number }>(`/inbound/report${campaign ? `?campaign=${campaign}` : ""}`) });
  const inv = () => { qc.invalidateQueries({ queryKey: ["inbound"] }); qc.invalidateQueries({ queryKey: ["inbound-report"] }); };
  const release = useMutation({ mutationFn: (id: number) => api.post(`/inbound/${id}/release`, { confirm: true }),
    onSuccess: () => { inv(); toast.success("Answered. It's in the normal reply flow now."); }, onError: toast.error });
  const fake = useMutation({ mutationFn: (id: number) => api.post(`/inbound/${id}/fake`, { confirm: true }),
    onSuccess: () => { inv(); toast.success("Marked fake. That address is never answered."); }, onError: toast.error });
  const items = list.data?.items || [];
  return (
    <>
      <PageHeader title="Inbound leads" description="People who contacted you first: website forms, ad lead forms, Zapier, Google Sheets, HubSpot forms and your inbox." actions={<CampaignFilter />} />
      <div className="mb-4 flex flex-wrap gap-2">
        <Input aria-label="Search" placeholder="Search name, company or email" value={q} onChange={(e) => setQ(e.target.value)} className="w-64" />
        <Select aria-label="Badge" value={origin} onChange={(e) => setOrigin(e.target.value)} className="w-auto">
          <option value="">Every badge</option>
          {(Object.keys(ORIGIN) as Origin[]).filter((o) => o !== "uploaded").map((o) => <option key={o} value={o}>{ORIGIN[o].label}</option>)}
        </Select>
        <Select aria-label="Source" value={source} onChange={(e) => setSource(e.target.value)} className="w-auto">
          <option value="">Every source</option>
          {(list.data?.sources || []).map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </Select>
        <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className="w-auto">
          <option value="">Any status</option><option value="open">In conversation</option><option value="won">Won</option><option value="held">Held</option>
        </Select>
      </div>
      <Panel pad={false}>
        {list.error ? <div className="p-4"><ErrorState error={list.error} retry={list.refetch} /></div>
          : !list.data ? <div className="p-4"><SkeletonRows rows={6} /></div>
          : !items.length ? <EmptyState icon={<MailPlus className="size-5" />} title="No inbound leads yet"
              body="Connect a form, an ad lead form, a sheet or your inbox in a campaign's Sending step (People who contact you)."
              action={<Link href="/campaigns" className="text-[13px] font-medium text-pine underline underline-offset-2">Open campaigns</Link>} />
          : (
          <ul className="divide-y divide-line">
            {items.map((it) => {
              const o = ORIGIN[it.origin] || ORIGIN.received;
              const answers = Object.entries(it.answers);
              return (
                <li key={it.id} className="px-4 py-3 text-[13px]">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <Link href={`/leads/view?id=${it.id}`} className="font-medium hover:underline">{it.name || it.email}</Link>
                        {it.company && it.company !== it.name && it.company !== it.email && <span className="text-muted">{it.company}</span>}
                        <span title={o.hint}><Badge tone={o.tone}>{o.mark} {o.label}</Badge></span>
                        <Badge tone="bg-sunken text-muted">{it.source_label}</Badge>
                        {it.ad_name && <span className="text-[12px] text-muted">via {it.ad_name}</span>}
                      </div>
                      {it.need && <p className="mt-1 max-w-[80ch] text-ink">{it.need}</p>}
                      <p className="mt-1 text-[12px] text-muted">{ago(it.received_at)} · {speed(it.response_minutes)} · {STATUS_LABEL[it.status] || it.status}{it.campaign_name && ` · ${it.campaign_name}`}</p>
                      {it.origin === "suspicious" && it.why_held.length > 0 && <p className="mt-1 text-[12.5px] text-amber">Held: {it.why_held.join("; ")}</p>}
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <ScorePill score={it.fits} />
                      {it.origin === "suspicious" && it.status === "disqualified" ? (<>
                        <Button size="sm" variant="primary" loading={release.isPending && release.variables === it.id}
                          onClick={async () => { if (await confirm({ title: "This person is real?", body: "AdxLead answers them now, the way this campaign answers people who contact you.", confirm: "Answer them" })) release.mutate(it.id); }}>It&apos;s real</Button>
                        <Button size="sm" variant="ghost" loading={fake.isPending && fake.variables === it.id}
                          onClick={async () => { if (await confirm({ title: "Mark as fake?", body: "The lead stays out and this address is never answered.", confirm: "Mark fake" })) fake.mutate(it.id); }}>Fake</Button>
                      </>) : <Link href={`/leads/view?id=${it.id}`} className="text-pine underline underline-offset-2">Open</Link>}
                      {(answers.length > 0 || Object.keys(it.utm).length > 0 || it.phone) && (
                        <Button size="sm" variant="ghost" aria-expanded={open === it.id} onClick={() => setOpen(open === it.id ? null : it.id)}>{open === it.id ? "Less" : "Details"}</Button>)}
                    </div>
                  </div>
                  {open === it.id && (
                    <dl className="mt-2 grid max-w-2xl grid-cols-[minmax(120px,max-content)_1fr] gap-x-4 gap-y-1 rounded bg-sunken p-3 text-[12.5px]">
                      {it.phone && <><dt className="text-muted">Phone</dt><dd>{it.phone}</dd></>}
                      <dt className="text-muted">Email</dt><dd className="break-all">{it.email}</dd>
                      {answers.map(([k, v]) => <Fragment key={`a-${k}`}><dt className="text-muted">{k}</dt><dd>{v}</dd></Fragment>)}
                      {Object.entries(it.utm).map(([k, v]) => <Fragment key={`u-${k}`}><dt className="text-muted">{k}</dt><dd className="break-all">{v}</dd></Fragment>)}
                    </dl>)}
                </li>);
            })}
          </ul>)}
      </Panel>
      <Panel title="Which sources and ads bring wins" className="mt-4">
        {report.error ? <ErrorState error={report.error} retry={report.refetch} /> : !report.data ? <SkeletonRows rows={3} />
          : !report.data.rows.length ? <p className="text-[13px] text-muted">Nothing in the last {report.data.days} days yet.</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-[13px]">
              <thead><tr className="text-left text-muted"><th className="py-1.5 pr-3 font-normal">Source</th><th className="pr-3 font-normal">Ad / campaign</th>
                <th className="pr-3 text-right font-normal">Leads</th><th className="pr-3 text-right font-normal">Engaged</th><th className="pr-3 text-right font-normal">Won</th><th className="text-right font-normal">Held</th></tr></thead>
              <tbody className="divide-y divide-line">{report.data.rows.map((r) => (
                <tr key={`${r.source}-${r.ad_name}`}><td className="py-1.5 pr-3">{r.source_label}</td><td className="pr-3 text-muted">{r.ad_name || "-"}</td>
                  <td className="pr-3 text-right">{r.leads}</td><td className="pr-3 text-right">{r.engaged}</td><td className="pr-3 text-right font-medium">{r.won}</td><td className="text-right text-muted">{r.held}</td></tr>))}
              </tbody>
            </table>
            <p className="mt-2 text-[12px] text-muted">Last {report.data.days} days. Engaged = interested, call booked, proposal sent or won.</p>
          </div>)}
      </Panel>
    </>
  );
}

export default function InboundPage() {
  return <Suspense fallback={<SkeletonRows rows={8} />}><InboundView /></Suspense>;
}
