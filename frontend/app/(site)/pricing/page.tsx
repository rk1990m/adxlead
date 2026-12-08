import { pageMeta } from "@/components/site/meta";
import Link from "next/link";
import { CtaBand, PageIntro } from "@/components/site/chrome";
import { PlanCompare, PricingTable } from "@/components/site/pricing";
import { MicroOffer } from "@/components/site/micro-offer";

export const metadata = pageMeta({
  title: "AdxLead pricing in US dollars and Indian rupees",
  description: "Starter, Growth and Agency plans. Every plan includes finding, checking, writing, replies and proposals, with AI included. Free 14-day trial, no card.",
  path: "/pricing", absolute: true,
});

const FAQ: [string, string][] = [
  ["Are these qualified leads or all leads found?", "Qualified. A lead counts only when it gets its first email that month, after it passed the fit check (right kind of business, a real decision maker, not a competitor, a working email address). Leads that are found but skipped are not counted, and follow-ups to the same lead are free. Qualified means a good match for your offer, not a promise that they will buy."],
  ["Are replies and proposals limited?", "No. On every paid plan you can send as many replies and proposals to your leads as you need. They are not counted against your plan or your mailboxes' daily cold-email limit."],
  ["What counts as an inbound lead?", "A new person who fills in your form or writes to you. Spam, fake sign-ups held for review, vendors pitching you and repeat messages from the same person are not counted. If you reach the month's limit, new enquiries are still saved; AdxLead just stops answering them automatically until next month."],
  ["Why is there a limit on mailboxes?", "Each mailbox can safely send about 30 to 50 cold emails a day. More mailboxes means more emails, each one still sent at a safe pace. You pay for the mailboxes yourself, with Google or Zoho."],
  ["Is AI included?", "Yes, in every plan. You never add your own AI keys."],
  ["What happens in the trial?", "14 days, free, no card. Up to 100 leads from AdxLead's database and 100 cold emails in total, and your first 30 emails written and sent for you. After that you approve each email yourself until you choose a plan."],
  ["Can I change or cancel?", "Yes, any month. Your leads and emails stay in your account for 30 days after you cancel."],
  ["Which payment methods?", "Razorpay: UPI, cards and net banking in India, and international cards in US dollars everywhere else."],
];

export default function Pricing() {
  return (
    <>
      <PageIntro title="Simple plans. AI included.">
        Pick by how many new leads you want to reach each month. Every plan does the whole job, from finding a lead to getting paid.
      </PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8"><PricingTable /></div>
      </section>
      <section className="border-b border-line bg-white">
        <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8">
          <h2 className="text-[1.75rem]">Plans side by side</h2>
          <div className="mt-6"><PlanCompare /></div>
        </div>
      </section>
      <section className="border-b border-line">
        <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 sm:px-8 lg:grid-cols-[1fr_1.6fr]">
          <div>
            <h2 className="text-[1.75rem]">Pricing questions</h2>
            <p className="mt-3 text-[16px] text-muted">Something else? <Link href="/contact" className="text-lav-ink underline underline-offset-4">Ask us</Link>.</p>
          </div>
          <dl className="divide-y divide-line border-y border-line">
            {FAQ.map(([q, a]) => (
              <div key={q} className="py-5"><dt className="text-[17px] font-medium">{q}</dt><dd className="mt-2 max-w-[62ch] text-[16px] text-muted">{a}</dd></div>
            ))}
          </dl>
        </div>
      </section>
      <MicroOffer />
      <CtaBand />
    </>
  );
}
