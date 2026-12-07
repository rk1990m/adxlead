import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";

export const metadata: Metadata = {
  title: { absolute: "Security at AdxLead: how your data is protected" },
  description: "Encrypted keys and passwords, a separate app with no tracking, links on your own domain that never open your dashboard, and data you can delete.",
  alternates: { canonical: "/security" },
};

export default function Security() {
  return (
    <SectionsPage
      title="How your data is kept safe"
      intro={<p>You connect mailboxes, payment accounts and your leads to AdxLead. This is how we look after them.</p>}
      sections={[
        ["Encrypted secrets", <p key="1">Mailbox passwords and API keys are encrypted before they are stored and are never shown again after you save them.</p>],
        ["No tracking in the app", <p key="2">Analytics run only on this public website. The app, where your leads and emails live, has no third-party scripts.</p>],
        ["Your links, your domain", <p key="3">Unsubscribe, report, proposal and payment links open on your own domain, and only those public pages do. Your dashboard is never reachable there.</p>],
        ["Safe by default", <p key="4">Sign-in is rate-limited and locks after repeated failures. Pages are served over HTTPS with strict security headers, and any web address taken from lead data is fetched through a guard that blocks private networks.</p>],
        ["Payments", <p key="5">Payments go through Stripe or Razorpay. Card details never reach AdxLead, and payment webhooks are verified before anything changes.</p>],
        ["Deleting data", <p key="6">You can delete a person everywhere in one step. Only a one-way fingerprint of the address is kept so it is never added back.</p>],
        ["Backups", <p key="7">The database is backed up every night and before every update.</p>],
      ]}
      note="Found a security problem? Write to us through the contact page and we'll reply within two working days."
    />
  );
}
