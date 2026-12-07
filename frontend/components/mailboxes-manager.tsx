"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Badge, Button, ErrorState, Panel, SkeletonRows } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { MailboxDialog } from "@/components/mailbox-dialog";
import { MailboxHealth } from "@/components/mailbox-health";
import type { Mailbox, MailboxRole } from "@/lib/campaigns";

/** Every email account: cold email mailboxes and the hot leads email. The main mailbox's server is edited above it. */
export function MailboxesManager({ onEditMain }: { onEditMain?: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Mailbox | null>(null);
  const [newRole, setNewRole] = useState<MailboxRole>("cold");
  const q = useQuery({ queryKey: ["mailboxes"], queryFn: () => api.get<{ items: Mailbox[] }>("/mailboxes") });
  const inv = () => { qc.invalidateQueries({ queryKey: ["mailboxes"] }); qc.invalidateQueries({ queryKey: ["campaigns"] }); };
  const test = useMutation({ mutationFn: (id: number) => api.post<{ message: string }>(`/mailboxes/${id}/test`), onSuccess: (r) => toast.success(r.message), onError: toast.error });
  const recheck = useMutation({ mutationFn: (id: number) => api.post<{ mailbox: Mailbox }>(`/mailboxes/${id}/check`),
    onSuccess: (r) => { toast.success(r.mailbox.health?.summary || "Checked."); inv(); }, onError: toast.error });
  const toggle = useMutation({ mutationFn: (m: Mailbox) => api.patch(`/mailboxes/${m.id}`, { status: m.status === "active" ? "paused" : "active" }), onSuccess: inv, onError: toast.error });
  const move = useMutation({ mutationFn: (m: Mailbox) => api.patch<{ mailbox: Mailbox }>(`/mailboxes/${m.id}`, { role: m.role === "replies" ? "cold" : "replies" }),
    onSuccess: (r) => { toast.success(r.mailbox.role === "replies" ? `${r.mailbox.address} now answers hot leads. It sends no cold emails.` : `${r.mailbox.address} now sends cold emails.`); inv(); },
    onError: toast.error });
  const del = useMutation({ mutationFn: (id: number) => api.del(`/mailboxes/${id}`), onSuccess: () => { toast.success("Mailbox removed."); inv(); }, onError: toast.error });
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  if (!q.data) return <SkeletonRows rows={4} />;
  const cold = q.data.items.filter((m) => m.role !== "replies");
  const hot = q.data.items.filter((m) => m.role === "replies");
  const add = (role: MailboxRole) => { setEditing(null); setNewRole(role); setOpen(true); };
  const row = (m: Mailbox) => (
    <li key={m.id} className="flex flex-col gap-3 px-4 py-3 md:flex-row md:items-start">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2 text-[14px] font-medium">
          {m.label}
          {m.is_main && <Badge tone="bg-sunken text-muted">Main</Badge>}
          {!m.configured && <Badge tone="bg-amber-tint text-amber">Not set up</Badge>}
          {m.password_unreadable && <Badge tone="bg-danger-tint text-danger">Re-enter password</Badge>}
          {m.status === "paused" && <Badge tone="bg-amber-tint text-amber">Paused</Badge>}
          {m.in_plan === false && <Badge tone="bg-amber-tint text-amber">Not in your plan: sends nothing</Badge>}
        </div>
        <div className="text-[12.5px] text-muted">{m.address || "No address yet"}
          {m.role === "replies" ? " · answers hot leads for campaigns that don't pick their own"
            : m.campaigns.length ? ` · used by ${m.campaigns.map((c) => c.name).join(", ")}` : " · not used by a campaign"}</div>
        {m.address && <MailboxHealth m={m} />}
      </div>
      {m.role !== "replies" && <span className="num shrink-0 text-[13px] text-muted">Today {m.sent_today} of {m.cap_today}</span>}
      <div className="flex shrink-0 flex-wrap gap-1.5">
        {m.address && <Button size="sm" loading={recheck.isPending && recheck.variables === m.id} onClick={() => recheck.mutate(m.id)}>Check DNS</Button>}
        {m.configured && <Button size="sm" loading={test.isPending && test.variables === m.id} onClick={() => test.mutate(m.id)}>{m.is_main ? "Send test email" : "Test sign-in"}</Button>}
        <Button size="sm" variant="ghost" loading={move.isPending && move.variables?.id === m.id} onClick={() => move.mutate(m)}>
          {m.role === "replies" ? "Use for cold emails" : "Use for hot leads"}</Button>
        {m.is_main && m.status === "paused" && <Button size="sm" variant="ghost" onClick={() => toggle.mutate(m)}>Resume</Button>}
        {m.is_main ? <Button size="sm" variant="ghost" onClick={onEditMain}>Edit server</Button> : <>
          <Button size="sm" variant="ghost" onClick={() => { setEditing(m); setOpen(true); }}>Edit</Button>
          <Button size="sm" variant="ghost" onClick={() => toggle.mutate(m)}>{m.status === "active" ? "Pause" : "Resume"}</Button>
          <Button size="sm" variant="ghost" className="text-danger" onClick={async () => {
            if (await confirm({ title: `Remove ${m.label}?`, body: "Campaigns stop sending from it. Leads it wrote to get their next email from another mailbox of their campaign.", confirm: "Remove mailbox", danger: true })) del.mutate(m.id);
          }}>Remove</Button>
        </>}
      </div>
    </li>
  );
  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h2 className="text-[15px] font-semibold">Cold email mailboxes</h2>
            <p className="max-w-[70ch] text-[13px] text-muted">Send the first emails and follow-ups. Use addresses on a separate sending domain so your main domain stays safe. A campaign can use several: cold emails are spread across them, each within its own daily limit.</p>
          </div>
          <Button variant="primary" onClick={() => add("cold")}>Add cold mailbox</Button>
        </div>
        <Panel pad={false}>
          {cold.length ? <ul className="divide-y divide-line">{cold.map(row)}</ul>
            : <p className="px-4 py-5 text-[13px] text-muted">No cold email mailbox yet, so no cold emails go out. Add one, or move a mailbox here from Hot leads.</p>}
        </Panel>
      </section>
      <section className="space-y-3">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h2 className="text-[15px] font-semibold">Hot leads emails</h2>
            <p className="max-w-[70ch] text-[13px] text-muted">When someone replies, answers, proposals and payment emails come from these addresses, in the same thread. Use people&apos;s addresses on your main domain; add one per person who handles leads. They never send cold emails. Each campaign picks which ones it uses; a campaign that picks none uses all of them, sharing new hot leads between them.</p>
          </div>
          <Button onClick={() => add("replies")}>Add hot leads email</Button>
        </div>
        <Panel pad={false}>
          {hot.length ? <ul className="divide-y divide-line">{hot.map(row)}</ul>
            : <p className="px-4 py-5 text-[13px] text-muted">Not set. Replies go from the cold mailbox that first wrote to the lead.</p>}
        </Panel>
      </section>
      <p className="text-[12.5px] text-faint">Passwords are encrypted and never shown again.</p>
      <MailboxDialog open={open} onClose={() => setOpen(false)} mailbox={editing} role={newRole} />
    </div>
  );
}

