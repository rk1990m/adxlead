"use client";
import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCcw, ShieldAlert, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { useAuth } from "@/components/providers";
import { Badge, Button, EmptyState, ErrorState, PageHeader, Panel, SkeletonRows, Switch, Tabs, Textarea, cx } from "@/components/ui";
import { useToast } from "@/components/ui/feedback";

type Answer = { id: number; subject: string; body: string; status: "draft" | "approved" | "sent" | "skipped"; note: string | null; created_at: string; sent_at: string | null };
type Item = { id: number; from_email: string; subject: string; body: string; status: "new" | "escalated" | "answered" | "ignored"; note: string | null;
  category: string | null; verified: number; created_at: string; account?: { name: string; plan: string; status: string } | null; answers: Answer[] };
type Data = { items: Item[]; counts: Record<string, number>; drafts: number; autopilot: boolean; configured: boolean; last_run: string | null };

const CAT: Record<string, string> = { how_to: "How-to", plans: "Plans", trial: "Trial", technical: "Technical", billing: "Billing",
  account: "Account", complaint: "Complaint", sensitive: "Sensitive", other: "Other" };

function Draft({ a, onDone }: { a: Answer; onDone: () => void }) {
  const toast = useToast();
  const [text, setText] = useState(a.body);
  const act = useMutation({
    mutationFn: (action: "approve" | "save" | "skip") => api.post<{ sent: number }>(`/admin/support/answers/${a.id}`, { action, body: text }),
    onSuccess: (r, action) => { toast.success(action === "approve" ? (r.sent ? "Answer sent" : "Approved") : action === "skip" ? "Skipped" : "Saved"); onDone(); },
    onError: (e: Error) => toast.error(e),
  });
  if (a.status !== "draft") return (
    <div className="rounded-[var(--radius-control)] border border-line bg-sunken/50 p-3 text-[13px]">
      <div className="mb-1 text-[12px] text-muted">{a.status === "sent" ? `Answer sent ${ago(a.sent_at)}` : a.status === "approved" ? "Approved, sending" : "Skipped"}</div>
      <p className="whitespace-pre-line">{a.body}</p>
    </div>
  );
  return (
    <div className="space-y-2">
      <div className="text-[12px] text-muted">AI draft{a.note && <span className="text-amber"> · check: {a.note}</span>}</div>
      <Textarea aria-label="Answer" value={text} onChange={(e) => setText(e.target.value)} className="min-h-40 font-[family-name:var(--font-letter)] text-[14px]" />
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" size="sm" loading={act.isPending} onClick={() => act.mutate("approve")}>Send answer</Button>
        <Button size="sm" disabled={act.isPending} onClick={() => act.mutate("save")}>Save</Button>
        <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => act.mutate("skip")}>Skip</Button>
      </div>
    </div>
  );
}

function OwnReply({ item, onDone }: { item: Item; onDone: () => void }) {
  const toast = useToast();
  const [text, setText] = useState("");
  const send = useMutation({ mutationFn: () => api.post(`/admin/support/${item.id}/reply`, { body: text }), onSuccess: () => { toast.success("Answer sent"); onDone(); }, onError: (e: Error) => toast.error(e) });
  const close = useMutation({ mutationFn: () => api.post(`/admin/support/${item.id}/close`), onSuccess: () => { toast.success("Closed"); onDone(); }, onError: (e: Error) => toast.error(e) });
  const redraft = useMutation({ mutationFn: () => api.post(`/admin/support/${item.id}/redraft`), onSuccess: () => { toast.success("Draft ready"); onDone(); }, onError: (e: Error) => toast.error(e) });
  return (
    <div className="space-y-2">
      <Textarea aria-label="Your answer" placeholder="Write your answer…" value={text} onChange={(e) => setText(e.target.value)} className="min-h-32 font-[family-name:var(--font-letter)] text-[14px]" />
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" size="sm" loading={send.isPending} disabled={!text.trim()} onClick={() => send.mutate()}>Send answer</Button>
        {item.category !== "sensitive" && <Button size="sm" loading={redraft.isPending} onClick={() => redraft.mutate()}>Write AI draft</Button>}
        <Button size="sm" variant="ghost" disabled={close.isPending} onClick={() => close.mutate()}>Close without answering</Button>
      </div>
    </div>
  );
}

