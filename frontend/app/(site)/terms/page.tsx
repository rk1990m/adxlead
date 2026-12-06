import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";
import { LEGAL, updatedLine } from "@/components/site/legal";

export const metadata: Metadata = {
  title: "Terms of service",
  description: "The terms for using AdxLead: business use only, your responsibility for outreach, misuse means suspension without refund, third-party services, billing and liability.",
  alternates: { canonical: "/terms" },
};

export default function Terms() {
  return (
    <SectionsPage cta={false}
      title="Terms of service"
      intro={<p>These terms are an agreement between you and {LEGAL.company} (&quot;AdxLead&quot;, &quot;we&quot;) when you sign up for or use AdxLead. By creating an account you confirm you have read and accept them, together with the <a href="/acceptable-use">acceptable use policy</a>, <a href="/privacy">privacy policy</a>, <a href="/refunds">refund policy</a>, <a href="/trial">trial policy</a> and, where we process personal data for you, the <a href="/dpa">data processing addendum</a>. {updatedLine}</p>}
      sections={[
        ["1. Who can use AdxLead", <><p>AdxLead is for businesses only. You must be at least 18, able to make a binding contract, and using AdxLead for your business, not as a consumer. If you sign up for a company, you confirm you are allowed to accept these terms for it.</p>
          <p>We may refuse any sign-up. During the beta, a new account can send emails only after we approve it.</p></>],
        ["2. What AdxLead does", <p>AdxLead finds business leads from public sources, checks their websites, writes emails, sends them from mailboxes you connect, sorts replies and helps you send proposals and payment links. You decide what it sends and when; new campaigns start in approval mode.</p>],
        ["3. Your account", <><p>Give true details and keep them up to date. Keep your password and sign-in safe and tell us at once if you think someone else has used your account. You are responsible for everything done through your account, by you, your team or anyone you let in.</p>
          <p>One person or business may hold one free trial. Creating extra accounts to get more trials, more leads or to get round a suspension is not allowed.</p></>],
        ["4. Your outreach is your responsibility", <><p>You are the sender of every email that goes out from your mailboxes, and you are responsible for its content and for following the laws that apply to you and the people you write to. These include, where they apply, the US CAN-SPAM Act, the UK GDPR and Privacy and Electronic Communications Regulations (PECR), the EU GDPR and ePrivacy rules, Canada&apos;s Anti-Spam Legislation (CASL), Australia&apos;s Spam Act and India&apos;s Digital Personal Data Protection Act.</p>
          <p>For the personal data of the people you contact, you are the controller and AdxLead processes it for you. You must have a lawful basis to contact them and must answer their requests. The facts, prices, offers and claims you give AdxLead must be true.</p>
          <p>AdxLead adds an unsubscribe link and your postal address to every cold email and stops emailing anyone who opts out. You must not remove, hide or work around these protections.</p></>],
        ["5. Misuse: suspension, no refund and a ban", <><p>Misuse includes any breach of the <a href="/acceptable-use">acceptable use policy</a>, for example sending spam or bulk email from cold mailboxes, using bought or scraped personal email lists, misleading or deceptive emails, illegal or harmful offers, emailing people who opted out, harming other customers&apos; email delivery, attacking or overloading the service, or creating accounts to get round limits or a suspension.</p>
          <p><strong>If we find misuse, we may, at once and without notice: pause sending, suspend or close your account, delete campaigns, and refuse any future account from you, your business, your domains or your payment details. Fees already paid are not refunded, including for the current period and any trial.</strong> Where the law requires, we may report illegal activity and keep the records needed for that.</p>
          <p>We may also pause an account automatically when its bounce, complaint or unsubscribe rates suggest harm, while we look into it.</p></>],
        ["6. Third-party services", <><p>AdxLead connects to services run by other companies: your email providers (such as Google Workspace, Microsoft 365 and Zoho), Mailchimp and Brevo for newsletters, Stripe and Razorpay for payments, AI providers, and the public sources leads come from. Their own terms apply to your use of them.</p>
          <p><strong>We are not responsible for what those services do, including if they suspend, limit or close your account, block a mailbox or domain, change their prices or features, or stop working.</strong> Connecting Mailchimp or Brevo is your choice: you are responsible for keeping your lists and campaigns within their rules. AdxLead only adds contacts who replied to you or paid you, but what you send to them through those services is up to you.</p></>],
        ["7. Plans, payment and taxes", <><p>Paid plans are billed in advance each month through Stripe (US dollars) or Razorpay (Indian rupees) and renew until cancelled. Prices and limits are on the <a href="/pricing">pricing page</a>. Taxes such as GST or VAT are added where they apply.</p>
          <p>If a payment fails we may pause the account until it is paid. We may change prices with at least 30 days&apos; notice by email; the new price applies from your next billing date. Refunds are covered by the <a href="/refunds">refund policy</a>; a chargeback for a fee you owe may lead to suspension.</p></>],
        ["8. Limits and fair use", <p>Each plan has limits on new leads contacted, campaigns, mailboxes and businesses. Mailboxes also have daily sending caps and warm-up to protect delivery. We may set further reasonable limits to protect the service and other customers.</p>],
        ["9. Your data and ours", <><p>Leads, emails, settings and content in your account are yours. You give us the rights we need to run the service for you. When we process personal data for you, the <a href="/dpa">data processing addendum</a> applies.</p>
          <p>AdxLead also keeps a shared directory of businesses found through public sources, and learns from sending (for example which addresses bounce) to protect every customer&apos;s delivery. The <a href="/privacy">privacy policy</a> explains this.</p>
          <p>The software, design, text and brand are ours. Don&apos;t copy, resell, reverse-engineer or scrape AdxLead, or use it to build a competing product.</p></>],
        ["10. Beta and changes to the service", <p>Parts of AdxLead are in beta and may change or stop. We may add, change or remove features. If we remove something important to a paid plan, we&apos;ll tell you and you may cancel.</p>],
        ["11. Ending your account", <p>You can cancel at any time from your account; it stays active until the end of the paid period. We may close an account with 30 days&apos; notice for any reason, and refund the unused part of a prepaid period, except where we close it for misuse. You can also close the account yourself (Settings, Your data): download your data first, because closing deletes it at once. If we close your account, you can ask for an export for 30 days; then it is deleted, except what we must keep by law and the records in section 5.</p>],
        ["12. No guarantees", <p>AdxLead is provided &quot;as is&quot;. We work to keep it running and backed up, but we don&apos;t promise it will never be interrupted or error-free. We don&apos;t guarantee replies, meetings, sales, delivery to the inbox or the accuracy of data from public sources.</p>],
        ["13. Liability", <p>To the extent the law allows, we are not liable for indirect or consequential loss, lost profits or business, lost data, or how recipients respond to your emails, and our total liability for any claim is limited to the fees you paid us in the three months before the claim. Nothing in these terms limits liability that cannot be limited by law.</p>],
        ["14. Your promise to us", <p>You will cover our reasonable costs and losses from claims by others arising from your emails, your data, your breach of these terms or the law, or your use of third-party services through AdxLead.</p>],
        ["15. Law and disputes", <p>These terms are governed by the laws of {LEGAL.governingLaw}, and the courts of {LEGAL.courts} have jurisdiction, unless the law where you are says otherwise. Before going to court, write to us and we&apos;ll try to resolve the issue within 30 days.</p>],
        ["16. Changes to these terms", <p>If we change these terms in a way that matters, we&apos;ll email you at least 14 days before the change applies. If you keep using AdxLead after that, the new terms apply; if you don&apos;t agree, you can cancel.</p>],
        ["17. Contact", <p>{LEGAL.company}, {LEGAL.address}. Email: {LEGAL.email}.</p>],
      ]}
    />
  );
}
