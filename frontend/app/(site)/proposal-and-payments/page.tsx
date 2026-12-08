import Link from "next/link";
import { LandingPage } from "@/components/site/landing";
import { pageMeta } from "@/components/site/meta";

export const metadata = pageMeta({
  title: "Automated sales proposals and payment links",
  description: "Turn an interested reply into a paid deal. AdxLead builds proposals from your price list, adds a Stripe or Razorpay payment link and follows up until paid.",
  path: "/proposal-and-payments",
});

const FAQ: [string, string][] = [
  ["How does AdxLead build a proposal?", "From your campaign's price list: you add your items and prices once, by hand or from an Excel or CSV file, and each proposal lists what the client picked, the discounts and the total. You can edit it before sending."],
  ["Which payment methods can I use?", "Stripe (cards, with automatic paid check), Razorpay (for India), your own payment link, bank transfer marked paid by you, or no payment link at all. It's set per campaign, with your own account keys."],
  ["Can clients pay monthly?", "Yes. Price-list items billed weekly, monthly or yearly become a subscription in Stripe or Razorpay. With a payment link or bank transfer, AdxLead emails the client before each period."],
  ["Does it send proposals without asking me?", "No, unless you switch it on. You press Send on every proposal. The only exception is Direct proposal, an opt-in switch for inbound leads whose request clearly matches one price-list item at list price."],
  ["What happens if the client doesn't pay?", "AdxLead follows up on day 2 and day 5, then sends a new-angle email around day 14 and a closing note around day 30. Any reply stops the follow-ups."],
  ["Who receives the money?", "You do. Payments go straight to your own Stripe or Razorpay account; AdxLead never holds your clients' money."],
];

export default function ProposalAndPayments() {
  return (
    <LandingPage
      title="Automated sales proposals and payment links that close the deal"
      crumbs={[["Proposals and payments", "/proposal-and-payments"]]}
      intro={<p>Most sales tools stop at the meeting. AdxLead keeps going: it turns an interested reply into a proposal with your prices, adds a Stripe or Razorpay payment link, follows up until it&apos;s paid, and marks the deal won.</p>}
      faq={FAQ}
      sections={[
        { h2: "From cold email to proposal and payment link", body: <>
          <p>The slowest part of selling a service is often the end. The client said yes on Thursday, the proposal goes out next Tuesday, and the invoice the week after. Each gap is a chance for them to change their mind.</p>
          <p>In AdxLead the proposal is one click away from the reply. Whether the lead came from the <Link href="/outbound-sales-agent">outbound agent</Link> or the <Link href="/inbound-sales-agent">inbound agent</Link>, the proposal is built from the conversation and your price list, and the payment link is already inside it.</p>
        </> },
        { h2: "Proposals built from your own price list", body: <>
          <p>Each campaign has its own price list. Add items by hand, import an Excel or CSV file, or let AdxLead read the prices from your website, and check them before saving. A proposal shows each item, the quantity, every discount and the total, so the client sees exactly what they pay. Extra discounts are capped by a limit you set.</p>
          <p>The client opens the proposal on a page on your own link domain, and you can see when they&apos;ve viewed it. Draft proposals are never public.</p>
        </> },
        { h2: "Stripe and Razorpay payment links", body: <>
          <ul className="list-disc space-y-2 pl-5">
            <li><strong>Stripe:</strong> cards in dollars and other currencies, with automatic paid check and subscriptions.</li>
            <li><strong>Razorpay:</strong> for clients in India, in rupees, with subscriptions.</li>
            <li><strong>Your own link or bank transfer:</strong> you mark the deal paid, and AdxLead reminds clients before each period.</li>
          </ul>
          <p>Payment keys are saved encrypted and only ever used to call Stripe or Razorpay. Payment webhooks are checked against your own secret, so a failed or cancelled subscription shows on the deal and emails you.</p>
        </> },
        { h2: "B2B sales closing automation that stays polite", body: <>
          <p>If a proposal isn&apos;t paid, AdxLead follows up on day 2 and day 5. If it is still quiet, a new-angle email goes around day 14 and a short closing note around day 30, then the lead moves to nurture. Any reply stops the follow-ups. Proposals that were viewed several times without an answer show up on your Today screen as going cold, so you can step in yourself.</p>
        </> },
        { h2: "You press Send", body: <>
          <p>Every proposal waits for you to confirm before it goes. Custom prices, contracts and refund questions always come to you. If you sell standard packages to inbound leads, you can switch on Direct proposal for a campaign: when a request clearly matches one item on your price list, the proposal goes at list price with no extra discount. Everything else still waits.</p>
          <p>See every plan on the <Link href="/pricing">pricing page</Link>; proposals and payment links are in all of them.</p>
        </> },
      ]}
    />
  );
}
