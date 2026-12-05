import type { Metadata } from "next";
import Link from "next/link";
import { CtaBand, btn, btnGhost } from "@/components/site/chrome";
import { FAQ, SOLUTIONS } from "@/components/site/content";
import { HeroLetter } from "@/components/site/letter";
import { PricingTable } from "@/components/site/pricing";
import { JsonLd, faqPage, softwareApp } from "@/components/site/schema";

export const metadata: Metadata = {
  title: { absolute: "AdxLead: AI lead generation and cold email for agencies" },
  description: "AdxLead finds B2B leads that need what you sell, writes each one a personal cold email from your own mailbox, follows up, sorts replies and sends proposals.",
  alternates: { canonical: "/" },
};

const WEEK = [
  ["Monday", "You describe your buyer once. AdxLead searches Google Maps, job boards and hiring news and saves the companies that fit."],
  ["Monday night", "It opens each website or job post, notes what it finds, and looks for a real email address on the company's own site."],
  ["Tuesday morning", "Your first emails wait for you to read. Approve, edit or skip each one. They go out in each lead's morning, from your mailbox."],
  ["Thursday", "A reply comes in. It's sorted as interested, and the answer goes from your hot leads email in the same thread."],
  ["Next week", "You send a proposal with your prices and a payment link. When it's paid, the deal is marked won."],
];

const RULES = [
  ["Nothing goes without you, at first", "New campaigns start in approval mode. Turn on autopilot only when you trust what it writes."],
  ["Sensitive replies come to you", "Contracts, NDAs, refunds, custom prices and complaints are never answered on their own."],
  ["You press Send on proposals", "A proposal and its payment link go out only after you confirm."],
  ["No made-up facts", "Every email is checked for invented numbers, foreign links and your banned phrases before it can go."],
  ["Addresses are found, never guessed", "Only emails published on the company's own site or a public listing are used."],
  ["Opt-outs are final", "An unsubscribe stops every campaign for that person, and the link is in every cold email."],
];

export default function Home() {
  return (
    <>
      <JsonLd data={softwareApp()} />
      <JsonLd data={faqPage(FAQ)} />
      <section className="border-b border-line">
        <div className="mx-auto grid max-w-6xl items-start gap-14 px-5 pb-20 pt-14 sm:px-8 sm:pt-20 lg:grid-cols-[1.05fr_1fr] lg:gap-16">
          <div className="lg:pt-6">
            <h1 className="max-w-[16ch] text-[2.75rem] leading-[1.08] sm:text-[3.6rem]">Your next clients, found and written to while you work.</h1>
            <p className="mt-6 max-w-[52ch] text-[18px] text-muted">
              AdxLead finds businesses that need what you sell, checks each one, and writes them a short, specific email from your own mailbox. It sorts the replies and sends your proposal with a payment link. You decide how much it does without asking.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/contact" className={btn}>Request access</Link>
              <Link href="/features" className={btnGhost}>How it works</Link>
            </div>
            <p className="mt-6 text-[14px] text-muted">For developer and IT services companies, web, marketing and AI automation agencies, and anyone selling to businesses by email.</p>
          </div>
          <HeroLetter />
        </div>
      </section>

      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
          <h2 className="max-w-[24ch] text-[2.25rem]">One lead, from a search to a payment</h2>
          <p className="mt-4 max-w-[60ch] text-[17px] text-muted">What a normal week looks like once a campaign is running. You can step in at any point.</p>
          <ol className="mt-12 grid gap-px overflow-hidden rounded-lg border border-line bg-line md:grid-cols-5">
            {WEEK.map(([when, what], i) => (
              <li key={when} className="bg-white p-6">
                <p className="num text-[14px] text-lav-ink">{i + 1}. {when}</p>
                <p className="mt-3 text-[15px]">{what}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="border-b border-line">
        <div className="mx-auto grid max-w-6xl gap-12 px-5 py-20 sm:px-8 lg:grid-cols-[1fr_1.4fr]">
          <div>
            <h2 className="max-w-[18ch] text-[2.25rem]">Built for people who sell to businesses</h2>
            <p className="mt-4 max-w-[45ch] text-[17px] text-muted">Each kind of business looks for different signs of need, so each campaign gets its own playbook: who to look for, what to check, what to say first.</p>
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
            <h2 className="max-w-[16ch] text-[2.25rem]">It works on its own. It doesn&apos;t act behind your back.</h2>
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

      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
          <div className="mb-10 flex flex-wrap items-end justify-between gap-4">
            <h2 className="text-[2.25rem]">Pricing</h2>
            <Link href="/pricing" className="text-[16px] text-lav-ink underline underline-offset-4">Compare plans in detail</Link>
          </div>
          <PricingTable compact />
        </div>
      </section>

      <section>
        <div className="mx-auto grid max-w-6xl gap-10 px-5 py-20 sm:px-8 lg:grid-cols-[1fr_1.6fr]">
          <h2 className="text-[2.25rem]">Questions people ask first</h2>
          <div className="divide-y divide-line border-y border-line">
            {FAQ.map(([q, a]) => (
              <details key={q} className="group py-5">
                <summary className="flex cursor-pointer list-none items-start justify-between gap-4 text-[17px] font-medium">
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
