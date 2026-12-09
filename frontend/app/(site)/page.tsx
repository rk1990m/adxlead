import Link from "next/link";
import { CtaBand } from "@/components/site/chrome";
import { btn, btnGhost } from "@/components/site/styles";
import { FAQ, SALES_PLAN, SOLUTIONS } from "@/components/site/content";
import { HeroDemo } from "@/components/site/hero-demo";
import { pageMeta } from "@/components/site/meta";
import { PricingTable } from "@/components/site/pricing";
import { Proof } from "@/components/site/proof";
import { VideoSlot } from "@/components/site/video";
import { JsonLd, faqPage, softwareApp } from "@/components/site/schema";
import { StackCompare } from "@/components/site/stack-compare";

export const metadata = pageMeta({
  title: "AdxLead: AI Sales Agent for Outbound & Inbound Lead Closure",
  description: "Automate B2B sales end to end. AdxLead finds outbound prospects, answers inbound leads fast, emails from your mailbox and closes deals with payment links.",
  path: "/", absolute: true,
});

const OUTBOUND: [string, string][] = [
  ["Search", "You describe your buyer once. AdxLead searches Google Maps, job boards and hiring and funding news, and saves the companies that fit."],
  ["Check", "It opens each website or job post, notes what it finds, and looks for a real email address on the company's own site."],
  ["Email", "Your first emails wait for you to read. Approve, edit or skip each one. They go out in each lead's morning, from your own mailbox."],
  ["Sort replies", "Replies are sorted as interested, question, later or no. Answers go from your hot leads email in the same thread."],
  ["Proposal and payment", "You send a proposal with your prices and a Stripe or Razorpay payment link. When it's paid, the deal is marked won."],
];

const INBOUND: [string, string][] = [
  ["Lead arrives", "Someone fills in your website or ad form, or emails your inbox. AdxLead adds them as a lead with what they asked."],
  ["Qualify", "It scores how well they fit and writes a first answer from your own facts, usually within minutes."],
  ["Follow up", "Questions about price, timing or scope get an answer. Contracts, NDAs, refunds and custom prices come to you."],
  ["Proposal and payment", "A clear match to your price list becomes a proposal with a payment link, sent when you press Send."],
];

const RULES = [
  ["Nothing goes without you, at first", "New campaigns start in approval mode. Turn on autopilot only when you trust what it writes."],
  ["Sensitive replies come to you", "Contracts, NDAs, refunds, custom prices and complaints are never answered on their own."],
  ["You press Send on proposals", "A proposal and its payment link go out only after you confirm."],
  ["No made-up facts", "Every email is checked for invented numbers, foreign links and your banned phrases before it can go."],
  ["Addresses are found, never guessed", "Only emails published on the company's own site or a public listing are used."],
  ["Opt-outs are final", "An unsubscribe stops every campaign for that person, and the link is in every cold email."],
];

function Track({ title, text, steps, href, link }: { title: string; text: string; steps: [string, string][]; href: string; link: string }) {
  return (
    <div className="rounded-lg border border-line bg-white p-7">
      <h3 className="text-[1.5rem]">{title}</h3>
      <p className="mt-2 text-[15px] text-muted">{text}</p>
      <ol className="mt-6 list-decimal space-y-4 pl-5 marker:font-medium marker:text-lav-ink">
        {steps.map(([t, d]) => (
          <li key={t} className="pl-1">
            <p className="text-[16px] font-medium">{t}</p>
            <p className="mt-1 text-[15px] text-muted">{d}</p>
          </li>
        ))}
      </ol>
      <Link href={href} className="mt-6 inline-block text-[15px] text-lav-ink underline underline-offset-4">{link}</Link>
    </div>
  );
}

