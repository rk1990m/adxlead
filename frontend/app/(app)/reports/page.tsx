"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api } from "@/lib/api";
import { CATEGORY_LABEL, SOURCE_LABEL, money, number, pct } from "@/lib/format";
import { EmailChart, LeadsChart, RevenueChart, type SeriesPoint } from "@/components/charts";
import { Button, EmptyState, ErrorState, PageHeader, Panel, Select, Skeleton, SkeletonRows, Switch } from "@/components/ui";

type SourceRow = { source: string; found: number; contacted: number; replied: number; interested: number; won: number };
type Reports = {
  days: number;
  series: SeriesPoint[];
  by_source: SourceRow[];
  by_campaign: (Omit<SourceRow, "source"> & { id: number; name: string })[];
  revenue: { date: string; value: number }[];
  reply_categories: { category: string | null; n: number }[];
  funnel: { stage: string; value: number }[];
  daily_summary: string;
  attribution: Attribution;
  icp: Icp;
  weekly_report: boolean;
  weekly_report_at: string | null;
};
type AttrRow = { source: string; found: number; emailed: number; replied: number; interested: number; meetings: number; won: number;
  reply_rate: number | null; meeting_rate: number | null; enough: boolean };
type Attribution = { days: number; rows: AttrRow[]; best: string | null; note: string | null };
type IcpItem = { name: string; count: number; of: number; rate: number | null; targeted: boolean };
type Icp = { basis: "won" | "interested" | null; count: number; niches: IcpItem[]; cities: IcpItem[];
  sources: { source: string; count: number }[]; note: string | null };

