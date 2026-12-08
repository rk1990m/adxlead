import Link from "next/link";
import { LandingPage } from "@/components/site/landing";
import { pageMeta } from "@/components/site/meta";

export const metadata = pageMeta({
  title: "AI sales agent for agencies and their clients",
  description: "Run outbound and inbound sales for your agency and up to 10 client businesses: separate campaigns, mailboxes, price lists and payment links for each one.",
  path: "/agencies",
});

const FAQ: [string, string][] = [
  ["How many clients can one Agency account run?", "Up to 10 businesses, 20 campaigns, 5 sending mailboxes per business (up to 50), 10 team members, 5,000 qualified outbound leads emailed and 10,000 genuine inbound leads a month, shared across your clients as you choose (about 500 and 1,000 each across 10 clients)."],
  ["Can each client use its own payment account?", "Yes. Payment is set per campaign: each client's campaign can use its own Stripe or Razorpay keys, a payment link, bank transfer or no payments at all."],
  ["Do clients get their own mailboxes?", "Each campaign picks the mailboxes it sends from, so a client's cold emails go only from the mailboxes you choose for that client. A lead always keeps the mailbox that first wrote to it."],
  ["If someone unsubscribes from one client, are other clients affected?", "Yes. An opt-out stops every campaign in your account for that address, which is the safe default for an agency sending from one account. Plan your accounts with that in mind."],
  ["Can my team share the replies?", "Yes. Give each person a hot leads email. New interested leads are shared between them, and each lead stays with the person who first answered it."],
  ["Is there a white-label client portal?", "Not today. You run every client's campaigns from your own AdxLead account and share results with them yourself."],
  ["Do I need my own AI keys?", "No. AI is included in every plan, so there is nothing extra to pay per client."],
];

