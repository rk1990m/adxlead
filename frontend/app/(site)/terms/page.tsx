import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";

export const metadata: Metadata = { title: "Terms of service", description: "The terms for using AdxLead: the service, your account and data, plans and payment, suspension, availability and liability.", alternates: { canonical: "/terms" } };

export default function Terms() {
  return (
    <SectionsPage cta={false}
      title="Terms of service"
      intro={<p>These terms apply when you use AdxLead. Last updated December 2026.</p>}
      sections={[
        ["The service", <p key="1">AdxLead finds business leads, writes and sends emails from mailboxes you connect, sorts replies and helps you send proposals. You decide what it sends and when.</p>],
        ["Your account", <p key="2">Keep your login safe. You are responsible for what is sent from your account and your mailboxes, and for the accuracy of the facts, prices and offers you give AdxLead.</p>],
        ["Your outreach", <><p>You must follow the email and privacy laws that apply to you and the people you contact, and our <a href="/acceptable-use">acceptable use policy</a>. AdxLead adds an unsubscribe link and your postal address to every cold email and stops emailing anyone who opts out; do not remove or work around these.</p></>],
        ["Your data", <p key="4">Leads, emails and settings in your account are yours. We use them only to run the service for you. See our <a href="/privacy">privacy policy</a>.</p>],
        ["Plans and payment", <p key="5">Plans are billed monthly in advance through Stripe or Razorpay. You can change or cancel any month; see the <a href="/refunds">refund policy</a>. Plan limits are listed on the pricing page.</p>],
        ["Suspension", <p key="6">We may pause or close an account that breaks these terms or the acceptable use policy, for example sending spam, or that puts other customers&apos; email delivery at risk.</p>],
        ["Availability", <p key="7">We work to keep AdxLead running and backed up, but we can&apos;t promise it will never be interrupted. Email delivery also depends on your mailbox provider.</p>],
        ["Liability", <p key="8">AdxLead is provided as it is. To the extent the law allows, our total liability is limited to what you paid us in the three months before the claim. We are not liable for lost business or for how recipients respond to your emails.</p>],
        ["Changes", <p key="9">If we change these terms in a way that matters, we&apos;ll tell you by email before the change applies.</p>],
      ]}
    />
  );
}
