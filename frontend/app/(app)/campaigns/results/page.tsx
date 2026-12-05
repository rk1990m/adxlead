"use client";
import Link from "next/link";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { api } from "@/lib/api";
import { ago, dateTime } from "@/lib/format";
import { EmptyState, ErrorState, PageHeader, Panel, SkeletonRows, StatusBadge, cx } from "@/components/ui";

type Row = { id: number; company: string; email: string | null; contact_name: string | null; status: string; updated_at: string; last_email_at: string | null };
type Results = { campaign: { id: number; name: string; status: string }; counts: Record<string, number>; labels: Record<string, string>; lists: Record<string, Row[]> };

// The first-email journey, in the order a lead moves through it. "sent" is the total the others are part of.
const ORDER = ["sent", "replied", "following_up", "no_reply", "unsubscribed", "bounced", "recovered", "waiting"];
const HINT: Record<string, string> = {
  sent: "Leads that got email 1.",
  replied: "Answered. The conversation continues in Inbox.",
  following_up: "Follow-ups 2 to 4 are still going out.",
  no_reply: "All emails sent, no answer. They come back in the nurture check-in.",
  unsubscribed: "Asked to stop. Still potential customers for your other offers.",
  bounced: "Address didn't work and no other was found. Add a real one on the lead.",
  recovered: "First address bounced; emailing moved to another address of the company.",
  waiting: "Found and checked, email 1 not sent yet.",
};

function Results() {
  const id = useSearchParams().get("id");
  const [bucket, setBucket] = useState("sent");
  const q = useQuery({ queryKey: ["campaign-results", id], queryFn: () => api.get<Results>(`/campaigns/${id}/results`), enabled: !!id });
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  if (!q.data) return <SkeletonRows rows={8} />;
  const { campaign, counts, labels, lists } = q.data;
  const sent = counts.sent || 0;
  const pct = (n: number) => (sent ? `${Math.round((n / sent) * 100)}% of sent` : "");
  const rows = lists[bucket] || [];
  return (
    <>
      <Link href="/campaigns" className="mb-3 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft className="size-3.5" />Campaigns</Link>
      <PageHeader title={`${campaign.name}: results`} description="What happened after the first email. Click a number to see the leads." />
      <div className="mb-5 grid gap-px overflow-hidden rounded-[var(--radius-panel)] border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
        {ORDER.map((k) => (
          <button key={k} type="button" onClick={() => setBucket(k)} aria-pressed={bucket === k}
            className={cx("bg-surface px-4 py-3 text-left focus-visible:relative focus-visible:outline-2 focus-visible:outline-pine",
              bucket === k ? "bg-pine-tint" : "hover:bg-canvas")}>
            <div className="text-[12.5px] text-muted">{labels[k]}</div>
            <div className="flex items-baseline gap-2">
              <span className="num text-[22px] font-semibold">{counts[k] || 0}</span>
              {k !== "sent" && k !== "waiting" && <span className="num text-[12px] text-muted">{pct(counts[k] || 0)}</span>}
            </div>
          </button>
        ))}
      </div>
      <Panel title={labels[bucket]} pad={false}>
        <p className="px-4 pb-2 text-[13px] text-muted">{HINT[bucket]}</p>
        {rows.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="border-y border-line text-[12px] text-muted"><tr>
                <th className="px-4 py-2 font-medium">Company</th><th className="px-3 py-2 font-medium">Email</th>
                <th className="px-3 py-2 font-medium">Stage</th><th className="px-3 py-2 font-medium">Last email</th><th className="px-3 py-2 font-medium">Updated</th></tr></thead>
              <tbody className="divide-y divide-line">{rows.map((r) => (
                <tr key={r.id} className="hover:bg-canvas/70">
                  <td className="px-4 py-2.5"><Link href={`/leads/view?id=${r.id}`} className="font-medium hover:text-pine">{r.company}</Link>
                    {r.contact_name && <div className="text-[12px] text-muted">{r.contact_name}</div>}</td>
                  <td className="break-all px-3 py-2.5 text-muted">{r.email || "–"}</td>
                  <td className="px-3 py-2.5"><StatusBadge status={r.status} /></td>
                  <td className="px-3 py-2.5 text-muted">{r.last_email_at ? dateTime(r.last_email_at) : "–"}</td>
                  <td className="px-3 py-2.5 text-muted">{ago(r.updated_at)}</td>
                </tr>))}</tbody>
            </table>
          </div>
        ) : <EmptyState title="No leads here" body={sent ? "Nothing in this group yet." : "Results appear after the first emails go out."} />}
      </Panel>
    </>
  );
}

export default function CampaignResultsPage() {
  return <Suspense fallback={<SkeletonRows rows={8} />}><Results /></Suspense>;
}
