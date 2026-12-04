"use client";
import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, CheckCircle2, Radar } from "lucide-react";
import { api } from "@/lib/api";
import type { DealRow, EventRow } from "@/lib/api";
import { ago, dateTime, eventLabel, messageLabel, money, number } from "@/lib/format";
import { Button, EmptyState, ErrorState, PageHeader, Panel, Select, Skeleton, StatusBadge } from "@/components/ui";
import { Journey } from "@/components/journey";
import { EmailChart, LeadsChart } from "@/components/charts";
import type { SeriesPoint } from "@/components/charts";

type Overview = {
  metrics: Record<string, number>;
  series: SeriesPoint[];
  funnel: { stage: string; value: number }[];
  activity: EventRow[];
  upcoming: { id: number; lead_id: number; kind: string; step: number; subject: string; scheduled_at: string | null; company: string }[];
  recent_deals: DealRow[];
  autopilot_paused: boolean;
};

export default function OverviewPage() {
  const [days, setDays] = useState(30);
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["overview", days],
    queryFn: () => api.get<Overview>(`/overview?days=${days}`),
    refetchInterval: 60_000,
  });

  return (
    <>
      <PageHeader title="Overview" description="Where every lead is right now, and what moved in the last few weeks."
        actions={<Select aria-label="Period" value={days} onChange={(e) => setDays(Number(e.target.value))} className="w-auto">
          <option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option>
        </Select>} />
      {error ? <ErrorState error={error} retry={refetch} /> : null}

      {isLoading || !data ? <Skeleton className="h-[108px] w-full" /> : <Journey steps={data.funnel} />}

      {data && data.metrics.pending_approvals > 0 && (
        <Link href="/today" className="mt-4 flex items-center justify-between rounded-[var(--radius-panel)] border border-amber/30 bg-amber-tint px-4 py-3 text-sm text-amber hover:brightness-[.98]">
          <span><b className="font-semibold">{data.metrics.pending_approvals}</b> {data.metrics.pending_approvals === 1 ? "item needs" : "items need"} your decision</span>
          <span className="font-medium">Review now</span>
        </Link>
      )}

      <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {[
          ["New leads today", data?.metrics.new_today],
          ["Websites audited", data?.metrics.audited],
          ["Emails sent", data?.metrics.emails_sent],
          ["Replies", data?.metrics.replies],
          ["Revenue won", data ? money(data.metrics.revenue) : undefined],
        ].map(([label, v]) => (
          <div key={String(label)} className="rounded-[var(--radius-panel)] border border-line bg-surface px-4 py-3">
            <div className="text-[12.5px] text-muted">{label}</div>
            <div className="num mt-0.5 text-[20px] font-semibold">{v === undefined ? <Skeleton className="mt-1 h-6 w-12" /> : typeof v === "number" ? number(v) : v}</div>
          </div>
        ))}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Panel title="Leads found and audited">{data ? (data.metrics.total_leads ? <LeadsChart data={data.series} /> :
          <EmptyState icon={<Radar className="size-6" />} title="No leads yet" body="Run the Lead Hunter to find your first prospects." action={<Link href="/hunter"><Button variant="primary">Find leads</Button></Link>} />)
          : <Skeleton className="h-[220px] w-full" />}</Panel>
        <Panel title="Emails and replies">{data ? (data.metrics.emails_sent ? <EmailChart data={data.series} /> :
          <EmptyState title="No emails sent yet" body="Emails start once leads are qualified and autopilot is on." />) : <Skeleton className="h-[220px] w-full" />}</Panel>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Panel title="Recent activity" pad={false} className="lg:col-span-1">
          {!data ? <div className="p-4"><Skeleton className="h-40 w-full" /></div> : data.activity.length ? (
            <ul className="max-h-[360px] divide-y divide-line overflow-y-auto">
              {data.activity.map((e) => (
                <li key={e.id} className="px-4 py-2.5">
                  <div className="text-[13px]">{e.lead_id ? <Link href={`/leads/view?id=${e.lead_id}`} className="font-medium hover:text-pine">{e.company}</Link> : <span className="font-medium">System</span>} · {eventLabel(e.type)}</div>
                  <div className="text-[12px] text-muted">{ago(e.created_at)}</div>
                </li>
              ))}
            </ul>) : <EmptyState title="Nothing has happened yet" />}
        </Panel>
        <Panel title="Next emails going out" pad={false}>
          {!data ? <div className="p-4"><Skeleton className="h-40 w-full" /></div> : data.upcoming.length ? (
            <ul className="max-h-[360px] divide-y divide-line overflow-y-auto">
              {data.upcoming.map((m) => (
                <li key={m.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                  <div className="min-w-0"><Link href={`/leads/view?id=${m.lead_id}`} className="block truncate text-[13px] font-medium hover:text-pine">{m.company}</Link>
                    <span className="text-[12px] text-muted">{messageLabel(m)}</span></div>
                  <span className="flex shrink-0 items-center gap-1 text-[12px] text-muted"><CalendarClock className="size-3.5" />{m.scheduled_at ? dateTime(m.scheduled_at) : "next run"}</span>
                </li>
              ))}
            </ul>) : <EmptyState title="No emails scheduled" body="Qualified leads are scheduled automatically." />}
        </Panel>
        <Panel title="Recent deals" pad={false} action={<Link href="/proposals" className="text-[12.5px] font-medium text-pine hover:underline">All proposals</Link>}>
          {!data ? <div className="p-4"><Skeleton className="h-40 w-full" /></div> : data.recent_deals.length ? (
            <ul className="divide-y divide-line">
              {data.recent_deals.map((d) => (
                <li key={d.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                  <div className="min-w-0"><Link href={`/proposals/edit?id=${d.id}`} className="block truncate text-[13px] font-medium hover:text-pine">{d.company}</Link>
                    <span className="text-[12px] text-muted">{d.package} · {d.billing}</span></div>
                  <div className="text-right"><div className="num text-[13px] font-medium">{money(d.first_payment)}</div><StatusBadge status={d.status} label={d.status === "paid" ? "Paid" : d.status === "sent" ? "Sent" : "Draft"} /></div>
                </li>
              ))}
            </ul>) : <EmptyState icon={<CheckCircle2 className="size-6" />} title="No proposals yet" body="Create one from a lead after your sales call." />}
        </Panel>
      </div>
    </>
  );
}