/** AdxLead's own support inbox (support@): customers' emails, AI drafts waiting for approval, sensitive ones for the owner. */
export default function SupportInboxPage() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [show, setShow] = useState("open");
  const q = useQuery({ queryKey: ["support", show], queryFn: () => api.get<Data>(`/admin/support?show=${show}`), enabled: !!me?.is_admin, refetchInterval: 60_000 });
  const refresh = () => qc.invalidateQueries({ queryKey: ["support"] });
  const check = useMutation({ mutationFn: () => api.post<{ new: number; sent: number }>("/admin/support/check"), onSuccess: (r) => { toast.success(`${r.new} new email${r.new === 1 ? "" : "s"}`); refresh(); }, onError: (e: Error) => toast.error(e) });
  const pilot = useMutation({ mutationFn: (on: boolean) => api.post("/admin/support/autopilot", { on }), onSuccess: refresh, onError: (e: Error) => toast.error(e) });
  if (me && !me.is_admin) return <EmptyState title="Only the platform owner can open the support inbox" />;
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  if (!q.data) return <SkeletonRows rows={6} />;
  const d = q.data;
  return (
    <>
      <PageHeader title="Support inbox" description="Customers' emails to your support address. AI drafts answers from AdxLead's own help pages; refunds, legal, data, account and payment questions always come to you."
        actions={<Button icon={<RefreshCcw className="size-4" />} loading={check.isPending} disabled={!d.configured} onClick={() => check.mutate()}>Check now</Button>} />
      {!d.configured && <Panel className="mb-4"><p className="text-[13px] text-amber">Not connected yet. In <Link href="/admin" className="font-medium underline">Admin</Link>, AdxLead email, fill the support inbox: IMAP server imap.hostinger.com, port 993, your support address and its password.</p></Panel>}
      <Panel className="mb-4">
        <div className="flex flex-wrap items-center justify-between gap-3 text-[13px]">
          <div><b>{d.drafts}</b> draft{d.drafts === 1 ? "" : "s"} waiting · <b>{d.counts.escalated || 0}</b> for you{d.last_run && <span className="text-muted"> · inbox read {ago(d.last_run)}</span>}</div>
          <div className="flex items-center gap-2"><Switch checked={d.autopilot} onChange={(v) => pilot.mutate(v)} label="Send how-to, plans and trial answers on their own" />
            <span>Send how-to, plans and trial answers on their own</span></div>
        </div>
        {d.autopilot && <p className="mt-2 text-[12.5px] text-muted">Only when the sender is verified and the draft passes every check. Everything else still waits for you.</p>}
      </Panel>
      <Tabs value={show} onChange={setShow} tabs={[{ id: "open", label: "Needs you" }, { id: "all", label: "All" }, { id: "ignored", label: "Ignored" }]} />
      <div className="mt-4 space-y-4">
        {d.items.length === 0 ? <EmptyState title={show === "open" ? "Nothing waiting" : "No emails here"} body={show === "open" ? "New support emails show up here after the inbox is read." : undefined} /> :
          d.items.map((it) => {
            const draft = it.answers.find((a) => a.status === "draft");
            return (
              <Panel key={it.id}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="font-semibold">{it.subject || "(no subject)"}</div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
                      <span>{it.from_email}</span>
                      {it.verified ? <span className="inline-flex items-center gap-1"><ShieldCheck className="size-3.5 text-pine" />verified</span> : <span className="inline-flex items-center gap-1 text-amber"><ShieldAlert className="size-3.5" />not verified</span>}
                      {it.account && <span>· {it.account.name} ({it.account.plan}, {it.account.status})</span>}
                      <span>· {ago(it.created_at)}</span>
                    </div>
                  </div>
                  <div className="flex gap-1">
                    {it.category && <Badge tone={cx(it.category === "sensitive" ? "bg-danger-tint text-danger" : "bg-sunken text-muted")}>{CAT[it.category] || it.category}</Badge>}
                    <Badge tone={it.status === "escalated" ? "bg-amber-tint text-amber" : it.status === "answered" ? "bg-pine-tint text-pine" : "bg-sunken text-muted"}>
                      {it.status === "escalated" ? "For you" : it.status === "answered" ? "Answered" : it.status === "ignored" ? "Ignored" : "Draft ready"}</Badge>
                  </div>
                </div>
                <p className="mt-3 whitespace-pre-line rounded-[var(--radius-control)] bg-sunken/50 p-3 text-[13.5px]">{it.body}</p>
                {it.note && <p className="mt-2 text-[12.5px] text-muted">{it.note}</p>}
                <div className="mt-3 space-y-3">
                  {it.answers.filter((a) => a.status !== "draft").map((a) => <Draft key={a.id} a={a} onDone={refresh} />)}
                  {draft ? <Draft a={draft} onDone={refresh} /> : (it.status === "escalated" || it.status === "new") && <OwnReply item={it} onDone={refresh} />}
                </div>
              </Panel>
            );
          })}
      </div>
    </>
  );
}
