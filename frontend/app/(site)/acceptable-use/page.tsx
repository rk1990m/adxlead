import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";
import { LEGAL, updatedLine } from "@/components/site/legal";

export const metadata: Metadata = {
  title: "Acceptable use policy",
  description: "AdxLead is for honest, one-to-one business outreach. What you may send, what is never allowed, what we watch, and why misuse means a ban without refund.",
  alternates: { canonical: "/acceptable-use" },
};

export default function AcceptableUse() {
  return (
    <SectionsPage cta={false}
      title="Acceptable use policy"
      intro={<p>AdxLead is for honest, one-to-one business outreach. These rules protect the people you write to and every customer&apos;s email delivery. They are part of the <a href="/terms">terms of service</a>. {updatedLine}</p>}
      sections={[
        ["Allowed", <ul key="1">
          <li>Writing to businesses about a product or service that is relevant to them</li>
          <li>Using business contact details the company published itself (its website, Google Maps listing, job posts)</li>
          <li>A few follow-ups, stopping as soon as someone says no or asks you to stop</li>
          <li>Newsletters through AdxLead Bulk or your own Mailchimp or Brevo, only to people who agreed to receive them (your clients, people who replied to you or contacted you first). Never to bought, rented or scraped lists. AdxLead Bulk pauses an account when bounces reach 3% or spam reports 0.1%</li>
        </ul>],
        ["Never allowed", <ul key="2">
          <li>Spam: bulk or mass marketing from cold mailboxes, or sending more than the plan and warm-up limits allow by any workaround</li>
          <li>Bought, rented, shared or scraped lists, and personal (non-business) addresses of private individuals</li>
          <li>Deceptive emails: false names or companies, misleading subjects, fake &quot;Re:&quot; or &quot;Fwd:&quot;, fake invoices, fake urgency, or pretending to know someone</li>
          <li>Emailing anyone who unsubscribed or asked you to stop, by any route</li>
          <li>Removing, hiding or breaking the unsubscribe link or postal address</li>
          <li>Phishing, malware, links that hide where they go, or collecting passwords or payment details</li>
          <li>Scams, get-rich-quick or crypto offers, adult content, gambling, weapons, drugs, debt collection, unlicensed financial, legal or medical services, or anything illegal where you or the recipient are</li>
          <li>Harassment, hate, threats, or content about children</li>
          <li>Several accounts to get more trials, leads or sending, or to get round a suspension</li>
          <li>Probing, scanning, overloading or attacking AdxLead, its free tools or other customers, or using it to scrape for resale</li>
          <li>Reselling AdxLead or sharing an account outside your team, unless you are on the Agency plan and work for your own clients</li>
        </ul>],
        ["What we watch", <><p>Bounce rates, unsubscribes, spam complaints, reply sentiment, sending volume, sign-up patterns and the content of emails. Mailboxes pause on their own when bounces are high, and accounts may pause automatically while we review unusual activity.</p>
          <p>We may read emails and campaigns in an account when we have a reason to check this policy is followed.</p></>],
        ["If the rules are broken", <><p><strong>We may at once and without notice pause sending, suspend or close the account, and refuse any future account from the same person, business, domain or payment details. Fees already paid, including the current period, are not refunded.</strong></p>
          <p>Where the law requires, we may report illegal activity to the authorities or to the email providers concerned.</p></>],
        ["Your email providers' rules", <p>Google, Microsoft, Zoho, Mailchimp, Brevo and other providers have their own rules. If they limit or close your account, that is between you and them; see section 6 of the <a href="/terms">terms</a>.</p>],
        ["Report abuse", <p>Got an email sent through AdxLead that breaks these rules? Use its unsubscribe link, and forward it to {LEGAL.email}. We look at every report.</p>],
      ]}
    />
  );
}
