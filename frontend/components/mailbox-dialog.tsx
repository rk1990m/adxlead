"use client";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Mailbox, MailboxRole } from "@/lib/campaigns";
import { Button, Dialog, Field, Input, PasswordInput } from "@/components/ui";
import { Guide } from "@/components/ui/fold";
import { useToast } from "@/components/ui/feedback";

const EMPTY = { role: "cold" as MailboxRole, label: "", from_name: "", from_email: "", smtp_host: "", smtp_port: "", smtp_user: "", smtp_password: "", imap_host: "", imap_port: "", daily_limit: "" };

/** Add or edit a sending mailbox. Every mailbox added here is shared: any campaign can use it. */
export function MailboxDialog({ open, onClose, mailbox, onSaved, role = "cold" }: { open: boolean; onClose: () => void; mailbox?: Mailbox | null; onSaved?: (m: Mailbox) => void; role?: MailboxRole }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [f, setF] = useState(EMPTY);
  useEffect(() => {
    if (!open) return;
    setF(mailbox ? { role: mailbox.role, label: mailbox.label, from_name: mailbox.from_name, from_email: mailbox.from_email, smtp_host: mailbox.smtp_host, smtp_port: mailbox.smtp_port,
      smtp_user: mailbox.smtp_user, smtp_password: "", imap_host: mailbox.imap_host, imap_port: mailbox.imap_port, daily_limit: mailbox.daily_limit ? String(mailbox.daily_limit) : "" } : { ...EMPTY, role });
  }, [open, mailbox, role]);
  const set = (k: keyof typeof EMPTY) => (e: React.ChangeEvent<HTMLInputElement>) => {
    const v = e.target.value;
    setF((x) => ({ ...x, [k]: v,
      ...(k === "smtp_host" && /^smtp\.gmail\.com$/i.test(v) && !x.imap_host ? { imap_host: "imap.gmail.com" } : {}) }));
  };
  const save = useMutation({
    mutationFn: () => mailbox ? api.patch<{ mailbox: Mailbox }>(`/mailboxes/${mailbox.id}`, f) : api.post<{ mailbox: Mailbox }>("/mailboxes", f),
    onSuccess: (r) => {
      toast.success(mailbox ? "Mailbox saved." : r.mailbox.role === "replies" ? `${r.mailbox.address} added. Hot leads get answers from it now.` : `${r.mailbox.address} added. Any campaign can use it now.`);
      qc.invalidateQueries({ queryKey: ["campaigns"] });
      qc.invalidateQueries({ queryKey: ["mailboxes"] });
      onSaved?.(r.mailbox);
      onClose();
    },
    onError: toast.error,
  });
  return (
    <Dialog open={open} onClose={onClose} title={mailbox ? `Edit ${mailbox.label}` : "Add a mailbox"} wide
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={save.isPending} onClick={() => save.mutate()}>{mailbox ? "Save mailbox" : "Add mailbox"}</Button></>}>
      <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }} className="space-y-3">
        <fieldset>
          <legend className="mb-1.5 text-[13px] font-medium">What this mailbox does</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {([["cold", "Cold emails", "First emails and follow-ups to new leads. Best on a separate sending domain."],
              ["replies", "Hot leads", "Answers people who reply, sends proposals and payment emails. Never cold emails. Best on your main domain."]] as const).map(([v, t, d]) => (
              <label key={v} className={`cursor-pointer rounded-lg border p-3 text-[13px] ${f.role === v ? "border-pine bg-pine-tint" : "border-line"} focus-within:ring-2 focus-within:ring-pine/20`}>
                <input type="radio" name="mb-role" className="sr-only" checked={f.role === v} onChange={() => setF((x) => ({ ...x, role: v }))} />
                <span className="block font-medium">{t}</span><span className="text-muted">{d}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <Guide className="mb-0" guide={{
          what: "The login details that let AdxLead send from this address and read the replies.",
          steps: [
            "Login: the full email address, on your business domain.",
            "App password: for Google Workspace or Gmail, turn on 2-Step Verification in the Google account, then create an App password and paste it. Other providers: the mailbox password.",
            "SMTP server and port: Gmail smtp.gmail.com and 587; Hostinger smtp.hostinger.com and 465; others are in your email provider's help pages.",
            "IMAP server: Gmail imap.gmail.com, port 993. Leave it empty and we guess it from the SMTP server.",
          ],
          note: "From name is the name people see, for example Asha from Rank Studio. Name in the list is only for you.",
        }} />
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Login (email address)" htmlFor="mb-user"><Input id="mb-user" type="email" autoComplete="off" required value={f.smtp_user} onChange={set("smtp_user")} placeholder="asha@yourbusiness.com" /></Field>
          <Field label="App password" htmlFor="mb-pass" hint={mailbox?.password_set ? "Saved. Leave empty to keep it." : "Encrypted when saved, never shown again."}>
            <PasswordInput id="mb-pass" autoComplete="new-password" value={f.smtp_password} onChange={set("smtp_password")} />
          </Field>
          <Field label="SMTP server" htmlFor="mb-host"><Input id="mb-host" required value={f.smtp_host} onChange={set("smtp_host")} placeholder="smtp.gmail.com" /></Field>
          <Field label="SMTP port" htmlFor="mb-port"><Input id="mb-port" inputMode="numeric" value={f.smtp_port} onChange={set("smtp_port")} placeholder="587" /></Field>
          <Field label="IMAP server (for replies)" htmlFor="mb-imap" hint="Empty: guessed from the SMTP server."><Input id="mb-imap" value={f.imap_host} onChange={set("imap_host")} placeholder="imap.gmail.com" /></Field>
          <Field label="IMAP port" htmlFor="mb-iport"><Input id="mb-iport" inputMode="numeric" value={f.imap_port} onChange={set("imap_port")} placeholder="993" /></Field>
          <Field label="From name" htmlFor="mb-name"><Input id="mb-name" value={f.from_name} onChange={set("from_name")} placeholder="Asha from Rank Studio" /></Field>
          {f.role === "cold" && <Field label="Cold emails per day" htmlFor="mb-limit" hint="New mailboxes start lower and grow during warm-up."><Input id="mb-limit" type="number" min={1} max={500} value={f.daily_limit} onChange={set("daily_limit")} placeholder="40" /></Field>}
          <Field label="Name in the list" htmlFor="mb-label" hint="Optional, e.g. Rank Studio 1"><Input id="mb-label" value={f.label} onChange={set("label")} /></Field>
        </div>
      </form>
    </Dialog>
  );
}
