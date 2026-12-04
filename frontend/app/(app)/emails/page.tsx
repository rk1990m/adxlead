"use client";
import { CampaignFilter } from "@/components/campaign-select";
import { useCampaignFilter } from "@/lib/hooks";
import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Mail } from "lucide-react";
import { api } from "@/lib/api";
import type { Message } from "@/lib/api";
import { number, pct } from "@/lib/format";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, Select, SkeletonRows } from "@/components/ui";
import { EmailCard } from "@/components/shared";
import { useAuth } from "@/components/providers";

type Campaign = {
  stats: Record<string, number>;
  steps: { step: number; label: string; sent: number; queued: number }[];
  autopilot: boolean;
  paused: boolean;
  sending: { daily_limit: number; cap_today: number; sent_today: number; window: string; weekdays_only: boolean; followup_days: number[] };
  queue: Message[];
};

export default function EmailsPage() {
  const { me } = useAuth();
  const [filter, setFilter] = useState("all");
  const [campaign] = useCampaignFilter();
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["campaign", campaign], queryFn: () => api.get<Campaign>(`/campaign?campaign=${campaign}`), refetchInterval: 60_000 });
  const queue = (data?.queue || []).filter((m) => filter === "all" || (filter === "waiting" ? ["draft", "escalated"].includes(m.status) : m.status === "approved"));

  return (
    <>
      <PageHeader title="Emails" description="Your outreach sequence: one personal first email with the audit report, two follow-ups, a polite breakup, and a check-in months later." actions={<CampaignFilter />} />
      {error ? <ErrorState error={error} retry={refetch} /> : isLoading || !data ? <SkeletonRows rows={10} /> : (
        <>
          <div className="grid gap-px overflow-hidden rounded-[var(--radius-panel)] border border-line bg-line sm:grid-cols-4 lg:grid-cols-7">
            {[["Recipients", data.stats.recipients], ["Emails sent", data.stats.sent], ["Delivered", data.stats.delivered], ["Bounced", data.stats.bounced],
              ["Replies", data.stats.replies, pct(data.stats.replies, data.stats.recipients)], ["Interested", data.stats.interested, pct(data.stats.interested, data.stats.recipients)],
              ["Unsubscribed", data.stats.unsubscribed]].map(([label, v, rate]) => (
              <div key={String(label)} className="bg-surface px-4 py-3">
                <div className="text-[12.5px] text-muted">{label}</div>
                <div className="flex items-baseline gap-2"><span className="num text-[20px] font-semibold">{number(Number(v))}</span>{rate && rate !== "–" && <span className="num text-[12px] text-muted">{rate}</span>}</div>
              </div>
            ))}
          </div>

          <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
            <div>
              <div className="mb-3 flex items-center justify-between gap-3">
                <h2 className="text-[13px] font-semibold">Queue ({data.queue.length})</h2>
                <Select aria-label="Filter queue" className="w-auto" value={filter} onChange={(e) => setFilter(e.target.value)}>
                  <option value="all">All queued</option><option value="waiting">Waiting for approval</option><option value="scheduled">Scheduled</option>
                </Select>
              </div>
              {queue.length ? <div className="space-y-3">{queue.map((m) => <EmailCard key={m.id} m={m} showLead />)}</div>
                : <Panel><EmptyState icon={<Mail className="size-7" />} title="Nothing in the queue" body="Qualified leads get Email 1 automatically. Follow-ups are added when they're due." /></Panel>}
            </div>
            <div className="space-y-6">
              <Panel title="Sequence">
                <ol className="space-y-3">
                  {data.steps.map((s, i) => (
                    <li key={s.step} className="flex items-center gap-3">
                      <span className="num grid size-6 shrink-0 place-items-center rounded-full border border-line text-[12px] text-muted">{s.step}</span>
                      <div className="min-w-0 flex-1">
                        <div className="text-[13.5px] font-medium">{s.label}</div>
                        <div className="text-[12px] text-muted">{i === 0 ? "When the lead is qualified" : i < 4 ? `${data.sending.followup_days[i - 1] ?? "–"} days after the previous email` : "About 90 days later"}</div>
                      </div>
                      <div className="text-right text-[12px]"><div className="num">{s.sent} sent</div>{s.queued > 0 && <div className="num text-muted">{s.queued} queued</div>}</div>
                    </li>
                  ))}
                </ol>
              </Panel>
              <Panel title="Sending rules">
                <dl className="grid grid-cols-[1fr_auto] gap-y-2 text-[13px]">
                  <dt className="text-muted">Mode</dt><dd>{me?.autopilot_paused ? <Badge tone="bg-amber-tint text-amber">Paused</Badge> : data.autopilot ? "Autopilot" : "Approve every email"}</dd>
                  <dt className="text-muted">Sent today</dt><dd className="num">{data.sending.sent_today} / {data.sending.cap_today}</dd>
                  <dt className="text-muted">Daily limit (after warm-up)</dt><dd className="num">{data.sending.daily_limit}</dd>
                  <dt className="text-muted">Send window</dt><dd>{data.sending.window} prospect&apos;s time</dd>
                  <dt className="text-muted">Days</dt><dd>{data.sending.weekdays_only ? "Weekdays" : "Every day"}</dd>
                </dl>
                <Link href="/settings?tab=sending" className="mt-3 inline-block text-[13px] font-medium text-pine hover:underline">Change sending settings</Link>
              </Panel>
            </div>
          </div>
        </>
      )}
    </>
  );
}

