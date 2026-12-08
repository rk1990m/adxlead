import Link from "next/link";
import { LandingPage } from "@/components/site/landing";
import { pageMeta } from "@/components/site/meta";

export const metadata = pageMeta({
  title: "AI inbound sales agent and lead qualification",
  description: "Answer website and email leads in minutes. AdxLead's inbound sales agent qualifies each lead, handles questions with your approval and sends payment links.",
  path: "/inbound-sales-agent",
});

const FAQ: [string, string][] = [
  ["What is an AI inbound sales agent?", "Software that answers people who contact your business first, through a website form, an ad form or an email. It reads what they asked, works out how well they fit, replies with the next step and follows the conversation to a proposal. AdxLead does this with your approval rules and your own facts."],
  ["How fast does AdxLead reply to inbound leads?", "A form or ad lead is usually answered within minutes; email inquiries are read every few minutes. While a campaign is new, its first 10 replies wait for your approval, so those go out when you press Send."],
  ["Which forms can it connect to?", "Your website form through a capture link, Zapier, Make or n8n, Google Ads lead forms, a Google Sheet shared with AdxLead, and HubSpot forms. You can also point an inbox at a campaign so new senders become leads."],
  ["What does it do with spam or fake form entries?", "Throwaway addresses, domains that can't receive email, fake phone numbers, forms filled in a few seconds and gibberish are held, not answered. You can release a held lead or mark it fake."],
  ["Will it answer questions about price or contracts?", "It answers from the facts and price list you give it. Contracts, NDAs, refunds, custom prices and complaints always come to you with a note."],
  ["Can it send a proposal on its own?", "Only if you turn on Direct proposal for the campaign. Then a request that clearly matches one item on your price list gets a proposal at list price with a payment link. Otherwise the proposal is drafted and waits for you."],
];

export default function InboundAgent() {
  return (
    <LandingPage
      title="AI inbound sales agent: qualify and answer inbound leads in minutes"
      crumbs={[["Inbound sales agent", "/inbound-sales-agent"]]}
      intro={<p>People who fill in your form or email you are ready to talk now, and they go quiet fast. AdxLead&apos;s inbound agent catches every lead, works out how well they fit, answers within minutes from your own facts, and moves them to a proposal and a payment link, with you approving what matters.</p>}
      faq={FAQ}
      sections={[
        { h2: "Speed to lead: why inbound leads go cold", body: <>
          <p>An inbound lead is the cheapest lead you will ever get: they found you and asked. Yet many businesses answer hours or days later, when the person has already booked a call with the competitor who answered first. The work isn&apos;t hard. It&apos;s just that nobody is watching the form at 10 pm or on a busy Tuesday.</p>
          <p>The inbound agent watches for you. It reads every new form entry and email inquiry as it arrives, and the first answer is written within minutes, in the same thread, from a real person&apos;s address on your domain.</p>
        </> },
        { h2: "Catch every inbound lead, wherever it comes from", body: <>
          <ul className="list-disc space-y-2 pl-5">
            <li><strong>Your website form:</strong> each campaign gets a capture link. Point your form at it, and it can send people on to your own thank-you page.</li>
            <li><strong>Ad and automation tools:</strong> Zapier, Make and n8n, Google Ads lead forms, and HubSpot forms.</li>
            <li><strong>A Google Sheet:</strong> share a sheet of leads with AdxLead and new rows are picked up.</li>
            <li><strong>Email inquiries:</strong> point an inbox at a campaign, and new senders become leads. Newsletters, automatic mail and vendor pitches are ignored.</li>
          </ul>
          <p>Form answers, UTM tags and the ad name are kept with the lead, so the reply knows what the person asked and where they came from. Duplicates are merged instead of answered twice.</p>
        </> },
        { h2: "Inbound lead qualification without the busywork", body: <>
          <p>Every inbound lead gets a fit score from four parts: who they are, how clear the need is, how soon they want it, and whether you sell what they need. You see the score and the reasons on the lead page. Inbound leads are never dropped for a low score; it only tells you where to look first.</p>
          <p>Suspicious entries are held before anyone writes back: throwaway email addresses, domains that can&apos;t receive mail, fake phone numbers, forms filled in under a few seconds, gibberish, and bursts from the same source. You can release a held lead with one click.</p>
        </> },
        { h2: "Automate inbound lead follow-up, with your rules", body: <>
          <p>Each campaign has a goal: a sale, a quote, a call, a demo, a site visit, a reservation, a callback and more. The first answer moves the person toward that goal: a question that narrows the price, a link to your booking page, or a time to call. You can add your own instructions, like the questions to ask or the things never to promise.</p>
          <p>While a campaign is new, its first 10 replies wait for your approval. After that you choose: keep approving everything, or let replies that pass every check go straight away. Anything about contracts, NDAs, refunds, custom prices or complaints always comes to you. Read more in <Link href="/safety">safety and control</Link>.</p>
        </> },
        { h2: "Convert inbound leads to proposals and payments", body: <>
          <p>When a request clearly matches one item on your price list, AdxLead drafts the proposal with a Stripe or Razorpay payment link. With Direct proposal turned on, it goes out at list price, with no extra discount, without waiting. Sensitive words always send it to you instead. Follow-ups continue until it&apos;s paid, and the deal is marked won when the payment arrives. See <Link href="/proposal-and-payments">proposals and payments</Link>.</p>
        </> },
        { h2: "An AI agent for website inbound leads, and for outbound too", body: <>
          <p>The inbound agent shares one pipeline with the <Link href="/outbound-sales-agent">outbound sales agent</Link>. Leads you found and leads who found you sit side by side, with the same reports: which source brings replies, meetings and won deals. Before you connect a sending domain, check it with our free <Link href="/tools/dmarc-checker">SPF, DKIM and DMARC checker</Link>, or work out what slow replies cost you with the <Link href="/tools/sales-roi-calculator">sales ROI calculator</Link>.</p>
        </> },
      ]}
    />
  );
}
