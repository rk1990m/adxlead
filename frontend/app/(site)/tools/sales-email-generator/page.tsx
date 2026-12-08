import Link from "next/link";
import { EmailGenerator } from "@/components/site/email-generator";
import { pageMeta } from "@/components/site/meta";
import { ToolPage } from "@/components/site/tool-page";

export const metadata = pageMeta({
  title: "Free cold email and inbound reply generator",
  description: "Free B2B sales email generator: a spam-safe first cold email, a reply to an inbound lead and a proposal outline from what you sell. No sign-up, runs in your browser.",
  path: "/tools/sales-email-generator",
});

export default function GeneratorPage() {
  return (
    <ToolPage
      slug="sales-email-generator"
      title="Sales email and inbound reply generator"
      intro={<p>Type what you sell and who buys it. You get a short first cold email, a first reply to an inbound lead and a proposal outline, written to stay out of spam folders. It runs in your browser and only uses what you type, so it never invents facts about anyone.</p>}
      tool={<EmailGenerator />}
      cta={{ title: "Let AdxLead write these for each real company", text: "The outbound agent fills every email from what it finds on the company's website or job post; the inbound agent answers your form leads within minutes." }}
      sections={[
        ["What it writes", <>
          <p><strong>A first cold email</strong> in the order that works for B2B: a specific opener (from the reason you typed), the one thing you do, and one small question. It ends with a signature, your postal address and a one-line way to opt out, which commercial email needs in many countries.</p>
          <p><strong>A first reply to an inbound lead</strong> that thanks them, shows you read what they asked, and asks the one question that moves toward a price.</p>
          <p><strong>A proposal outline</strong> with the item, an optional discount line and the total, and a note on the payment link.</p>
        </>],
        ["Why the emails are so short", <>
          <p>Short, plain emails land in the inbox more often and get more replies. Long emails, many links, images and pushy phrases all push a cold email toward spam. The generator keeps to one idea and one question on purpose.</p>
          <p>Before you send your own version, paste it into the free <Link href="/tools/email-spam-checker">email spam checker</Link> to catch risky words and formatting.</p>
        </>],
        ["Make it specific before you send", <>
          <p>The weakest part of any template is the opener. Replace the placeholders with something true about the company you are writing to: the role they are hiring for, the problem you saw on their website, the news they announced. If you can&apos;t find a real reason to write, that company probably isn&apos;t the right lead yet.</p>
          <p>Need more examples? Browse the <Link href="/templates">template library</Link> for cold emails, inbound replies, proposal follow-ups and objection handlers.</p>
        </>],
        ["Follow up, then stop", <p>Most replies come after the first email. Send three short follow-ups that each add something new, then stop. Our <Link href="/blog/cold-email-follow-up">cold email follow-up guide</Link> covers the timing.</p>],
      ]}
      faq={[
        ["Is the generator free?", "Yes, with no sign-up. It runs in your browser and nothing you type is sent or saved."],
        ["Does it use AI?", "No. It fills proven email patterns with what you type, so it can't make up facts about a company."],
        ["Can I use these emails for cold outreach?", "Yes, after you replace the placeholders with true details and add your postal address. Check the rules for the countries you email."],
        ["How is this different from AdxLead?", "AdxLead finds the companies, works out a real reason to write to each one, writes and sends from your mailbox, follows up and answers inbound leads. The generator only drafts from what you type."],
      ]}
    />
  );
}
