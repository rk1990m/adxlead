"use client";
import { Attachments } from "@/components/attachments";
import { CampaignFilter } from "@/components/campaign-select";
import { useCampaignFilter } from "@/lib/hooks";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Inbox as InboxIcon } from "lucide-react";
import { api } from "@/lib/api";
import type { Lead, Message } from "@/lib/api";
import { ago, CATEGORY_LABEL, dateTime, STATUS_LABEL } from "@/lib/format";
import { Badge, Button, EmptyState, ErrorState, PageHeader, Select, SkeletonRows, StatusBadge, Textarea, cx } from "@/components/ui";
import { EmailCard } from "@/components/shared";
import { useToast } from "@/components/ui/feedback";

type Conv = { lead_id: number; company: string; email: string | null; contact_name: string | null; status: string; category: string | null;
  subject: string; snippet: string; received_at: string; pending_reply: { id: number; status: string; note: string | null } | null };

const BOXES: { id: string; label: string }[] = [
  { id: "all", label: "All replies" }, { id: "approval", label: "Needs approval" }, { id: "interested", label: "Interested" },
  { id: "question", label: "Questions" }, { id: "later", label: "Follow up later" }, { id: "not_interested", label: "Not interested" },
  { id: "unsubscribed", label: "Unsubscribed" },
];

