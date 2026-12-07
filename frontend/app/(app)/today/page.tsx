"use client";
import Link from "next/link";
import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2, Play } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import type { DealRow, Job, Message } from "@/lib/api";
import { useJob } from "@/lib/hooks";
import { money } from "@/lib/format";
import { Button, EmptyState, ErrorState, PageHeader, Panel, SkeletonRows } from "@/components/ui";
import { EmailCard, JobBar } from "@/components/shared";
import { UpcomingCalls } from "@/components/booking-ui";
import { useToast } from "@/components/ui/feedback";

type Today = { approvals: Message[]; proposal_drafts: DealRow[]; scheduled: Message[]; metrics: Record<string, number> };

export default function TodayPage() {
  const toast = useToast();
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId, [["today"], ["overview"]]);
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["today"], queryFn: () => api.get<Today>("/today"), refetchInterval: 60_000 });
  const run = useMutation({
    mutationFn: () => api.post<{ job: Job }>("/run/work"),
    onSuccess: (r) => setJobId(r.job.id),
    onError: toast.error,
  });
  const nothing = data && !data.approvals.length && !data.proposal_drafts.length;

  return (
    <>
      <PageHeader title="Today" description="What needs your decision, and what goes out today. Everything else runs by itself."
        actions={<Button icon={<Play className="size-4" />} loading={run.isPending || job?.status === "running"} onClick={() => run.mutate()}>Check inbox and send now</Button>} />
      {job && <div className="mb-4"><JobBar job={job} /></div>}
      {error ? <ErrorState error={error} retry={refetch} /> : null}
      {isLoading ? <SkeletonRows rows={8} /> : data && (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
          <div className="space-y-6">
            {data.proposal_drafts.length > 0 && (
              <Panel title={`Proposals waiting to be sent (${data.proposal_drafts.length})`} pad={false}>
                <ul className="divide-y divide-line">{data.proposal_drafts.map((d) => (
                  <li key={d.id} className="flex items-center justify-between gap-3 px-4 py-3">
                    <div><div className="font-medium">{d.company}</div><div className="text-[12.5px] text-muted">{d.package} · {d.billing} · first payment {money(d.first_payment)}</div></div>
                    <Link href={`/proposals/edit?id=${d.id}`}><Button size="sm" variant="primary">Review and send</Button></Link>
                  </li>))}</ul>
              </Panel>
            )}
            <section>
              <h2 className="mb-2 text-[13px] font-semibold">Needs your decision ({data.approvals.length})</h2>
              <p className="mb-3 text-[13px] text-muted">Replies about contracts, prices or complaints, and anything the agent wasn&apos;t sure about. With autopilot off, every email waits here.</p>
              {data.approvals.length ? <div className="space-y-3">{data.approvals.map((m) => <EmailCard key={m.id} m={m} showLead />)}</div>
                : nothing ? <Panel><EmptyState icon={<CheckCircle2 className="size-7 text-pine" />} title="You're all caught up" body="Nothing needs your decision. The agent will alert you when a reply needs you." /></Panel>
                : <p className="text-[13px] text-muted">No replies waiting.</p>}
            </section>
          </div>
          <div className="space-y-6 self-start">
          <Radar />
          <UpcomingCalls />
          <Panel title={`Going out today (${data.scheduled.length})`} pad={false} className="self-start">
            {data.scheduled.length ? <ul className="max-h-[560px] divide-y divide-line overflow-y-auto">{data.scheduled.map((m) => (
              <li key={m.id} className="px-4 py-2.5">
                <Link href={`/leads/view?id=${m.lead_id}`} className="block truncate text-[13px] font-medium hover:text-pine">{m.company}</Link>
                <span className="block truncate text-[12px] text-muted">{m.subject}</span>
              </li>))}</ul>
              : <EmptyState title="Nothing scheduled for today" />}
          </Panel>
          </div>
        </div>
      )}
    </>
  );
}


type RadarItem = { lead_id: number; company: string; contact: string | null; status: string; kind: string; why: string; hours: number };

/** Conversations going cold: they wrote and wait for an answer, opened the proposal again, or went quiet. */
function Radar() {
  const q = useQuery({ queryKey: ["radar"], queryFn: () => api.get<{ items: RadarItem[] }>("/radar"), refetchInterval: 120_000 });
  if (q.error) return <Panel title="Going cold"><ErrorState error={q.error} retry={q.refetch} /></Panel>;
  if (!q.data) return <Panel title="Going cold"><SkeletonRows rows={2} /></Panel>;
  const items = q.data.items;
  return (
    <Panel title={`Going cold (${items.length})`} pad={false}>
      {items.length ? <ul className="max-h-[420px] divide-y divide-line overflow-y-auto">{items.map((r) => (
        <li key={r.lead_id} className="px-4 py-2.5">
          <Link href={`/leads/view?id=${r.lead_id}`} className="block truncate text-[13px] font-medium hover:text-pine">{r.company}{r.contact ? ` · ${r.contact}` : ""}</Link>
          <span className="block text-[12px] text-muted">{r.why}{r.kind === "unanswered" ? ` · ${r.hours < 48 ? `${r.hours} h` : `${Math.floor(r.hours / 24)} days`}` : ""}</span>
        </li>))}</ul>
        : <EmptyState title="Nothing is going cold" body="Leads who wait for you, or went quiet, show up here." />}
    </Panel>
  );
}