export default function Home() {
  return (
    <>
      <JsonLd data={softwareApp()} />
      <JsonLd data={faqPage(FAQ)} />
      <section className="border-b border-line">
        <div className="mx-auto grid max-w-6xl items-start gap-14 px-5 pb-20 pt-14 sm:px-8 sm:pt-20 lg:grid-cols-[1.05fr_1fr] lg:gap-16">
          <div className="lg:pt-6">
            <h1 className="max-w-[20ch] text-[2.5rem] leading-[1.1] sm:text-[3.2rem]">Your AI sales agent turns outbound prospects and inbound leads into paid clients.</h1>
            <p className="mt-6 max-w-[54ch] text-[18px] text-muted">
              AdxLead finds outbound B2B buyers, answers inbound leads within minutes, runs follow-ups you approve from your own mailbox, and closes deals with proposals and payment links.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <a href="/signup" className={btn}>Start 14-day free trial</a>
              <Link href="/features" className={btnGhost}>How it works</Link>
            </div>
            <p className="mt-3 text-[14px] text-muted">Up to 100 free leads. No credit card. Approval mode on by default.</p>
            <p className="mt-6 text-[14px] text-muted">For agencies, IT and professional services, exporters, manufacturers, distributors and anyone selling to businesses.</p>
          </div>
          <HeroDemo />
        </div>
      </section>

      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
          <h2 className="max-w-[26ch] text-[2.25rem]">Two engines, one pipeline: outbound and inbound sales</h2>
          <p className="mt-4 max-w-[62ch] text-[17px] text-muted">The outbound agent goes out and finds buyers. The inbound agent answers the ones who come to you. Both end the same way: a proposal, a payment link and a won deal. You can step in at any point.</p>
          <div className="mt-12 grid gap-6 lg:grid-cols-2">
            <Track title="Outbound engine" text="Finds B2B buyers and writes to them from your mailbox." steps={OUTBOUND} href="/outbound-sales-agent" link="More about the outbound sales agent" />
            <Track title="Inbound engine" text="Answers and qualifies people who contact you first." steps={INBOUND} href="/inbound-sales-agent" link="More about the inbound sales agent" />
          </div>
        </div>
      </section>

      <section className="border-b border-line">
        <div className="mx-auto grid max-w-6xl gap-12 px-5 py-20 sm:px-8 lg:grid-cols-[1fr_1.4fr]">
          <div>
            <h2 className="max-w-[18ch] text-[2.25rem]">{SALES_PLAN.title}</h2>
            <p className="mt-4 max-w-[45ch] text-[17px] text-muted">{SALES_PLAN.text}</p>
            <ul className="mt-6 max-w-[45ch] list-disc space-y-1.5 pl-5 text-[15px] text-muted marker:text-lav-ink">
              {SALES_PLAN.points.map((p) => <li key={p}>{p}</li>)}
            </ul>
            <p className="mt-4 max-w-[45ch] text-[14px] text-muted">{SALES_PLAN.limits}</p>
            <Link href="/agencies" className="mt-6 inline-block text-[16px] text-lav-ink underline underline-offset-4">AdxLead for agencies</Link>
          </div>
          <ul className="divide-y divide-line border-y border-line">
            {SOLUTIONS.map((s) => (
              <li key={s.slug}>
                <Link href={`/solutions/${s.slug}`} className="group grid gap-1 py-5 sm:grid-cols-[14rem_1fr] sm:gap-6">
                  <span className="text-[17px] font-medium group-hover:text-lav-ink">{s.menu}</span>
                  <span className="text-[15px] text-muted">{s.headline}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="border-b border-line bg-white">
        <div className="mx-auto grid max-w-6xl gap-12 px-5 py-20 sm:px-8 lg:grid-cols-[1fr_1.4fr]">
          <div>
            <h2 className="max-w-[18ch] text-[2.25rem]">A human-in-the-loop AI sales agent</h2>
            <p className="mt-4 max-w-[40ch] text-[17px] text-muted">It works on its own. It doesn&apos;t act behind your back.</p>
            <Link href="/safety" className="mt-6 inline-block text-[16px] text-lav-ink underline underline-offset-4">Read how it stays safe</Link>
          </div>
          <dl className="grid gap-x-10 gap-y-8 sm:grid-cols-2">
            {RULES.map(([t, d]) => (
              <div key={t} className="border-t border-line pt-4">
                <dt className="text-[17px] font-medium">{t}</dt>
                <dd className="mt-1.5 text-[15px] text-muted">{d}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section className="border-b border-line">
        <div className="mx-auto max-w-3xl px-5 py-20 sm:px-8">
          <h2 className="text-[1.75rem]">Why it exists</h2>
          <div className="letter mt-6 space-y-4 text-[19px] leading-[1.65]">
            <p>I run Cloudesk Work, a company that provides developers on monthly plans. AdxLead started as the tool that finds clients for it: teams that are hiring developers, the right person to write to, and every follow-up after that.</p>
            <p>It is now open to other businesses that sell the same way, with the same rules it follows for my own company.</p>
          </div>
          <p className="mt-6 text-[16px]">Rohit Maurya, founder</p>
        </div>
      </section>
      <Proof />
      <section className="border-b border-line empty:hidden"><VideoSlot slot="home" className="mx-auto max-w-4xl px-5 py-14 sm:px-8" /></section>

      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
          <div className="mb-10 flex flex-wrap items-end justify-between gap-4">
            <h2 className="text-[2.25rem]">Pricing in dollars or rupees</h2>
            <Link href="/pricing" className="text-[16px] text-lav-ink underline underline-offset-4">Compare plans in detail</Link>
          </div>
          <PricingTable compact />
          <h3 className="mt-16 text-center text-[1.6rem]">AdxLead vs a tool stack vs an enterprise AI SDR</h3>
          <p className="mx-auto mt-2 mb-8 max-w-[60ch] text-center text-[16px] text-muted">One plan instead of four subscriptions, without a yearly enterprise contract.</p>
          <StackCompare />
        </div>
      </section>

      <section>
        <div className="mx-auto grid max-w-6xl gap-10 px-5 py-20 sm:px-8 lg:grid-cols-[1fr_1.6fr]">
          <h2 className="text-[2.25rem]">Questions people ask first</h2>
          <div className="divide-y divide-line border-y border-line">
            {FAQ.map(([q, a]) => (
              <details key={q} className="group py-5">
                <summary className="flex min-h-12 cursor-pointer list-none items-start justify-between gap-4 text-[17px] font-medium">
                  {q}<span aria-hidden className="mt-0.5 text-muted transition-transform duration-150 group-open:rotate-45">+</span>
                </summary>
                <p className="mt-3 max-w-[62ch] text-[16px] text-muted">{a}</p>
              </details>
            ))}
          </div>
        </div>
      </section>
      <CtaBand />
    </>
  );
}
