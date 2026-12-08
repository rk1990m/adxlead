import Link from "next/link";
import { pageMeta } from "@/components/site/meta";
import { RoiCalculator } from "@/components/site/roi-calculator";
import { ToolPage } from "@/components/site/tool-page";

export const metadata = pageMeta({
  title: "Sales pipeline ROI and speed-to-lead calculator",
  description: "Free sales ROI calculator: estimate the revenue slow inbound replies cost you and what an outbound email pipeline is worth, with your own numbers. No sign-up.",
  path: "/tools/sales-roi-calculator",
});

export default function RoiPage() {
  return (
    <ToolPage
      slug="sales-roi-calculator"
      title="Sales pipeline ROI calculator"
      intro={<p>A speed-to-lead and outbound pipeline calculator in one. Put in your own numbers to see what slow inbound replies cost you in a year, what an outbound email pipeline could be worth, and how that compares with what you pay for sales tools.</p>}
      tool={<RoiCalculator />}
      cta={{ title: "Answer inbound leads in minutes and run outbound from one tool", text: "AdxLead's inbound agent replies to form and email leads within minutes; the outbound agent finds new buyers and emails them from your mailbox." }}
      sections={[
        ["How the calculator works", <>
          <p>It does two simple sums and adds them up. Nothing is sent to a server: the numbers stay in your browser.</p>
          <p><strong>Inbound:</strong> leads a month × 12 × the share you answer late × the difference between your close rate when you answer quickly and when you answer late × the value of a client. That is the revenue you lose each year only because of reply speed, assuming every lead you answered late had instead been answered quickly.</p>
          <p><strong>Outbound:</strong> leads emailed a month × 12 × reply rate × the share of replies that become clients × the value of a client. That is the yearly value of the clients an outbound pipeline brings in at those rates.</p>
          <p>The return compares both with what your sales tools cost in a year. A value of 3.0x means the estimate is three times the tool cost, after paying for the tools.</p>
        </>],
        ["Where to find your own numbers", <>
          <p><strong>Inbound leads a month:</strong> count form submissions and new email inquiries for the last three months and divide by three. Your website form tool, your CRM or your inbox search will show them.</p>
          <p><strong>Close rates:</strong> look at last year&apos;s leads. Split them into those you answered within an hour and those you answered later, and count how many became clients in each group. If you have never measured it, start with your overall close rate for both and change one at a time.</p>
          <p><strong>Reply rate and replies that become clients:</strong> take them from your cold email tool&apos;s reports. If you are starting from zero, run a small campaign first; guesses here swing the result more than anything else.</p>
          <p><strong>Value of a client:</strong> what a typical new client pays you in their first year. For a monthly retainer, multiply the monthly fee by the number of months a client usually stays, up to 12.</p>
        </>],
        ["Speed to lead: why reply time matters", <>
          <p>Someone who fills in your form is usually comparing you with others at the same moment. The first business to answer with something useful often gets the call. Answering hours later is not a disaster for every lead, but across a year it adds up, and the calculator shows how much it adds up to for you.</p>
          <p>The fix is rarely more people. It is a system that reads each new lead as it arrives and sends a useful first answer, with a human approving what matters. That is what AdxLead&apos;s <Link href="/inbound-sales-agent">inbound sales agent</Link> does: it answers form and email leads within minutes, from your own facts, and sends anything sensitive to you.</p>
        </>],
        ["Reading the outbound result", <>
          <p>Outbound pipeline value depends on three numbers you control: how well you choose who to email, what the first email says, and how many good leads you can reach without hurting your domain. Small changes compound. A reply rate that moves from 2% to 4% doubles the result.</p>
          <p>The way to move it is targeting and relevance, not volume. Email companies with a real sign of need, mention it in the first line, and follow up a few times at a calm pace. Our guide to <Link href="/blog/cold-email-follow-up">cold email follow-up</Link> covers the timing, and the <Link href="/outbound-sales-agent">outbound sales agent</Link> does the finding, checking and writing for you.</p>
        </>],
        ["What the calculator leaves out", <>
          <p>It doesn&apos;t count the hours you or your team spend finding leads, checking websites, writing emails and chasing replies, which is often the biggest cost. It doesn&apos;t count referrals from new clients, or clients who stay longer than a year. And it assumes your close rates stay the same at a higher volume, which you should test. Treat the result as a way to compare options, not a forecast.</p>
        </>],
      ]}
      faq={[
        ["What is a good speed to lead?", "As fast as you can answer usefully. For website and ad form leads, within minutes is a good target; the longer the wait, the more likely the person has already spoken to someone else."],
        ["How do I calculate sales pipeline ROI?", "Add the yearly value of the clients a channel brings in, subtract what the channel costs in a year, and divide by the cost. This calculator does that for inbound reply speed and an outbound email pipeline together."],
        ["Are the starting numbers real benchmarks?", "No. They are example figures so the calculator shows something on load. Replace them with your own numbers."],
        ["Is anything I type saved?", "No. The calculator runs in your browser; nothing is sent to us or stored."],
        ["What does AdxLead cost?", "Plans are $49, $149 or $399 a month, or ₹1,999 to ₹16,999 in India, with a 14-day free trial. Put the plan price in the tool cost field to compare."],
      ]}
    />
  );
}
