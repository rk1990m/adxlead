"use client";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, Play, Plus, Square } from "lucide-react";
import { api } from "@/lib/api";
import type { Campaign, CampaignsResponse } from "@/lib/campaigns";
import { STATUS_TEXT } from "@/lib/campaigns";
import { SOURCE_LABEL, money, number } from "@/lib/format";
import { Badge, Button, ErrorState, SkeletonRows } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { FindLeads, StartSending } from "@/components/campaign-run";

const STATUS_TONE: Record<string, string> = {
  draft: "bg-sunken text-muted", active: "bg-pine-tint text-pine", paused: "bg-amber-tint text-amber", stopped: "bg-danger-tint text-danger",
};
const STEPS = ["What you sell", "Prices and payment", "Who to find", "Mailboxes", "Autopilot or manual"];

export default function CampaignsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["campaigns"], queryFn: () => api.get<CampaignsResponse>("/campaigns") });
  const status = useMutation({
    mutationFn: (v: { c: Campaign; status: string }) => api.post<{ cancelled: number }>(`/campaigns/${v.c.id}/status`, { status: v.status }),
    onSuccess: (r, v) => {
      toast.success({ active: `${v.c.name} is running.`, paused: `${v.c.name} paused. Replies and proposals still go out.`,
        stopped: `${v.c.name} stopped${r.cancelled ? `, ${r.cancelled} queued emails cancelled` : ""}.` }[v.status] || "Updated.");
      qc.invalidateQueries({ queryKey: ["campaigns"] });
      qc.invalidateQueries({ queryKey: ["meta"] });
    },
    onError: toast.error,
  });
  const act = async (c: Campaign, s: string) => {
    if (s === "paused" && !(await confirm({ title: `Pause ${c.name}?`, body: "No new searches and no new cold emails until you start it again. Replies and proposals still go out.", confirm: "Pause" }))) return;
    if (s === "stopped" && !(await confirm({ title: `Stop ${c.name}?`, body: "Emails waiting to go out for this campaign are cancelled. Leads and conversations stay. You can start it again later.", confirm: "Stop campaign", danger: true }))) return;
    status.mutate({ c, status: s });
  };

  return (
    <>
      <section className="mb-6 rounded-[var(--radius-panel)] border border-line bg-surface p-5 sm:p-6">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <h1 className="text-[22px] font-semibold tracking-[-0.015em]">Campaigns</h1>
            <p className="mt-1 max-w-[62ch] text-[13.5px] text-muted">One campaign for each website or offer you sell. It decides who the agent looks for, what it says, which mailboxes send, and how clients pay.</p>
          </div>
          <Link href="/campaigns/new" className="shrink-0"><Button variant="primary" icon={<Plus className="size-4" />} className="h-10 px-5 text-[15px]">Create campaign</Button></Link>
        </div>
        <ol className="mt-5 flex flex-wrap gap-x-5 gap-y-1 border-t border-line pt-4 text-[12.5px] text-muted">
          {STEPS.map((s, n) => <li key={s}><span className="num mr-1 text-pine">{n + 1}</span>{s}</li>)}
          <li className="text-ink">Then leads, audits, emails and the pipeline run from it</li>
        </ol>
      </section>

      <h2 className="mb-3 text-[15px] font-semibold">Your campaigns</h2>
      {error ? <ErrorState error={error} retry={refetch} /> : isLoading || !data ? <SkeletonRows rows={6} /> : (
        <div className="space-y-3">
          {data.items.map((c) => {
            const s = c.stats!;
            const offer = c.settings.offer || {};
            const busy = status.isPending && status.variables?.c.id === c.id;
            return (
              <section key={c.id} className="rounded-[var(--radius-panel)] border border-line bg-surface">
                <div className="flex flex-col gap-3 border-b border-line px-4 py-3 lg:flex-row lg:items-center lg:justify-between">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link href={`/campaigns/edit?id=${c.id}`} className="text-[15px] font-semibold hover:text-pine">{c.name}</Link>
                      <Badge tone={STATUS_TONE[c.status]}>{STATUS_TEXT[c.status]}</Badge>
                      <Badge tone="bg-sunken text-muted">{c.autopilot ? "Autopilot" : "Manual approval"}</Badge>
                      {c.is_default && <Badge tone="bg-sunken text-muted">Default</Badge>}
                    </div>
                    <p className="mt-0.5 truncate text-[13px] text-muted">
                      {c.is_default && !offer.one_liner ? "Uses your main Settings" : offer.one_liner || "No offer written yet. Add one before starting."}
                    </p>
                  </div>
                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    {c.status !== "stopped" && <FindLeads campaignId={c.id} name={c.name} />}
                    {c.status !== "stopped" && <StartSending campaignId={c.id} name={c.name} />}
                    {(c.status === "paused" || c.status === "stopped") && <Button size="sm" icon={<Play className="size-3.5" />} loading={busy && status.variables?.status === "active"} onClick={() => act(c, "active")}>{c.status === "stopped" ? "Start again" : "Resume"}</Button>}
                    {c.status === "active" && <Button size="sm" icon={<Pause className="size-3.5" />} loading={busy && status.variables?.status === "paused"} onClick={() => act(c, "paused")}>Pause</Button>}
                    {(c.status === "active" || c.status === "paused") && <Button size="sm" icon={<Square className="size-3.5" />} loading={busy && status.variables?.status === "stopped"} onClick={() => act(c, "stopped")}>Stop</Button>}
                    <Link href={`/campaigns/results?id=${c.id}`}><Button size="sm" variant="ghost">Results</Button></Link>
                    <Link href={`/campaigns/edit?id=${c.id}`}><Button size="sm" variant="ghost">Edit</Button></Link>
                  </div>
                </div>
                <dl className="grid grid-cols-3 gap-px bg-line sm:grid-cols-6">
                  {[["Leads", number(s.leads)], ["In sequence", number(s.in_sequence)], ["Emails sent", number(s.sent)],
                    ["Replied", number(s.replies)], ["Interested", number(s.interested)], ["Won", number(s.won), s.revenue ? money(s.revenue) : ""]].map(([l, v, sub]) => (
                    <div key={l} className="bg-surface px-4 py-2.5">
                      <dt className="text-[12px] text-muted">{l}</dt>
                      <dd className="num text-[16px] font-semibold">{v}{sub && <span className="ml-1.5 text-[12px] font-normal text-faint">{sub}</span>}</dd>
                    </div>
                  ))}
                </dl>
                <div className="flex flex-wrap gap-x-5 gap-y-1 px-4 py-2.5 text-[12.5px] text-muted">
                  <span>Finds leads on: {c.sources_on?.length ? c.sources_on.map((x) => SOURCE_LABEL[x] || x).join(", ") : <span className="text-amber">nothing yet</span>}</span>
                  <span>Sends from: {c.mailboxes?.length ? c.mailboxes.map((m) => m.label).join(", ") : <span className="text-danger">no active mailbox</span>}</span>
                  <span className="num">Today: {s.sent_today} of {s.cap_today}</span>
                  <span>Prices: {c.pricing === "list" ? `${c.price_list.length} items` : c.pricing === "cloudesk" ? "Cloudesk Work list" : "none"}</span>
                </div>
              </section>
            );
          })}
          {data.items.length === 1 && (
            <p className="rounded-[var(--radius-panel)] border border-dashed border-line-strong px-4 py-5 text-center text-[13.5px] text-muted">
              Selling something else too? <Link href="/campaigns/new" className="font-medium text-pine hover:underline">Create a campaign</Link> for it, so its leads and emails stay separate.
            </p>
          )}
        </div>
      )}
    </>
  );
}
