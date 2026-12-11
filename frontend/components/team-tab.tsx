"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, UserPlus } from "lucide-react";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { Badge, Button, ErrorState, Field, Input, PasswordInput, SkeletonRows } from "@/components/ui";
import { FoldPanel } from "@/components/ui/fold";
import { useConfirm, useToast } from "@/components/ui/feedback";

type Team = { members: { id: number; email: string; name: string | null; role: string; last_login_at: string | null }[];
  invites: { id: number; email: string; expires_at: string }[]; seats: number; used: number; can_manage: boolean; you: number | null };

/** Team members of a customer account. The account owner invites and removes people; members see the list. */
export function TeamTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [email, setEmail] = useState("");
  const q = useQuery({ queryKey: ["team"], queryFn: () => api.get<Team>("/team") });
  const set = (msg: string) => (d: Team) => { qc.setQueryData(["team"], { ...q.data, ...d }); toast.success(msg); };
  const invite = useMutation({ mutationFn: () => api.post<Team>("/team/invite", { email }), onSuccess: (d) => { set("Invite sent")(d); setEmail(""); }, onError: toast.error });
  const resend = useMutation({ mutationFn: (id: number) => api.post<Team>(`/team/invites/${id}/resend`), onSuccess: set("Invite sent again"), onError: toast.error });
  const cancel = useMutation({ mutationFn: (id: number) => api.del<Team>(`/team/invites/${id}`), onSuccess: set("Invite cancelled"), onError: toast.error });
  const remove = useMutation({ mutationFn: (id: number) => api.del<Team>(`/team/members/${id}`), onSuccess: set("Removed from the team"), onError: toast.error });
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  if (!q.data) return <SkeletonRows rows={4} />;
  const d = q.data;
  const full = d.used >= d.seats;
  return (
    <div className="max-w-2xl space-y-4">
      <FoldPanel id="settings:team-members" title="Team members" defaultOpen action={<span className="num text-[12.5px] text-muted">{d.used} of {d.seats} seats used</span>}
        guide={{ what: "Everyone who can sign in to this account.", note: "Remove takes away someone's login at once. The account's data stays." }}>
        <ul className="divide-y divide-line text-[13px]">
          {d.members.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
              <div><span className="font-medium">{m.name || m.email}</span>{m.role === "owner" && <Badge tone="ml-2 bg-sunken text-muted">Account owner</Badge>}{m.id === d.you && <Badge tone="ml-2 bg-pine-tint text-pine">You</Badge>}
                <div className="text-[12px] text-muted">{m.email}{m.last_login_at ? ` · last in ${ago(m.last_login_at)}` : " · hasn't logged in yet"}</div></div>
              {d.can_manage && m.role !== "owner" && <Button size="sm" variant="ghost" disabled={remove.isPending}
                onClick={async () => { if (await confirm({ title: `Remove ${m.name || m.email}?`, body: "Their login stops working right away. The account's data stays.", confirm: "Remove", danger: true })) remove.mutate(m.id); }}>Remove</Button>}
            </li>
          ))}
          {d.invites.map((i) => (
            <li key={`i${i.id}`} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
              <div><span className="font-medium">{i.email}</span><Badge tone="ml-2 bg-amber-tint text-amber">Invite waiting</Badge>
                <div className="text-[12px] text-muted">The link works until {i.expires_at.slice(0, 10)}.</div></div>
              {d.can_manage && <div className="flex gap-1">
                <Button size="sm" variant="ghost" disabled={resend.isPending} onClick={() => resend.mutate(i.id)}>Send again</Button>
                <Button size="sm" variant="ghost" disabled={cancel.isPending} onClick={() => cancel.mutate(i.id)}>Cancel</Button>
              </div>}
            </li>
          ))}
        </ul>
      </FoldPanel>
      {d.can_manage ? (
        <FoldPanel id="settings:team-invite" title="Invite someone"
          guide={{ what: "Give a colleague their own login to this account.", steps: ["Type their work email address.", "Press Send invite. They get an email with a link to set their password.", "The link works for 7 days. Use Send again if it ran out."],
            note: "Team members can do everything except team, billing, data download and closing the account." }}>
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); invite.mutate(); }}>
            <div className="min-w-60 flex-1"><Field label="Their email" htmlFor="inv-email"><Input id="inv-email" type="email" autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} disabled={full} /></Field></div>
            <Button type="submit" variant="primary" icon={<UserPlus className="size-4" />} loading={invite.isPending} disabled={full || !email.includes("@")}>Send invite</Button>
          </form>
          <p className="mt-2 text-[12.5px] text-muted">{full ? "Every seat on your plan is in use. Upgrade in Account and plan, or cancel a waiting invite." : "They get an email with a link to set their password. Team members can do everything except team, billing, data export and closing the account."}</p>
        </FoldPanel>
      ) : <p className="text-[13px] text-muted">Only the account owner can invite or remove people.</p>}
    </div>
  );
}

/** Download all of the account's data, or close the account and delete it. Account owner only. */
export function DataTab({ canManage }: { canManage: boolean }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [pw, setPw] = useState("");
  const close = useMutation({
    mutationFn: () => api.post("/account/close", { confirm: true, password: pw }),
    onSuccess: () => { window.location.href = "/?closed=1"; },
    onError: toast.error,
  });
  if (!canManage) return <p className="text-[13px] text-muted">Only the account owner can export the account&apos;s data or close the account.</p>;
  return (
    <div className="max-w-2xl space-y-4">
      <FoldPanel id="settings:data-download" title="Download your data" defaultOpen
        guide={{ what: "A copy of everything in your account, to keep or to move elsewhere.", steps: ["Press Download my data.", "Open the ZIP file. Each part of your account is a spreadsheet (CSV) that Excel or Google Sheets can open."] }}>
        <p className="text-[13px] text-muted">One ZIP file with a spreadsheet (CSV) for each part of your account: leads, emails, campaigns, deals and more, plus your team list. Passwords, API keys and payment keys are never included.</p>
        <a href="/api/v1/account/export" className="mt-3 inline-flex items-center gap-2 rounded-[var(--radius-control)] border border-line px-3 py-1.5 text-[13px] font-medium hover:bg-sunken"><Download className="size-4" /> Download my data</a>
      </FoldPanel>
      <FoldPanel id="settings:data-close" title="Close the account"
        guide={{ what: "Deletes this account and all of its data for good.", steps: ["Download your data first if you want to keep it.", "Type your password and press Close account, then confirm."], note: "This can't be undone." }}>
        <p className="text-[13px] text-muted">Your plan is cancelled, everyone in the team is signed out, and the account&apos;s data is deleted from AdxLead. Encrypted backups are deleted within 30 days. This can&apos;t be undone, so download your data first if you want to keep it.</p>
        <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={async (e) => { e.preventDefault(); if (await confirm({ title: "Close the account and delete its data?", body: "Everything in this account is deleted and every login stops working. This can't be undone.", confirm: "Close account", danger: true })) close.mutate(); }}>
          <div className="min-w-60 flex-1"><Field label="Your password" htmlFor="close-pw"><PasswordInput id="close-pw" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></Field></div>
          <Button type="submit" variant="danger" loading={close.isPending} disabled={!pw}>Close account</Button>
        </form>
      </FoldPanel>
    </div>
  );
}
