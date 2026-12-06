import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";
import { LEGAL, updatedLine } from "@/components/site/legal";

export const metadata: Metadata = {
  title: "Refund policy",
  description: "A free 14-day trial before you pay, a full refund within 7 days of your first payment, cancel any month, and no refund for accounts closed for misuse.",
  alternates: { canonical: "/refunds" },
};

export default function Refunds() {
  return (
    <SectionsPage cta={false}
      title="Refund policy"
      intro={<p>Try AdxLead free before you pay anything. This policy is part of the <a href="/terms">terms of service</a>. {updatedLine}</p>}
      sections={[
        ["Free trial first", <p>Every new business gets one free 14-day trial, without a card. See the <a href="/trial">trial policy</a>.</p>],
        ["First payment", <p>If AdxLead isn&apos;t right for you, write to {LEGAL.email} within 7 days of your first payment and we&apos;ll refund that payment in full. This applies once per business.</p>],
        ["Cancelling", <p>Cancel at any time from your account. You keep access until the end of the period you paid for and won&apos;t be charged again. Periods already started are not refunded, except under &quot;First payment&quot; above.</p>],
        ["Changing plan", <p>Upgrades apply straight away; you pay the difference for the rest of the period. Downgrades apply from your next billing date.</p>],
        ["No refund for misuse", <p><strong>Accounts paused or closed for breaking the <a href="/acceptable-use">acceptable use policy</a> or the terms, for example for spam, deceptive emails or extra accounts, get no refund of any kind</strong>, including for the current period.</p>],
        ["Problems on our side", <p>If AdxLead is unavailable for a long stretch because of a fault on our side, write to us and we&apos;ll credit or refund the affected days.</p>],
        ["Not covered", <p>We don&apos;t refund because of results (replies, meetings or sales), because a third-party service such as your email provider, Mailchimp or Brevo limited your account, or for unused leads or emails in a period.</p>],
        ["Chargebacks", <p>Please write to us before disputing a payment with your bank; we answer within two working days. A chargeback for a fee you owe may lead to suspension.</p>],
        ["How refunds are paid", <p>To the card or account you paid with, through Stripe or Razorpay, usually within 5 to 10 working days of approval. Bank or exchange fees charged by your bank are not refunded.</p>],
        ["Business customers", <p>AdxLead is sold to businesses only. Consumer cooling-off rights, such as the EU and UK 14-day right to cancel for consumers, don&apos;t apply, but the 7-day first-payment refund above does.</p>],
      ]}
    />
  );
}
