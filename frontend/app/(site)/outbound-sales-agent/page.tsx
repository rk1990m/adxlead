import Link from "next/link";
import { LandingPage } from "@/components/site/landing";
import { pageMeta } from "@/components/site/meta";

export const metadata = pageMeta({
  title: "AI outbound sales agent for B2B cold email",
  description: "AdxLead's AI outbound sales agent finds B2B leads on Google Maps and job boards, finds real emails, writes cold emails from your mailbox and follows up.",
  path: "/outbound-sales-agent",
});

const FAQ: [string, string][] = [
  ["What does an AI outbound sales agent do?", "It does the prospecting work of a sales development rep: finds companies that fit your buyer, checks each one for a sign of need, finds a person to write to, writes and sends a personal first email and follow-ups, and sorts the replies. AdxLead also sends the proposal and payment link at the end."],
  ["Where does AdxLead find leads?", "Google Maps by business type and city, job boards by role and country, hiring threads, funding news, and any list you import. Every company is saved once, so the same business is never found twice."],
  ["Does it guess email addresses?", "No. It only uses addresses published on the company's own website, its Google Maps listing or a job post, and checks the domain can receive mail before anything is sent."],
  ["Which mailbox sends the emails?", "Your own. Connect Google Workspace, Zoho or any SMTP mailbox. Emails go one at a time in each lead's morning on weekdays, inside each mailbox's daily limit."],
  ["How many follow-ups does it send?", "A first email and up to three follow-ups, then a gentle nurture email later. Any reply stops the sequence for that person."],
  ["Can I approve emails before they go?", "Yes, and new campaigns start that way. Every email waits for you to approve, edit or skip it until you turn on autopilot."],
];

export default function OutboundAgent() {
  return (
    <LandingPage
      title="AI outbound sales agent: B2B lead finder and cold email software in one"
      crumbs={[["Outbound sales agent", "/outbound-sales-agent"]]}
      intro={<p>AdxLead&apos;s outbound agent finds businesses that need what you sell, checks each one, finds a real person to write to, and sends a short, specific email from your own mailbox. It follows up, sorts replies and ends with a proposal and a payment link.</p>}
      faq={FAQ}
      sections={[
        { h2: "From a search to a paid deal, in one tool", body: <>
          <p>Outbound usually means four tools and a spreadsheet: a contact database, an email sender, a CRM and something to take payment. AdxLead replaces the handovers with one pipeline. A lead moves from <em>found</em> to <em>checked</em>, <em>emailed</em>, <em>replied</em>, <em>meeting booked</em>, <em>proposal sent</em> and <em>won</em>, and you can see and change every step.</p>
          <p>You describe your buyer once, in plain words or from your website. AdxLead drafts a playbook for the campaign: who to look for, what signs of need to check, what the first email should say. You correct it, and the agent gets to work.</p>
        </> },
        { h2: "Find B2B leads with a real reason to talk", body: <>
          <p>A list of companies is not a pipeline. The outbound agent looks for a sign that a business needs you now:</p>
          <ul className="list-disc space-y-2 pl-5">
            <li><strong>Google Maps:</strong> businesses by type and city, for local services, clinics, law firms, restaurants and more.</li>
            <li><strong>Job boards:</strong> companies hiring for the role you replace or support, for example React developers or office admins.</li>
            <li><strong>Hiring threads and funding news:</strong> teams that just raised money or are growing fast.</li>
            <li><strong>Your own list:</strong> import a CSV and the agent checks and writes to those companies too.</li>
          </ul>
          <p>Each pair of keyword and city is searched once and remembered, so the same business is never found, checked or emailed twice.</p>
        </> },
        { h2: "Find business emails from the company's own website", body: <>
          <p>AdxLead opens each company&apos;s website and reads the team, about and contact pages first. Named people and senior roles are ranked above shared inboxes like info@. It only uses addresses that are published on the company&apos;s own site, its Maps listing or a job post, and it checks the domain can receive email before writing.</p>
          <p>It never guesses an address from a pattern, and it never buys stale lists. That keeps bounces low and your domain safe. If someone at a company has opted out before, their address is never written to again.</p>
        </> },
        { h2: "Cold emails that name something real", body: <>
          <p>Every first email is built on what the agent found: the role a company is hiring for, the booking form that doesn&apos;t work on a phone, the missing page titles. A short report the lead can open is linked where it helps. Then a second AI checks every email for invented numbers, foreign links, spam words and your banned phrases. Weak drafts are rewritten or held for you.</p>
          <p>If you prefer your own words, approve up to five email formats per step with placeholders like the person&apos;s first name, company and city, and the agent uses those instead.</p>
        </> },
        { h2: "Automated cold email follow-up that stops at the right time", body: <>
          <p>Each lead gets a first email and up to three follow-ups, then a gentle nurture later. Emails go one at a time from your mailboxes, in the lead&apos;s own morning on weekdays, with a pause between sends. New mailboxes warm up slowly, SPF, DKIM and DMARC are checked every day, and a mailbox pauses itself if too many emails bounce.</p>
          <p>Any reply stops the sequence. Replies are sorted as interested, question, later, not interested or unsubscribe, and the answer goes from your hot leads email in the same thread. Read our guide to <Link href="/blog/cold-email-follow-up">cold email follow-up</Link> for the reasoning behind the timing.</p>
        </> },
        { h2: "A cold email tool with payment links built in", body: <>
          <p>When a lead says yes, the agent doesn&apos;t stop at the meeting. It builds a proposal from your price list, with every discount shown, adds a Stripe or Razorpay payment link, and follows up until it&apos;s paid. You press Send on every proposal. When the payment arrives, the deal is marked won. See <Link href="/proposal-and-payments">proposals and payments</Link>.</p>
        </> },
        { h2: "You stay in control", body: <>
          <p>New campaigns start in approval mode, so nothing goes out until you approve it. Contracts, NDAs, refunds, custom prices and complaints always come to you. Every cold email carries your postal address and an unsubscribe link, and an unsubscribe stops every campaign for that person. Before you send, check your domain with our free <Link href="/tools/dmarc-checker">SPF, DKIM and DMARC checker</Link>.</p>
        </> },
      ]}
    />
  );
}
