import type { Metadata } from "next";
import Link from "next/link";
import { ToolPage } from "@/components/site/tool-page";
import { SpamTool } from "@/components/site/tools";

export const metadata: Metadata = {
  title: "Free email spam checker: test your cold email | AdxLead",
  description: "Paste your email to check it for spam trigger words, risky links, capitals, placeholders and a missing opt-out line before you send. Free, no sign-up.",
  alternates: { canonical: "/tools/email-spam-checker" },
};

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
