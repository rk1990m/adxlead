import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";

export const metadata: Metadata = {
  title: "AdxLead for agencies: find clients for several businesses",
  description: "One account for all your clients: a separate business, campaigns, mailboxes and link domain for each, with hot leads shared across your team.",
  alternates: { canonical: "/agencies" },
};

export default function Agencies() {
  return (
    <SectionsPage
      title="Find clients for every business you work for"
      intro={<p>The Agency plan is for teams that run outreach for several businesses: their own and their clients&apos;. Each business is kept apart, from its leads to its unsubscribes.</p>}
      sections={[
        ["A space per client", <p key="a">Each client gets its own business profile, campaigns, leads, mailboxes, link domain, payment method and Mailchimp or Brevo list. One client&apos;s data never shows up in another&apos;s.</p>],
        ["Separate unsubscribes", <p key="b">If someone opts out of one client&apos;s emails, that client stops writing to them. Your other clients are separate businesses and keep their own lists.</p>],
        ["Your team", <p key="c">Give each person a hot leads email. New replies are shared between them, and each lead keeps the person who first answered it.</p>],
        ["Reports under your name", <p key="d">Monthly results for each client, with your agency&apos;s name: emails sent, replies, meetings, proposals and revenue.</p>],
        ["Limits for the whole agency", <p key="e">Up to 10 businesses, 20 campaigns, 10 sending mailboxes and 5,000 new leads contacted a month, shared across your clients as you choose.</p>],
      ]}
      note="AdxLead is in early access. Team members and client reports are being rolled out to Agency accounts during this period."
    />
  );
}
