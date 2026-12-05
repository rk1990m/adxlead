"use client";
import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import { api, BILLING_STATE } from "@/lib/api";
import type { DealRow } from "@/lib/api";
import { dateTime, money } from "@/lib/format";
import { Badge, EmptyState, ErrorState, PageHeader, Panel, SkeletonRows, StatusBadge, Tabs } from "@/components/ui";

export default function ProposalsPage() {
  const [tab, setTab] = useState("all");
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["deals"], queryFn: () => api.get<{ items: DealRow[] }>("/deals"), refetchInterval: 60_000 });
  const items = (data?.items || []).filter((d) => tab === "all" || d.status === tab);
  const count = (s: string) => (data?.items || []).filter((d) => d.status === s).length;
  const sum = (s: string) => (data?.items || []).filter((d) => d.status === s).reduce((a, d) => a + d.first_payment, 0);
  return (
    <>
      <PageHeader title="Proposals" description="Proposals you've drafted and sent, whether the client opened them, and whether they've paid." />
      <div className="mb-4 grid gap-px overflow-hidden rounded-[var(--radius-panel)] border border-line bg-line sm:grid-cols-3">
        {[["Drafts", count("draft"), sum("draft")], ["Sent, waiting for payment", count("sent"), sum("sent")], ["Paid", count("paid"), sum("paid")]].map(([l, n, v]) => (
          <div key={String(l)} className="bg-surface px-4 py-3"><div className="text-[12.5px] text-muted">{l}</div>
            <div className="flex items-baseline gap-2"><span className="num text-[20px] font-semibold">{n}</span><span className="num text-[13px] text-muted">{money(Number(v))}</span></div></div>
        ))}
      </div>
      <Panel pad={false}>
        <div className="px-4 pt-2"><Tabs value={tab} onChange={setTab} tabs={[{ id: "all", label: "All" }, { id: "draft", label: "Drafts", count: count("draft") }, { id: "sent", label: "Sent", count: count("sent") }, { id: "paid", label: "Paid", count: count("paid") }]} /></div>
        {error ? <ErrorState error={error} retry={refetch} /> : isLoading ? <SkeletonRows /> : items.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="border-b border-line text-[12px] text-muted"><tr>
                <th className="px-4 py-2 font-medium">Client</th><th className="px-3 py-2 font-medium">Plan</th><th className="px-3 py-2 font-medium">First payment</th>
                <th className="px-3 py-2 font-medium">Status</th><th className="px-3 py-2 font-medium">Opened</th><th className="px-3 py-2 font-medium">Follow-ups</th><th className="px-3 py-2 font-medium">Updated</th></tr></thead>
              <tbody className="divide-y divide-line">{items.map((d) => (
                <tr key={d.id} className="hover:bg-canvas/70">
                  <td className="px-4 py-2.5"><Link href={`/proposals/edit?id=${d.id}`} className="font-medium hover:text-pine">{d.company}</Link><div className="text-[12px] text-muted">{d.contact_name || d.email}</div></td>
                  <td className="px-3 py-2.5 text-muted">{d.kind === "list" ? `${d.seats} item${d.seats === 1 ? "" : "s"} · ${d.billing}` : `${d.package} · ${d.billing} · ${d.seats} seat${d.seats === 1 ? "" : "s"}`}</td>
                  <td className="num px-3 py-2.5 font-medium">{d.currency && d.currency !== "USD" ? `${d.currency} ${d.first_payment.toLocaleString("en-US")}` : money(d.first_payment)}</td>
                  <td className="px-3 py-2.5">{d.billing_state && BILLING_STATE[d.billing_state] && d.billing_state !== "active"
                    ? <span title={d.billing_state_at ? `Updated ${dateTime(d.billing_state_at)}` : undefined}><Badge tone={BILLING_STATE[d.billing_state].tone}>{BILLING_STATE[d.billing_state].label}{d.billing_state === "renewed" && d.renewals_paid ? ` ×${d.renewals_paid}` : ""}</Badge></span>
                    : <StatusBadge status={d.status} label={{ draft: "Draft", sent: "Waiting for payment", paid: "Paid" }[d.status]} />}</td>
                  <td className="num px-3 py-2.5 text-muted">{d.views}×</td>
                  <td className="num px-3 py-2.5 text-muted">{d.followups_sent}</td>
                  <td className="px-3 py-2.5 text-muted">{dateTime(d.paid_at || d.sent_at || d.created_at)}</td>
                </tr>))}</tbody>
            </table>
          </div>
        ) : <EmptyState icon={<FileText className="size-7" />} title="No proposals here" body="Open a lead that's interested or has a meeting booked, then choose Create proposal." action={<Link href="/pipeline" className="text-[13px] font-medium text-pine hover:underline">Go to the pipeline</Link>} />}
      </Panel>
    </>
  );
}
