import { pageMeta } from "@/components/site/meta";
import Link from "next/link";
import { ToolPage } from "@/components/site/tool-page";
import { DnsTool } from "@/components/site/tools";

export const metadata = pageMeta({
  title: "Free SPF, DKIM and DMARC record checker",
  description: "Free SPF record checker, DKIM lookup and DMARC record checker in one. See what's missing and copy the exact DNS record to add. No sign-up, nothing stored.",
  path: "/tools/dmarc-checker",
});

export default function DmarcChecker() {
  return (
    <ToolPage
      slug="dmarc-checker"
      title="SPF, DKIM and DMARC record checker"
      intro={<p>An SPF record checker, DKIM record lookup and DMARC record checker in one. Type your domain to see whether inboxes will trust email from it; if a record is missing, you get the exact one to add.</p>}
      tool={<DnsTool />}
      sections={[
        ["What is SPF?", <p key="1">SPF is a TXT record that lists the servers allowed to send email for your domain. Without it, Gmail and Outlook can't tell your email from someone pretending to be you. A domain can have only one SPF record; two cancel each other out.</p>],
        ["What is DKIM?", <><p key="2">DKIM adds a signature to every email you send, and a public key in your DNS lets inboxes check it. Your email provider creates the key; you turn it on in their admin and paste the record into your DNS.</p>
          <p>Each provider uses its own name for the key, called a selector. We try the common ones. If yours uses another, type it in the selector box (you'll find it in your provider's DKIM settings).</p></>],
        ["What is DMARC?", <p key="3">DMARC tells inboxes what to do when an email fails SPF and DKIM, and where to send reports. Gmail and Yahoo require it from anyone sending email in volume. Start with <code>p=none</code>: it only watches and blocks nothing. Once reports look clean, move to <code>p=quarantine</code>.</p>],
        ["Why MX matters", <p key="4">MX records say where email for your domain is delivered. Without them, replies to your emails bounce, and some inboxes treat a domain that can't receive email as suspicious.</p>],
        ["Google Postmaster Tools", <><p key="6">Google Postmaster Tools is Google's free dashboard for people who send email to Gmail. Its Compliance status dashboard shows, requirement by requirement, whether your domain meets Gmail's sender rules: SPF, DKIM, DMARC, alignment, encryption, spam rate and unsubscribe handling. The old Domain and IP Reputation charts have been retired.</p>
          <p>Keep the spam rate below 0.3% (Google's limit); under 0.1% is safer. Charts only fill in once you send a fair amount of email to Gmail each day, so a new or small sender may see no data at first.</p>
          <p>To set it up, sign in at postmaster.google.com, add your domain and add the TXT record Google gives you to your DNS. Full walkthrough: <Link href="/blog/google-postmaster-tools">Google Postmaster Tools in 2026</Link>.</p></>],
        ["Before cold email", <p key="5">Set all three up on the domain you send from and wait a day before sending. Many teams send cold email from a second domain (for example getyourbusiness.com) so their main domain stays safe. Our guide walks through it: <Link href="/help/spf-dkim-dmarc">Set up SPF, DKIM and DMARC</Link>.</p>],
        ["How to read the results", <><p key="r1">Each record gets a plain verdict. <strong>Pass</strong> means the record exists and looks right. <strong>Warning</strong> means it exists but something weakens it, for example an SPF record that ends in <code>+all</code> (anyone may send as you), more than ten DNS lookups, or a DMARC policy with no report address. <strong>Missing</strong> means inboxes can&apos;t find it at all.</p>
          <p>When something is missing or wrong, the checker writes the record you need, ready to copy into your DNS. Paste it at your domain provider (GoDaddy, Namecheap, Cloudflare, Hostinger and so on), wait a few minutes, and check again.</p></>],
        ["Common SPF mistakes", <><p key="s1">The most common mistake is two SPF records. A domain may have only one TXT record starting with <code>v=spf1</code>; when there are two, inboxes treat SPF as broken. If you add a new email service, add its <code>include:</code> to the existing record instead of creating another.</p>
          <p>The second is too many lookups. Each <code>include:</code> can pull in more lookups, and SPF stops working after ten. Remove services you no longer use. The third is ending with <code>+all</code>, which allows every server in the world to send as you. Use <code>~all</code> while you set things up, and <code>-all</code> once you are sure the list is complete.</p></>],
        ["DMARC policies explained: none, quarantine, reject", <><p key="d1"><code>p=none</code> only watches: emails that fail are delivered as usual, and you receive reports showing who sends mail using your domain. <code>p=quarantine</code> asks inboxes to put failing emails in spam. <code>p=reject</code> asks them to refuse failing emails completely.</p>
          <p>Move one step at a time. Start at <code>none</code> with a report address (<code>rua=mailto:...</code>), read the reports for two to four weeks, make sure every service you send from passes, then move to <code>quarantine</code>, and later to <code>reject</code> if you want the strongest protection against people pretending to be you.</p></>],
        ["Set up DNS once, then let AdxLead watch it", <p key="w1">AdxLead checks SPF, DKIM, DMARC and MX on every connected mailbox&apos;s domain each day. If SPF or DMARC fails, that mailbox is held to a low daily limit until it&apos;s fixed, so a broken record never hurts a whole campaign. See how the <Link href="/outbound-sales-agent">outbound sales agent</Link> sends safely, or read <Link href="/blog/what-is-dmarc">what DMARC is, in plain words</Link>.</p>],
      ]}
      faq={[
        ["How long do DNS changes take?", "Usually a few minutes, sometimes up to a few hours. If a record you just added doesn't show, check again later."],
        ["The checker says DKIM is not found, but I turned it on. Why?", "Your provider probably uses a selector we don't guess. Find the selector in your provider's DKIM settings and type it in the selector box."],
        ["Is p=none enough?", "It's the right place to start and meets the Gmail and Yahoo requirement. It doesn't block anything, so move to p=quarantine once your reports show only your own servers."],
        ["What is Google Postmaster Tools used for?", "It shows whether your domain meets Gmail's sender rules (SPF, DKIM, DMARC, spam rate, unsubscribe) and how many Gmail users report your email as spam. It's free and only needs a TXT record to verify your domain."],
        ["How do I check my SPF record?", "Type your domain above. The checker reads your SPF record, tells you if it's missing, duplicated or too open (+all), and gives you a corrected record."],
        ["Do you save the domains I check?", "No. Results are kept in memory for a few minutes so a repeat check is quick, then they're gone."],
      ]}
    />
  );
}
