import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";
import { LEGAL, updatedLine } from "@/components/site/legal";

export const metadata: Metadata = {
  title: "Data processing addendum",
  description: "How AdxLead processes personal data for customers under the UK GDPR, the EU GDPR and other laws: roles, security, sub-processors, transfers, breaches and deletion.",
  alternates: { canonical: "/dpa" },
};

const SUBPROCESSORS: [string, string, string][] = [
  ["Hostinger", "Hosting and storage", "India"],
  ["Anthropic, OpenAI, Google (Gemini), OpenRouter", "AI that writes and sorts emails, as enabled for the service", "United States"],
  ["Google (PageSpeed Insights)", "Website speed checks of public sites", "United States"],
  ["Amazon Web Services (Amazon SES)", "Sending your newsletters, when you use AdxLead Bulk", "India"],
  ["Stripe, Razorpay", "Payments, when you take payments through AdxLead", "United States, India"],
  ["Mailchimp, Brevo", "Only if you connect them, to add contacts to your list", "United States, EU"],
  ["Telegram", "Only if you connect it, to send you your booking notifications", "United Arab Emirates, EU"],
];

export default function Dpa() {
  return (
    <SectionsPage cta={false}
      title="Data processing addendum"
      intro={<p>This addendum is part of the <a href="/terms">terms of service</a> and applies when AdxLead processes personal data on your behalf. It is meant to meet Article 28 of the UK GDPR and the EU GDPR and similar laws. {updatedLine} Need a signed copy? Write to {LEGAL.email}.</p>}
      sections={[
        ["Roles", <p>You are the controller of the personal data in your account: the people you contact, their replies, your team and your clients&apos; data. {LEGAL.company} is your processor. For the shared directory of businesses found through public sources, for the contact signals that protect recipients (delivered, replied, bounced, unsubscribed, reported as spam, asked not to be contacted, declined, showed interest in or became a client for a kind of offer, with the kind of offer and the date), for suggesting to other customers businesses whose interest in a kind of offer ended at least 60 days ago without becoming a client (never saying with whom), for combined statistics that identify no customer, campaign or person, and for account and billing data, AdxLead is a separate controller, as the <a href="/privacy">privacy policy</a> explains. We use the contact signals to stop unwanted email, protect delivery for all customers and make those suggestions, and never disclose your emails, replies, leads or results to another customer.</p>],
        ["What we process", <><p><strong>People:</strong> contacts at businesses you reach, people who reply, your users. <strong>Data:</strong> names, job titles, business email addresses and phone numbers, company details, email content and replies, website facts. No special-category data is needed and you must not upload it.</p>
          <p><strong>Purpose and duration:</strong> to run the service you choose, for as long as your account is open, plus the deletion period below.</p></>],
        ["Our commitments", <ul>
          <li>Process your data only on your documented instructions (your settings and use of the service), unless the law requires otherwise; we&apos;ll tell you if we think an instruction breaks the law</li>
          <li>People with access are bound by confidentiality</li>
          <li>Security measures appropriate to the risk (below)</li>
          <li>Help you answer data subject requests, including deleting a person everywhere in one step</li>
          <li>Help with security, breach notices and impact assessments, as far as the service allows</li>
          <li>Delete or return your data when your account ends</li>
          <li>Give you the information needed to show compliance, and allow reasonable audits once a year with 30 days&apos; notice</li>
        </ul>],
        ["Security", <p>Encryption in transit (HTTPS) and of saved passwords and keys at rest; access limited to people who need it; sign-in rate limits and lockouts; separated app and public website; nightly backups and backups before each update; SSRF protection on every fetch of untrusted addresses; logging of security events.</p>],
        ["Sub-processors", <><p>You authorise these sub-processors. We&apos;ll update this list at least 14 days before adding or replacing one; you may object, and if we can&apos;t resolve it you may cancel and get a refund for the unused prepaid period.</p>
          <table><thead><tr><th>Sub-processor</th><th>What for</th><th>Where</th></tr></thead><tbody>
            {SUBPROCESSORS.map(([n, w, l]) => <tr key={n}><td>{n}</td><td>{w}</td><td>{l}</td></tr>)}
          </tbody></table>
          <p>The email providers you connect (for example Google Workspace, Microsoft 365, Zoho) act for you under your own agreement with them.</p></>],
        ["International transfers", <p>Data is hosted in India. Transfers of personal data from the UK, EU, EEA or Switzerland are made under the European Commission&apos;s Standard Contractual Clauses (module 2 or 3, as applicable), the UK International Data Transfer Addendum, or another lawful mechanism, which are incorporated here by reference.</p>],
        ["Personal data breaches", <p>We&apos;ll notify you without undue delay, and where possible within 48 hours of becoming aware of a breach affecting your data, with the information you need to meet your own 72-hour notice duty.</p>],
        ["Deletion", <p>You can download all of your data at any time (Settings, Your data). If you close the account yourself, it is deleted from the live system at once. If we close it, you can ask for an export for 30 days, then we delete it. Encrypted backups roll off within 30 more days. We keep only what the law requires and the minimum needed to honour opt-outs and erasure requests (a one-way fingerprint of an address).</p>],
        ["Your instructions and responsibilities", <p>You confirm you have a lawful basis for the processing you instruct, that you give the people you contact the information the law requires, and that you will honour their objections and opt-outs.</p>],
      ]}
    />
  );
}
