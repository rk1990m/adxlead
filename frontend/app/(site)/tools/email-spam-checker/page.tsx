import { pageMeta } from "@/components/site/meta";
import Link from "next/link";
import { ToolPage } from "@/components/site/tool-page";
import { SpamTool } from "@/components/site/tools";

export const metadata = pageMeta({
  title: "Email spam checker for cold emails",
  description: "Paste a cold email to find spam words, risky links and formatting that send it to spam, with safe rewrites. A free email spam word checker, no sign-up needed.",
  path: "/tools/email-spam-checker",
});

export default function EmailSpamChecker() {
  return (
    <ToolPage
      slug="email-spam-checker"
      title="Email spam checker"
      intro={<p>Paste a cold email before you send it. We point out the words, links and habits that make spam filters and readers suspicious, and how to fix each one.</p>}
      tool={<SpamTool />}
      sections={[
        ["What it checks", <p key="1">Spam trigger words (pressure, money, too-good-to-be-true promises, pushy calls to action), a subject in capitals or with a fake Re:, prices in the subject, too many exclamation marks or links, shortened links, unfilled placeholders like [First name], generic greetings, length, and whether there's a way to opt out.</p>],
        ["What it can't see", <p key="2">Inboxes decide mostly on who is sending: your domain's SPF, DKIM and DMARC, your sending history, bounce rate and how many people mark you as spam. Clean text helps, but a domain that isn't set up will still land in spam. Check yours with the <Link href="/tools/dmarc-checker">SPF, DKIM and DMARC checker</Link>.</p>],
        ["Writing cold email that lands", <p key="3">Write to one person about one thing you noticed about their business. Keep it short (50 to 125 words), use one link or none, no attachments, and end with a simple question. Send a few a day from a new mailbox and add more slowly.</p>],
        ["Spam words in cold emails", <><p key="w1">There is no secret list of banned words that sends every email to spam. Filters look at many signals together. But some words and habits show up so often in spam that they push a score the wrong way, especially in a cold email from a new domain: &quot;guaranteed&quot;, &quot;risk-free&quot;, &quot;act now&quot;, &quot;100% free&quot;, &quot;no obligation&quot;, lots of exclamation marks, and subject lines in capitals.</p>
          <p>The checker marks these and suggests calmer wording. Most of the time the fix also makes the email better: specific beats loud.</p></>],
        ["Formatting that hurts delivery", <><p key="f1">Cold emails land best when they look like a note from a person: plain text, a few short paragraphs, no images, no attachments and at most one link. Every extra link, tracking pixel or image is another thing a filter checks. Link shorteners are a strong spam signal, because spammers use them to hide where a link goes.</p>
          <p>Keep the first email under about 120 words, ask one simple question, and put your postal address and an unsubscribe line in the signature. Those two lines are expected in commercial email in the US, the UK and the EU.</p></>],
        ["Safe rewrites", <><p key="s1">Instead of &quot;Guaranteed results or your money back!&quot;, write what you actually do: &quot;We fixed the booking page for two clinics in Austin last month.&quot; (only if it&apos;s true). Instead of &quot;Act now, limited offer&quot;, write &quot;Is this worth a short call next week?&quot;. Instead of &quot;FREE AUDIT&quot; in the subject, write &quot;Your booking page on phones&quot;.</p>
          <p>The pattern is the same each time: replace a promise with a fact about them, and replace pressure with a small question.</p></>],
        ["Words aren't the whole story", <p key="d1">A clean email can still land in spam if the domain isn&apos;t set up. Check SPF, DKIM and DMARC with the <Link href="/tools/dmarc-checker">DNS checker</Link> and look for listings with the <Link href="/tools/blacklist-checker">blacklist checker</Link>. AdxLead runs a similar check on every email its <Link href="/outbound-sales-agent">outbound sales agent</Link> writes, and a spammy draft is held instead of sent.</p>],
      ]}
      faq={[
        ["What are spam trigger words?", "Phrases common in spam, such as \"act now\", \"guaranteed\", \"risk-free\" or \"click here\". One alone rarely sends an email to spam, but several together, or with other signals, make it more likely."],
        ["Does this test my email in Gmail or Outlook?", "No. It checks the text against common spam signals. Where an email lands also depends on your domain setup and reputation, which this tool can't see from the text."],
        ["Do I need an unsubscribe link in a cold email?", "A clear way to opt out is required by laws such as CAN-SPAM in the US, and it lowers spam complaints everywhere. A plain line like \"Reply 'no' and I won't write again\" works for one-to-one cold email."],
        ["Do you save the emails I paste?", "No. We check the text and keep only a fingerprint of it for a few minutes so a repeat check is quick."],
      ]}
    />
  );
}