export default function Agencies() {
  return (
    <LandingPage
      title="An AI sales agent for agencies and every client you sell for"
      crumbs={[["For agencies", "/agencies"]]}
      intro={<p>The Agency plan is for teams that run sales for several businesses: their own and their clients&apos;. Each business gets its own playbook, campaigns, mailboxes, price list and payment link, and the outbound and inbound agents work for all of them from one account.</p>}
      faq={FAQ}
      cta={{ title: "Start with your own agency", text: "Run a campaign for your own agency first. When it works, add your clients one by one." }}
      sections={[
        { h2: "Why agencies outgrow a stack of separate tools", body: <>
          <p>Most agencies that sell by email run the same pile of subscriptions: one tool to find contacts, one to send cold email, a CRM to keep track, a booking tool, and a payment provider at the end. Each one is fine. Together, they mean copying leads from one place to another, losing replies between tools, and writing every proposal by hand.</p>
          <p>It gets worse when you do this for clients. Every new client means another workspace in each tool, another login, and another week before the first email goes out. The work that pays, conversations with buyers, gets squeezed by the work that doesn&apos;t.</p>
          <p>AdxLead puts the whole path in one place: find the buyer, check their website or job post, find a real email address, write to them from the right mailbox, answer the people who reply or fill in a form, and send a proposal with a payment link. One account holds it for your agency and your clients.</p>
        </> },
        { h2: "A separate business profile for each client", body: <>
          <p>Each client starts as a business profile: what they sell, who buys it, their website and the facts the AI may use when it writes. AdxLead reads the client&apos;s website and drafts the profile for you, and you correct anything that&apos;s wrong. The profile is filled in once and reused by every campaign you run for that client.</p>
          <p>From the profile, each campaign gets its own playbook: the kind of buyer to look for, the signs of need to check on their website or job posts, and the angle of the first email. A web design client looks for slow, broken sites on Google Maps. An IT staffing client looks for companies hiring developers on job boards. Both can run side by side in the same account.</p>
        </> },
        { h2: "Mailboxes, price lists and payment links per client", body: <>
          <p>Mailboxes are added once on the Mailboxes page, then each campaign picks the ones it sends from. A client&apos;s cold emails go only from the sending domains you set up for that client, and a lead always keeps the mailbox that first wrote to it, so the thread never jumps between addresses.</p>
          <p>Each campaign also has its own price list and payment method. One client can take Stripe in dollars, another Razorpay in rupees, a third a bank transfer. Proposals are built from that client&apos;s own prices, with every discount shown, and the payment link goes to that client&apos;s account, not yours.</p>
          <p>Replies, proposals and payment emails go from a hot leads email: a real person&apos;s address on the client&apos;s main domain, so the conversation that matters never comes from a cold sending domain.</p>
        </> },
        { h2: "Outbound and inbound for every client", body: <>
          <p>The <Link href="/outbound-sales-agent">outbound sales agent</Link> finds new buyers for each client from Google Maps, job boards, hiring threads and funding news, and only uses email addresses published on the company&apos;s own site or a public listing. Nothing is guessed.</p>
          <p>The <Link href="/inbound-sales-agent">inbound sales agent</Link> takes care of people who contact your client first. Each campaign has a capture link for the client&apos;s website form, and connections for Zapier, Make, n8n, Google Ads lead forms, Google Sheets and HubSpot forms. New leads are scored, answered within minutes and moved to the next step: a price, a call or a booking.</p>
          <p>Both end at the same place: a <Link href="/proposal-and-payments">proposal with a payment link</Link>. When it&apos;s paid, the deal is marked won in that client&apos;s pipeline.</p>
        </> },
        { h2: "Safe by default, for your clients' reputations", body: <>
          <p>Every new campaign starts in approval mode. Each email waits for you to approve, edit or skip it until you trust what it writes. Contracts, NDAs, refunds, custom prices and complaints always come to you; the AI never answers them on its own.</p>
          <p>Every cold email carries the sender&apos;s postal address and an unsubscribe link. Mailboxes are checked daily for SPF, DKIM and DMARC, new mailboxes warm up slowly, and a mailbox pauses itself if too many emails bounce. That protects each client&apos;s domain, and your agency&apos;s name with it.</p>
        </> },
        { h2: "Agency ROI: a worked example", body: <>
          <p>Here is how to think about the numbers. These are example figures to show the method, not results we promise; put in your own.</p>
          <p>Say one client pays your agency $1,500 a month, and on average a client stays for 10 months. That client is worth $15,000 to you. The Agency plan costs $399 a month, or $4,788 a year. If the outbound and inbound agents help you win one extra client in a year, the plan has paid for itself about three times over. If you run it for clients and charge for the service, each client&apos;s fee covers the plan on its own.</p>
          <p>The other side of the sum is time. Finding leads, checking websites, writing first emails and chasing replies by hand easily takes several hours a week per client. That is the work AdxLead does, while you keep the decisions. Our free <Link href="/tools/sales-roi-calculator">sales ROI calculator</Link> lets you run the same sum with your own prices.</p>
        </> },
        { h2: "What the Agency plan includes", body: <>
          <ul className="list-disc space-y-2 pl-5">
            <li>Up to 10 business profiles (your agency plus clients)</li>
            <li>20 campaigns and 5 sending mailboxes per business (up to 50)</li>
            <li>5,000 qualified outbound leads emailed a month, shared as you choose</li>
            <li>10,000 genuine inbound leads a month from forms, sheets and email</li>
            <li>10 team members, each with a hot leads email</li>
            <li>Proposals and payment links per campaign, with Stripe or Razorpay</li>
            <li>10,000 newsletter emails a month for people who agreed to hear from you</li>
          </ul>
          <p>$399 a month in US dollars, or ₹16,999 a month in India. Every account starts with a 14-day free trial; see the <Link href="/pricing">pricing page</Link> for every plan.</p>
        </> },
        { h2: "What it doesn't do (yet)", body: <>
          <p>We&apos;d rather you know before you sign up. There is no white-label client portal: you run every client from your own account and share results with them. An unsubscribe stops every campaign in your account for that address, not just one client&apos;s. And AdxLead sends one-to-one emails from real mailboxes at a safe pace; it is not a bulk email blaster.</p>
        </> },
      ]}
    />
  );
}