export default function InboxPage() {
  const [box, setBox] = useState("all");
  const [openId, setOpenId] = useState<number | null>(null);
  const [campaign] = useCampaignFilter();
  const counts = useQuery({ queryKey: ["inbox", "counts", campaign], queryFn: () => api.get<Record<string, number>>(`/inbox/counts?campaign=${campaign}`), refetchInterval: 60_000 });
  const list = useQuery({ queryKey: ["inbox", box, campaign], queryFn: () => api.get<{ items: Conv[] }>(`/inbox?box=${box}&campaign=${campaign}`), refetchInterval: 60_000 });
  useEffect(() => { setOpenId(null); }, [box, campaign]);

  return (
    <>
      <PageHeader title="Inbox" description="Every reply, sorted by the agent. Sensitive or unclear replies wait for your approval; nothing unapproved is sent in that case." actions={<CampaignFilter />} />
      <div className="md:hidden mb-3">
        <Select aria-label="Folder" value={box} onChange={(e) => setBox(e.target.value)}>
          {BOXES.map((b) => <option key={b.id} value={b.id}>{b.label} ({counts.data?.[b.id] ?? 0})</option>)}
        </Select>
      </div>
      <div className="grid min-h-[600px] overflow-hidden rounded-[var(--radius-panel)] border border-line bg-surface md:grid-cols-[200px_300px_minmax(0,1fr)]">
        <nav className="hidden border-r border-line p-2 md:block" aria-label="Inbox folders">
          {BOXES.map((b) => (
            <button key={b.id} onClick={() => setBox(b.id)} aria-current={box === b.id}
              className={cx("flex w-full items-center justify-between rounded-[var(--radius-control)] px-2.5 py-1.5 text-left text-[13px]",
                box === b.id ? "bg-pine-tint font-medium text-pine-deep" : "text-muted hover:bg-sunken hover:text-ink")}>
              {b.label}
              {!!counts.data?.[b.id] && <span className={cx("num rounded px-1.5 text-[11px]", b.id === "approval" ? "bg-amber-tint font-semibold text-amber" : "text-faint")}>{counts.data[b.id]}</span>}
            </button>
          ))}
        </nav>
        <div className={cx("border-r border-line", openId != null && "hidden md:block")}>
          {list.error ? <ErrorState error={list.error} retry={list.refetch} /> : list.isLoading ? <SkeletonRows rows={8} /> : list.data?.items.length ? (
            <ul className="max-h-[720px] divide-y divide-line overflow-y-auto">
              {list.data.items.map((c) => (
                <li key={c.lead_id}>
                  <button onClick={() => setOpenId(c.lead_id)} className={cx("block w-full px-4 py-3 text-left hover:bg-canvas", openId === c.lead_id && "bg-pine-tint/50")}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-[13.5px] font-medium">{c.contact_name || c.company}</span>
                      <span className="shrink-0 text-[11.5px] text-muted">{ago(c.received_at)}</span>
                    </div>
                    <div className="truncate text-[12.5px] text-muted">{c.company}</div>
                    <div className="mt-1 line-clamp-2 text-[12.5px] text-ink/80">{c.snippet}</div>
                    <div className="mt-1.5 flex gap-1.5">
                      {c.category && <Badge>{CATEGORY_LABEL[c.category] || c.category}</Badge>}
                      {c.pending_reply && ["escalated", "draft"].includes(c.pending_reply.status) && <Badge tone="bg-amber-tint text-amber">Needs approval</Badge>}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          ) : <EmptyState icon={<InboxIcon className="size-7" />} title="No replies here" body={box === "all" ? "Replies to your emails show up here within 15 minutes." : "Nothing in this folder."} />}
        </div>
        <div className={cx(!openId && "hidden md:block")}>
          {openId ? <Thread leadId={openId} onBack={() => setOpenId(null)} /> : <EmptyState title="Select a conversation" body="Pick a reply on the left to read it and answer." />}
        </div>
      </div>
    </>
  );
}

function Thread({ leadId, onBack }: { leadId: number; onBack: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [text, setText] = useState("");
  const { data, isLoading } = useQuery({
    queryKey: ["lead", String(leadId)],
    queryFn: () => api.get<{ lead: Lead; messages: Message[] }>(`/leads/${leadId}`),
  });
  const inv = () => { qc.invalidateQueries({ queryKey: ["lead", String(leadId)] }); qc.invalidateQueries({ queryKey: ["inbox"] }); };
  const write = useMutation({ mutationFn: () => api.post<{ sent: boolean }>(`/leads/${leadId}/reply`, { body: text }), onSuccess: (r) => { setText(""); inv(); toast.success(r.sent ? "Reply sent." : "Couldn't send right now. It's queued and goes out on the next run."); }, onError: toast.error });
  const status = useMutation({
    mutationFn: (s: string) => api.patch(`/leads/${leadId}`, { status: s }),
    onSuccess: (_r, s) => { inv(); toast.success(s === "nurture" ? "Will follow up in about 90 days." : `Marked as ${STATUS_LABEL[s]}.`); },
    onError: toast.error,
  });
  if (isLoading || !data) return <SkeletonRows rows={8} />;
  const { lead, messages } = data;
  const thread = messages.filter((m) => m.status === "sent" || m.kind === "inbound");
  const pending = messages.filter((m) => m.kind === "reply" && ["escalated", "draft", "approved"].includes(m.status));
  const lastIn = [...messages].reverse().find((m) => m.kind === "inbound");
  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
        <button className="rounded p-1 text-muted hover:bg-sunken md:hidden" onClick={onBack} aria-label="Back to list"><ArrowLeft className="size-4" /></button>
        <div className="min-w-0 flex-1">
          <Link href={`/leads/view?id=${lead.id}`} className="block truncate text-[14px] font-semibold hover:text-pine">{lead.contact_name || lead.company}</Link>
          <span className="block truncate text-[12.5px] text-muted">{lead.company} · {lead.email}</span>
        </div>
        <StatusBadge status={lead.status} />
        {lastIn?.category && <Badge tone="bg-sky-tint text-sky">AI: {CATEGORY_LABEL[lastIn.category] || lastIn.category}</Badge>}
      </div>
      <div className="flex-1 space-y-3 overflow-y-auto p-4" style={{ maxHeight: 520 }}>
        {thread.map((m) => (
          <div key={m.id} className={cx("max-w-[92%] rounded-[var(--radius-panel)] border px-3.5 py-2.5", m.kind === "inbound" ? "border-line bg-canvas" : "ml-auto border-pine/20 bg-pine-tint/40")}>
            <div className="mb-1 flex gap-2 text-[12px] text-muted"><b className="font-medium text-ink">{m.kind === "inbound" ? lead.contact_name || lead.email : "You"}</b><span className="ml-auto">{dateTime(m.sent_at || m.created_at)}</span></div>
            <pre className="whitespace-pre-wrap font-[inherit] text-[13.5px] leading-relaxed">{m.body}</pre>
            {m.kind === "inbound" && <Attachments json={m.attachments} />}
          </div>
        ))}
        {pending.map((m) => (
          <div key={m.id}><p className="mb-1.5 text-[12px] font-medium text-muted">{m.status === "approved" ? "Approved reply, sending on the next run" : "Suggested reply"}</p>
            <EmailCard m={{ ...m, email: lead.email || undefined, contact_name: lead.contact_name || undefined }} invalidate={[["inbox"]]} /></div>
        ))}
      </div>
      <div className="border-t border-line p-3">
        <Textarea aria-label="Write a reply" value={text} onChange={(e) => setText(e.target.value)} placeholder="Write your own reply. It goes out as soon as you press Send. Your signature is added automatically." className="min-h-20" />
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Button size="sm" variant="primary" disabled={!text.trim()} loading={write.isPending} onClick={() => write.mutate()}>Send reply</Button>
          <Button size="sm" onClick={() => status.mutate("meeting_booked")}>Meeting booked</Button>
          <Button size="sm" onClick={() => status.mutate("nurture")}>Follow up later</Button>
          <Button size="sm" variant="ghost" className="ml-auto" onClick={() => status.mutate("lost")}>Mark as not interested</Button>
        </div>
      </div>
    </div>
  );
}
