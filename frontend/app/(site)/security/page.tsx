import Link from "next/link";
import { pageMeta } from "@/components/site/meta";
import { SectionsPage } from "@/components/site/simple";

export const metadata = pageMeta({
  title: "Trust center: security, privacy and compliance at AdxLead",
  description: "How AdxLead protects your mailboxes, payment keys and leads: encryption, mailbox access, a database per account, no data resale, opt-outs, GDPR and CAN-SPAM.",
  path: "/security", absolute: true,
});

export default function Security() {
  return (
    <SectionsPage
      title="Trust center: how your data is kept safe"
      intro={<p>You connect mailboxes, payment accounts and your leads to AdxLead. This page explains what we can access, how it&apos;s protected, and what we never do with it.</p>}
      sections={[
        ["Mailbox access", <><p key="m1">AdxLead signs in to your mailbox with an app password you create for it (SMTP to send, IMAP to read replies), never your main account password. You can revoke the app password at any time in your email provider. We read replies to the emails AdxLead sent and leads in an inbox you point at a campaign; attachments are only listed and checked, never opened or saved.</p></>],
        ["Encrypted secrets", <p key="1">Mailbox passwords, payment keys and API tokens are encrypted before they are stored and are never shown again after you save them. Payment keys are only ever used to call Stripe or Razorpay.</p>],
        ["Your account, your own database", <p key="a1">Each customer account has its own database file. Your campaigns, leads, emails, replies and results are never shown to another account.</p>],
        ["We never sell your data", <p key="s1">We don&apos;t sell or rent your data or your leads to anyone. Companies that any search finds are kept once in a shared directory so the same business isn&apos;t scraped twice, and what recipients tell us (an unsubscribe, a spam complaint) protects them from every account. Our <a href="/privacy">privacy policy</a> and <Link href="/terms">terms</Link> explain exactly what is shared and what never is.</p>],
        ["Opt-outs and the law", <><p key="o1">Every cold email carries your postal address and an unsubscribe link, with one-click unsubscribe for Gmail and Yahoo. An unsubscribe stops every campaign in your account for that person. These are the basics laws like the US CAN-SPAM Act and the UK and EU rules expect; check what applies in the countries you email.</p>
          <p>For GDPR, we offer a <Link href="/dpa">data processing addendum</Link>, and you can delete a person everywhere in one step. Only a one-way fingerprint of the address is kept so it is never added back.</p></>],
        ["No tracking in the app", <p key="2">Analytics run only on this public website, after consent where the law requires it. The app, where your leads and emails live, has no third-party scripts. The free tools don&apos;t store what you check.</p>],
        ["Your links, your domain", <p key="3">Unsubscribe, report, proposal and payment links open on your own domain, and only those public pages do. Your dashboard is never reachable there.</p>],
        ["Safe by default", <p key="4">Sign-in is rate-limited and locks after repeated failures; the platform owner&apos;s sign-in uses two-step codes. Pages are served over HTTPS with strict security headers. Any web address taken from lead data is fetched through a guard that blocks private networks. Uploaded files are checked before they are read.</p>],
        ["Misuse controls", <p key="u1">Cold emails about prohibited topics are held even after approval, and accounts whose bounces or unsubscribes climb too high are paused automatically. That protects every customer&apos;s sending reputation.</p>],
        ["Payments", <p key="5">Payments go through Stripe or Razorpay. Card details never reach AdxLead, and payment webhooks are verified before anything changes.</p>],
        ["Backups", <p key="7">The database is backed up every night and before every update.</p>],
      ]}
      note="Found a security problem? Write to us through the contact page and we'll reply within two working days."
    />
  );
}