function downloadCsv(rows: SourceRow[], days: number) {
  const head = ["Source", "Found", "Contacted", "Replied", "Interested", "Won", "Reply rate %"];
  const body = rows.map((r) => [SOURCE_LABEL[r.source] || r.source, r.found, r.contacted, r.replied, r.interested, r.won,
    r.contacted ? ((r.replied / r.contacted) * 100).toFixed(1) : "0"]);
  const csv = [head, ...body].map((l) => l.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(",")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = `adxlead-sources-last-${days}-days.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

export default function ReportsPage() {
  const [days, setDays] = useState(30);
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["reports", days], queryFn: () => api.get<Reports>(`/reports?days=${days}`) });
  const revenueTotal = data?.revenue.reduce((a, r) => a + r.value, 0) || 0;
  const repliesTotal = data?.reply_categories.reduce((a, r) => a + r.n, 0) || 0;
  const funnelTop = data?.funnel[0]?.value || 0;

  return (
    <>
      <PageHeader title="Reports" description="Which sources bring replies and deals, and where leads drop out."
        actions={<div className="flex gap-2">
          <Select aria-label="Period" value={days} onChange={(e) => setDays(Number(e.target.value))} className="w-auto">
            <option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option><option value={365}>Last 12 months</option>
          </Select>
          <Button icon={<Download className="size-4" />} disabled={!data?.by_source.length} onClick={() => data && downloadCsv(data.by_source, days)}>Export CSV</Button>
        </div>} />
      {error ? <ErrorState error={error} retry={refetch} /> : isLoading || !data ? (
        <div className="grid gap-4 lg:grid-cols-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-64" />)}</div>
      ) : (
        <div className="space-y-4">
          <Panel title="Funnel (all time, share of leads found)">
            <div className="space-y-2">{data.funnel.map((f, i) => {
                            return (
                <div key={f.stage} className="grid grid-cols-[88px_1fr_auto] items-center gap-3 text-[13px]">
                  <span className="text-muted">{f.stage}</span>
                  <div className="h-5 rounded bg-sunken"><div className="h-5 rounded bg-pine" style={{ width: `${funnelTop ? Math.max(1.5, (f.value / funnelTop) * 100) : 0}%` }} /></div>
                  <span className="num w-28 text-right"><b>{number(f.value)}</b>{i > 0 && <span className="ml-1.5 text-[12px] text-faint" title="Share of all leads found">{pct(Math.min(f.value, funnelTop), funnelTop)}</span>}</span>
                </div>);
            })}</div>
          </Panel>

          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title="Leads found and audited"><LeadsChart data={data.series.slice(-Math.min(days, 180))} /></Panel>
            <Panel title="Emails and replies"><EmailChart data={data.series.slice(-Math.min(days, 180))} /></Panel>
          </div>

          <SourcesPanel a={data.attribution} />
          <IcpPanel icp={data.icp} />

          {data.by_campaign.length > 1 && (
            <Panel title="By campaign" pad={false}>
              <div className="overflow-x-auto"><table className="w-full text-left text-[13px]">
                <thead className="border-b border-line text-[12px] text-muted"><tr>
                  {["Campaign", "Found", "Contacted", "Replied", "Reply rate", "Interested", "Won"].map((h, i) => <th key={h} className={`py-2 font-medium ${i ? "px-3 text-right" : "px-4"}`}>{h}</th>)}</tr></thead>
                <tbody className="divide-y divide-line">{data.by_campaign.map((r) => (
                  <tr key={r.id}>
                    <td className="px-4 py-2.5 font-medium">{r.name}</td>
                    {[r.found, r.contacted, r.replied].map((v, i) => <td key={i} className="num px-3 py-2.5 text-right">{number(v)}</td>)}
                    <td className="num px-3 py-2.5 text-right text-muted">{r.contacted ? pct(r.replied, r.contacted) : "–"}</td>
                    <td className="num px-3 py-2.5 text-right">{number(r.interested)}</td>
                    <td className="num px-3 py-2.5 text-right font-medium text-pine">{number(r.won)}</td>
                  </tr>))}</tbody>
              </table></div>
            </Panel>
          )}

          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title="Revenue from paid proposals" action={<span className="num text-[13px] font-semibold">{money(revenueTotal, 2)}</span>}>
              {revenueTotal ? <RevenueChart data={data.revenue} /> : <EmptyState title="No payments in this period" />}
            </Panel>
            <Panel title="What replies said" action={<span className="num text-[12.5px] text-muted">{number(repliesTotal)} replies</span>}>
              {repliesTotal ? <div className="space-y-2">{[...data.reply_categories].sort((a, b) => b.n - a.n).map((r) => (
                <div key={r.category || "none"} className="grid grid-cols-[120px_1fr_auto] items-center gap-3 text-[13px]">
                  <span className="text-muted">{CATEGORY_LABEL[r.category || "other"] || r.category}</span>
                  <div className="h-2.5 rounded bg-sunken"><div className={`h-2.5 rounded ${r.category === "interested" ? "bg-pine" : "bg-line-strong"}`} style={{ width: `${(r.n / repliesTotal) * 100}%` }} /></div>
                  <span className="num w-16 text-right">{r.n} <span className="text-faint">{pct(r.n, repliesTotal)}</span></span>
                </div>))}</div> : <EmptyState title="No replies in this period" />}
            </Panel>
          </div>

          <WinLoss days={days} />

          <WeeklyPanel on={data.weekly_report} last={data.weekly_report_at} />

          <Panel title="Daily summary (what the owner email says)">
            <pre className="whitespace-pre-wrap font-[inherit] text-[13px] leading-relaxed text-muted">{data.daily_summary}</pre>
          </Panel>
        </div>
      )}
    </>
  );
}


type WinLossData = { days: number; won: number; lost: number; win_rate: number | null; reasons: { id: string; label: string; count: number }[] };

/** Won vs lost and why (reasons picked when a lead is moved to Lost, or set by AdxLead). */
function WinLoss({ days }: { days: number }) {
  const q = useQuery({ queryKey: ["win-loss", days], queryFn: () => api.get<WinLossData>(`/reports/win-loss?days=${days}`) });
  const d = q.data;
  return (
    <Panel title="Won and lost" action={d && d.win_rate != null ? <span className="num text-[13px] font-semibold">{d.win_rate}% won</span> : undefined}>
      {q.error ? <ErrorState error={q.error} retry={q.refetch} /> : !d ? <SkeletonRows rows={3} /> : !(d.won + d.lost) ? (
        <EmptyState title="No closed deals yet" body="When leads are won or lost, the reasons show up here." />
      ) : (
        <div className="space-y-3 text-[13px]">
          <p>{d.won} won, {d.lost} lost in the last {d.days} days.</p>
          {d.reasons.length > 0 && <ul className="space-y-1.5">{d.reasons.map((r) => (
            <li key={r.id} className="flex items-center gap-3">
              <span className="w-40 shrink-0">{r.label}</span>
              <span className="h-2 rounded bg-pine" style={{ width: `${Math.max(4, Math.round(100 * r.count / Math.max(1, d.lost)))}%`, maxWidth: "60%" }} />
              <span className="num text-muted">{r.count}</span>
            </li>))}</ul>}
        </div>
      )}
    </Panel>
  );
}


const rate = (v: number | null) => (v == null ? "–" : `${v}%`);

/** Replies, meetings and won deals per lead source, so effort goes where meetings come from. */
function SourcesPanel({ a }: { a: Attribution }) {
  return (
    <Panel title={`What brings replies and meetings (last ${a.days} days)`} pad={false}>
      {a.rows.length ? (
        <>
          <p className="border-b border-line px-4 py-3 text-[13px]">
            {a.best ? <>Working best: <b>{a.best}</b>, by meetings and replies per lead emailed.</> : <span className="text-muted">{a.note}</span>}
          </p>
          <div className="overflow-x-auto"><table className="w-full text-left text-[13px]">
            <thead className="border-b border-line text-[12px] text-muted"><tr>
              {["Source", "Found", "Emailed", "Replied", "Reply rate", "Meetings", "Meeting rate", "Won"].map((h, i) => <th key={h} className={`py-2 font-medium ${i ? "px-3 text-right" : "px-4"}`}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-line">{a.rows.map((r) => (
              <tr key={r.source}>
                <td className="px-4 py-2.5 font-medium">{r.source}{!r.enough && <span className="ml-2 text-[12px] font-normal text-faint" title="Fewer than 20 leads emailed: too few to compare">few</span>}</td>
                {[r.found, r.emailed, r.replied].map((v, i) => <td key={i} className="num px-3 py-2.5 text-right">{number(v)}</td>)}
                <td className="num px-3 py-2.5 text-right text-muted">{rate(r.reply_rate)}</td>
                <td className="num px-3 py-2.5 text-right">{number(r.meetings)}</td>
                <td className="num px-3 py-2.5 text-right text-muted">{rate(r.meeting_rate)}</td>
                <td className="num px-3 py-2.5 text-right font-medium text-pine">{number(r.won)}</td>
              </tr>))}</tbody>
          </table></div>
        </>
      ) : <EmptyState title="No leads in this period" body="Run the Lead Hunter to find some." />}
    </Panel>
  );
}

function IcpList({ title, items }: { title: string; items: IcpItem[] }) {
  if (!items.length) return null;
  return (
    <div>
      <h3 className="mb-2 text-[13px] font-medium">{title}</h3>
      <ul className="space-y-1.5 text-[13px]">{items.map((n) => (
        <li key={n.name} className="flex items-baseline justify-between gap-3">
          <span>{n.name}{!n.targeted && <span className="ml-2 text-[12px] text-pine">not in an active campaign</span>}</span>
          <span className="num shrink-0 text-muted">{n.count} of {number(n.of)}</span>
        </li>))}</ul>
    </div>
  );
}

/** Who buys: business types and cities of won clients (or interested replies until there are 3 wins). */
function IcpPanel({ icp }: { icp: Icp }) {
  const title = icp.basis === "won" ? "Who buys from you" : "Who says yes";
  return (
    <Panel title={title}>
      {!icp.basis ? <EmptyState title="Nothing to learn from yet" body={icp.note || ""} /> : (
        <div className="space-y-4">
          <p className="text-[13px] text-muted">
            {icp.basis === "won" ? `From your ${icp.count} won clients.` : icp.note}
            {" "}Add the ones marked "not in an active campaign" to a campaign's business types or cities to find more like them.
          </p>
          <div className="grid gap-6 sm:grid-cols-2">
            <IcpList title="Business types" items={icp.niches} />
            <IcpList title="Cities" items={icp.cities} />
          </div>
        </div>
      )}
    </Panel>
  );
}

/** The weekly summary email to the account owner: on/off and a preview of this week's text. */
function WeeklyPanel({ on, last }: { on: boolean; last: string | null }) {
  const qc = useQueryClient();
  const [show, setShow] = useState(false);
  const toggle = useMutation({ mutationFn: (v: boolean) => api.put("/reports/weekly", { on: v }), onSuccess: () => qc.invalidateQueries({ queryKey: ["reports"] }) });
  const preview = useQuery({ queryKey: ["weekly-preview"], queryFn: () => api.get<{ text: string }>("/reports/weekly/preview"), enabled: show });
  return (
    <Panel title="Weekly email" action={<Switch label="Send me a weekly summary" checked={on} disabled={toggle.isPending} onChange={(v) => toggle.mutate(v)} />}>
      <div className="space-y-3 text-[13px]">
        <p className="text-muted">Once a week: leads found, emails, replies, meetings and deals, the source working best and who to target next. It goes to your alert email (Settings, Integrations).
          {last && <> Last sent {new Date(last).toLocaleDateString()}.</>}</p>
        <Button onClick={() => setShow((s) => !s)}>{show ? "Hide this week's email" : "Show this week's email"}</Button>
        {show && (preview.error ? <ErrorState error={preview.error} retry={preview.refetch} /> : !preview.data ? <SkeletonRows rows={4} /> :
          <pre className="whitespace-pre-wrap rounded-md bg-sunken p-3 font-[inherit] leading-relaxed">{preview.data.text}</pre>)}
      </div>
    </Panel>
  );
}
