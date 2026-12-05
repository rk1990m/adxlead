import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";

export const metadata: Metadata = { title: "Refund policy", description: "Try AdxLead free for 14 days, get a full refund within 7 days of your first payment, and cancel any month. How refunds are paid.", alternates: { canonical: "/refunds" } };

export default function Refunds() {
  return (
    <SectionsPage cta={false}
      title="Refund policy"
      intro={<p>Try AdxLead free for 14 days before you pay anything. Last updated December 2026.</p>}
      sections={[
        ["First payment", <p key="1">If AdxLead isn&apos;t right for you, write to us within 7 days of your first payment and we&apos;ll refund it in full.</p>],
        ["Cancelling", <p key="2">Cancel any time from your account. You keep access until the end of the month you paid for, and you won&apos;t be charged again. Months already started are not refunded.</p>],
        ["Changing plan", <p key="3">Upgrades apply straight away. Downgrades apply from your next billing date.</p>],
        ["Closed for abuse", <p key="4">Accounts closed for breaking the acceptable use policy are not refunded.</p>],
        ["How refunds are paid", <p key="5">To the card or account you paid with, through Stripe or Razorpay, usually within 5 to 10 working days.</p>],
      ]}
    />
  );
}
