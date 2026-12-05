"use client";
import { useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { ErrorState, PageHeader, SkeletonRows } from "@/components/ui";
import { IntegrationGroup, type KeyField } from "@/components/integration-group";
import { MailboxesManager } from "@/components/mailboxes-manager";

/** All email setup lives here: which mailboxes send cold emails, which one answers hot leads, and the main mailbox's server.
 *  Campaigns only pick from these. */
export default function MailboxesPage() {
  const main = useRef<HTMLDivElement>(null);
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ keys: KeyField[] }>("/settings") });
  const email = (q.data?.keys || []).filter((k) => k.group === "Email");
  return (
    <>
      <PageHeader title="Mailboxes" description="Set up your email accounts once. Campaigns use them: cold email mailboxes send the first emails and follow-ups, the hot leads email answers people who reply." />
      <div className="space-y-8">
        <MailboxesManager onEditMain={() => main.current?.scrollIntoView({ behavior: "smooth", block: "start" })} />
        <div ref={main} className="scroll-mt-20">
          {q.error ? <ErrorState error={q.error} retry={q.refetch} /> : !q.data ? <SkeletonRows rows={3} />
            : email.length ? <IntegrationGroup group="Email" fields={email} /> : null}
        </div>
      </div>
    </>
  );
}
