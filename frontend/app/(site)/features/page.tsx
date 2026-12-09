import Link from "next/link";
import { Check } from "lucide-react";
import { CtaBand, PageIntro } from "@/components/site/chrome";
import { btn, btnGhost } from "@/components/site/styles";
import { FAQ, FEATURES, INBOUND_FEATURES, SALES_PLAN } from "@/components/site/content";
import { pageMeta } from "@/components/site/meta";
import { VideoSlot } from "@/components/site/video";
import { JsonLd, breadcrumbs, faqPage, softwareApp } from "@/components/site/schema";

export const metadata = pageMeta({
  title: "Features: outbound and inbound AI sales agent",
  description: "Find B2B leads, write cold emails from your own mailbox, answer inbound form and email leads in minutes, and close with proposals and payment links.",
  path: "/features",
});

type Step = { id: string; title: string; text: string; points: string[] };

function Steps({ steps, label }: { steps: Step[]; label: string }) {
  return (
    <>
      {steps.map((f, i) => (
        <section key={f.id} id={f.id} className="scroll-mt-32 border-b border-line">
          <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 sm:px-8 lg:grid-cols-[1fr_1fr]">
            <div>
              <p className="text-[15px] text-lav-ink">{label}, step {i + 1} of {steps.length}</p>
              <h3 className="mt-2 text-[2rem]">{f.title}</h3>
              <p className="mt-4 max-w-[52ch] text-[17px] text-muted">{f.text}</p>
            </div>
            <ul className="space-y-3 self-center border-l-2 border-lav pl-6 text-[16px]">
              {f.points.map((p) => <li key={p} className="flex gap-3"><Check className="mt-1 size-4 shrink-0 text-lav-ink" aria-hidden />{p}</li>)}
            </ul>
          </div>
        </section>
      ))}
    </>
  );
}

const FEATURE_FAQ = FAQ.filter(([q]) => /What is AdxLead|inbound|email people|come from/.test(q));

export default function Features() {
  return (
    <>
      <JsonLd data={softwareApp()} />
      <JsonLd data={faqPage(FEATURE_FAQ)} />
      <JsonLd data={breadcrumbs([["Home", "/"], ["Features", "/features"]])} />
      <PageIntro title="An outbound and inbound AI sales agent, from first email to payment"
        actions={<><a href="/signup" className={btn}>Start free trial</a><Link href="/pricing" className={btnGhost}>See pricing</Link></>}>
        Two engines share one pipeline. The outbound agent finds buyers and writes to them. The inbound agent answers people who contact you first. Both hand over to the same proposal and payment step, and you can step in anywhere.
      </PageIntro>
      <nav aria-label="Sections" className="sticky top-16 z-30 border-b border-line bg-paper/95">
        <ul className="mx-auto flex max-w-6xl gap-1 overflow-x-auto px-5 py-2 text-[15px] sm:px-8">
          <li><a href="#sales-plan" className="block min-h-11 whitespace-nowrap rounded-md px-3 py-2.5 font-medium hover:text-lav-ink">Sales plan</a></li>
          <li><a href="#outbound" className="block min-h-11 whitespace-nowrap rounded-md px-3 py-2.5 font-medium hover:text-lav-ink">Outbound</a></li>
          {FEATURES.map((f) => <li key={f.id}><a href={`#${f.id}`} className="block min-h-11 whitespace-nowrap rounded-md px-3 py-2.5 text-muted hover:text-ink">{f.title}</a></li>)}
          <li><a href="#inbound" className="block min-h-11 whitespace-nowrap rounded-md px-3 py-2.5 font-medium hover:text-lav-ink">Inbound</a></li>
          {INBOUND_FEATURES.map((f) => <li key={f.id}><a href={`#${f.id}`} className="block min-h-11 whitespace-nowrap rounded-md px-3 py-2.5 text-muted hover:text-ink">{f.title}</a></li>)}
        </ul>
      </nav>

      <section id="sales-plan" className="scroll-mt-32 border-b border-line">
        <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 sm:px-8 lg:grid-cols-[1fr_1fr]">
          <div>
            <h2 className="text-[2rem]">Sales plan: {SALES_PLAN.title.toLowerCase()}</h2>
            <p className="mt-4 max-w-[52ch] text-[17px] text-muted">{SALES_PLAN.text}</p>
            <p className="mt-4 max-w-[52ch] text-[15px] text-muted">{SALES_PLAN.limits} <Link href="/help/sales-plan" className="text-lav-ink underline underline-offset-4">Set up your sales plan</Link>.</p>
          </div>
          <ul className="space-y-3 self-center border-l-2 border-lav pl-6 text-[16px]">
            {SALES_PLAN.points.map((p) => <li key={p} className="flex gap-3"><Check className="mt-1 size-4 shrink-0 text-lav-ink" aria-hidden />{p}</li>)}
          </ul>
        </div>
      </section>

      <section id="outbound" className="scroll-mt-32 border-b border-line bg-white">
        <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8">
          <h2 className="text-[2.25rem]">Outbound engine: B2B lead finder and cold email software</h2>
          <p className="mt-3 max-w-[62ch] text-[17px] text-muted">Six steps for every lead, from a search to a payment. <Link href="/outbound-sales-agent" className="text-lav-ink underline underline-offset-4">Read more about the outbound sales agent</Link>.</p>
        </div>
      </section>
      <Steps steps={FEATURES} label="Outbound" />

      <section id="inbound" className="scroll-mt-32 border-b border-line bg-white">
        <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8">
          <h2 className="text-[2.25rem]">Inbound engine: lead qualification and fast replies</h2>
          <p className="mt-3 max-w-[62ch] text-[17px] text-muted">Four steps for people who contact you first. <Link href="/inbound-sales-agent" className="text-lav-ink underline underline-offset-4">Read more about the inbound sales agent</Link>.</p>
        </div>
      </section>
      <Steps steps={INBOUND_FEATURES} label="Inbound" />

      <VideoSlot slot="features" className="mx-auto max-w-4xl px-5 py-14 sm:px-8" />
      <section className="border-b border-line bg-white">
        <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8">
          <h2 className="text-[2rem]">And around it</h2>
          <dl className="mt-8 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
            {[
              ["Campaigns", "One per offer or website, each with its own buyers, mailboxes, prices and payment method."],
              ["Hot leads email", "Replies, proposals and payment emails go from a person's address on your main domain. With several people, new hot leads are shared between them."],
              ["Today", "One screen with what needs you: emails to approve, replies to answer, proposals to send."],
              ["Reports", "Which source brings replies, meetings and won deals, who buys from you, and a weekly summary email."],
              ["Booking and calendar", "Your own booking page or link, reminders before each call, and a short brief on the lead an hour before."],
              ["Data requests", "Delete a person everywhere in one step. They are never added back."],
            ].map(([t, d]) => (
              <div key={t} className="border-t border-line pt-4">
                <dt className="text-[17px] font-medium">{t}</dt>
                <dd className="mt-1.5 text-[15px] text-muted">{d}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section className="border-b border-line">
        <div className="mx-auto max-w-3xl px-5 py-16 sm:px-8">
          <h2 className="text-[1.75rem]">Questions about features</h2>
          <div className="mt-4 divide-y divide-line border-y border-line">
            {FEATURE_FAQ.map(([q, a]) => (
              <details key={q} className="py-5">
                <summary className="min-h-12 cursor-pointer list-none text-[17px] font-medium">{q}</summary>
                <p className="mt-2 text-[16px] text-muted">{a}</p>
              </details>
            ))}
          </div>
        </div>
      </section>
      <CtaBand />
    </>
  );
}
