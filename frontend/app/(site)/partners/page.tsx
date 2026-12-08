import Link from "next/link";
import { LandingPage } from "@/components/site/landing";
import { pageMeta } from "@/components/site/meta";

export const metadata = pageMeta({
  title: "Partner programme: 10% recurring commission",
  description: "Refer agencies and B2B teams to AdxLead and earn a 10% recurring commission on what they pay. For agencies, consultants, creators and newsletters.",
  path: "/partners",
});

const FAQ: [string, string][] = [
  ["How much commission do partners earn?", "10% of the payments made by each customer you refer. How long it runs is set out in your partner agreement."],
  ["Who can join?", "Agencies, consultants, B2B creators and newsletters whose audience sells services to businesses. We review every application."],
  ["How are referrals tracked?", "Referral links are being set up now. Until they are live, tell us who you referred and we confirm it with you."],
  ["When are commissions paid?", "The schedule is set out in your partner agreement."],
  ["Can I refer my own clients?", "Yes, as long as they choose AdxLead themselves and you follow our acceptable use policy."],
  ["What can't partners do?", "No spam, no paid ads on our brand name, no fake reviews and no promises we don't make (like guaranteed results). Breaking these ends the partnership."],
];

export default function Partners() {
  return (
    <LandingPage
      title="Partner with AdxLead and earn 10% recurring commission"
      crumbs={[["Partners", "/partners"]]}
      intro={<p>If your clients or audience sell services to businesses, AdxLead helps them find buyers and close deals. Refer them, and earn a 10% recurring commission on what they pay.</p>}
      faq={FAQ}
      cta={{ title: "Apply to become a partner", text: "Tell us who you work with and how you'd share AdxLead. We reply within two working days." }}
      sections={[
        { h2: "Who it's for", body: <>
          <p>Agencies that run sales for their clients, consultants who set up sales processes, creators and newsletters writing for agency owners and B2B founders, and software partners whose users sell by email.</p>
        </> },
        { h2: "What you earn", body: <>
          <p>10% of the payments your referred customers make, recurring, under the terms of your partner agreement. On the Growth plan at $149 a month, that is $14.90 for each month's payment; on the Agency plan at $399, $39.90.</p>
        </> },
        { h2: "What your referrals get", body: <>
          <p>An AI sales agent with an outbound engine that finds buyers and emails them from their own mailbox, and an inbound engine that answers form and email leads within minutes, both ending in proposals with payment links. Every account starts with a 14-day free trial, no card. See <Link href="/features">features</Link> and <Link href="/pricing">pricing</Link>.</p>
        </> },
        { h2: "How to apply", body: <>
          <ol className="list-decimal space-y-2 pl-5">
            <li>Send us a short note through the <Link href="/contact">contact form</Link>: who you work with and how you&apos;d share AdxLead.</li>
            <li>We review it and send your partner agreement and referral details.</li>
            <li>Share AdxLead honestly with people it fits.</li>
          </ol>
          {/* TODO(owner): connect affiliate tracking (referral links, dashboard) and link the application form here. */}
        </> },
        { h2: "Rules", body: <p>No spam, no ads bidding on the AdxLead name, no fake reviews and no promises of results. Partners follow our <Link href="/acceptable-use">acceptable use policy</Link> like every customer.</p> },
      ]}
    />
  );
}
