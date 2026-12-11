"use client";
import { useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { ErrorState, PageHeader, SkeletonRows } from "@/components/ui";
import { IntegrationGroup, type KeyField } from "@/components/integration-group";
import { MailboxesManager } from "@/components/mailboxes-manager";
import { BusinessForm, type BizField } from "@/components/settings-form";

/** All email setup lives here: which mailboxes send cold emails, which one answers hot leads, and the main mailbox's server.
 *  Campaigns only pick from these. */
export default function MailboxesPage() {
  const main = useRef<HTMLDivElement>(null);
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ keys: KeyField[]; business: BizField[] }>("/settings") });
  const email = (q.data?.keys || []).filter((k) => k.group === "Email");
  const limit = (q.data?.business || []).filter((b) => b.path === "sending.daily_limit");
  return (
    <>
      <PageHeader title="Mailboxes" description="Set up your email accounts once. Campaigns use them: cold email mailboxes send the first emails and follow-ups, the hot leads email answers people who reply." />
      <div className="space-y-3">
        <MailboxesManager onEditMain={() => main.current?.scrollIntoView({ behavior: "smooth", block: "start" })} />
        <div ref={main} className="scroll-mt-20 pt-5">
          {q.error ? <ErrorState error={q.error} retry={q.refetch} /> : !q.data ? <SkeletonRows rows={3} />
            : email.length ? <IntegrationGroup group="Email" fields={email} collapsible /> : null}
          {limit.length > 0 && <div className="mt-3"><BusinessForm sticky={false} fields={limit} sections={[{ id: "mailboxes:daily-limit", title: "Daily email limit",
            paths: ["sending.daily_limit"], guide: {
              what: "The most cold emails one mailbox sends in a day once it is warmed up.",
              steps: ["Type a number, for example 40.", "Press Save changes."],
              note: "A mailbox's own limit (Edit on the mailbox) wins over this one. New mailboxes start lower and grow during warm-up. Sending too many from one mailbox can land emails in spam.",
            } }]} /></div>}
        </div>
      </div>
    </>
  );
}
