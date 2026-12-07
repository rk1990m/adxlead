"use client";
import Link from "next/link";
import { PageHeader, Panel } from "@/components/ui";
import { NewsletterPanel } from "@/components/newsletter";

/** Inbound, Bulk email: AdxLead Bulk newsletters, plus the older way (the user's own Mailchimp or Brevo list). */
export default function BulkPage() {
  return (
    <>
      <PageHeader title="Bulk email" description="Newsletters to people who already know you. Cold emails to new leads never go through here." />
      <div className="space-y-5">
        <NewsletterPanel />
        <Panel>
          <h2 className="text-[14px] font-semibold">Already use Mailchimp or Brevo?</h2>
          <p className="mt-1 max-w-[72ch] text-[13px] text-muted">AdxLead can add your clients and people who replied to your own list there instead, and you send from that tool.</p>
          <Link href="/settings?tab=bulk" className="mt-2 inline-block text-[13px] font-medium text-pine hover:underline">Connect Mailchimp or Brevo</Link>
        </Panel>
      </div>
    </>
  );
}
