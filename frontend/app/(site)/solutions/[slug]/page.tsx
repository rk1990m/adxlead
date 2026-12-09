import { pageMeta } from "@/components/site/meta";
import { JsonLd, breadcrumbs } from "@/components/site/schema";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { CtaBand, PageIntro } from "@/components/site/chrome";
import { btn, btnGhost } from "@/components/site/styles";
import { SOLUTIONS } from "@/components/site/content";

/** Meta description: whole words, at most 158 characters. */
const clip = (t: string) => (t.length <= 158 ? t : t.slice(0, 155).replace(/\s+\S*$/, "").replace(/[,;:]$/, "") + "...");

export function generateStaticParams() {
  return SOLUTIONS.map((s) => ({ slug: s.slug }));
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const { slug } = await params;
  const s = SOLUTIONS.find((x) => x.slug === slug);
  if (!s) return {};
  return pageMeta({ title: s.title, description: clip(s.intro), path: `/solutions/${s.slug}` });
}

export default async function SolutionPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const s = SOLUTIONS.find((x) => x.slug === slug);
  if (!s) notFound();
  const faqLd = { "@context": "https://schema.org", "@type": "FAQPage", mainEntity: s.faq.map(([q, a]) => ({ "@type": "Question", name: q, acceptedAnswer: { "@type": "Answer", text: a } })) };
  return (
    <>
      <JsonLd data={faqLd} />
      <JsonLd data={breadcrumbs([["Home", "/"], [s.menu, `/solutions/${s.slug}`]])} />
      <PageIntro title={s.headline} actions={<><a href="/signup" className={btn}>Start free trial</a><Link href="/pricing" className={btnGhost}>See pricing</Link></>}>
        <p>{s.intro}</p>
        <p className="mt-4 text-[16px]">For {s.buyers.charAt(0).toLowerCase() + s.buyers.slice(1)}</p>
      </PageIntro>

      <section className="border-b border-line">
        <div className="mx-auto grid max-w-6xl gap-12 px-5 py-16 sm:px-8 lg:grid-cols-2">
          <div>
            <h2 className="text-[1.75rem]">What it looks for</h2>
            <ul className="mt-6 divide-y divide-line border-y border-line text-[16px]">
              {s.signals.map((x) => <li key={x} className="py-3.5">{x}</li>)}
            </ul>
            <h2 className="mt-12 text-[1.75rem]">What the first email says</h2>
            <p className="mt-4 max-w-[52ch] text-[17px] text-muted">{s.angle}</p>
            <p className="mt-6 text-[15px] text-muted">Lead sources: {s.sources.join(", ")}.</p>
          </div>
          <figure>
            <div className="rounded-[3px] border border-line bg-white">
              <div className="space-y-1 border-b border-line px-6 py-4 text-[14px]">
                <p className="flex"><span className="w-16 shrink-0 text-muted">To</span><span>{s.example.to}</span></p>
                <p className="flex"><span className="w-16 shrink-0 text-muted">Subject</span><span>{s.example.subject}</span></p>
              </div>
              <div className="letter whitespace-pre-line px-6 py-5 text-[16.5px] leading-[1.6]">{s.example.body}</div>
            </div>
            <div className="ml-8 mt-4 rounded-[3px] border border-line bg-white px-5 py-4 sm:ml-14">
              <p className="text-[13px] text-muted">A reply like this goes to Inbox, sorted</p>
              <p className="letter mt-1 text-[16px]">{s.example.reply}</p>
            </div>
            <figcaption className="mt-3 text-[13px] text-muted">An example to show the style. Every real email is written from what was found about that company.</figcaption>
          </figure>
        </div>
      </section>

      {s.plan && (
        <section className="border-b border-line bg-white">
          <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 sm:px-8 lg:grid-cols-[1fr_1.6fr]">
            <div>
              <h2 className="text-[1.75rem]">How it finds your buyers</h2>
              <p className="mt-4 max-w-[44ch] text-[16px] text-muted">You add your website and describe your business in your own words. AdxLead drafts a sales plan, you correct it and approve it, and finding, checking, writing and replying follow that plan. <Link href="/help/sales-plan" className="text-lav-ink underline underline-offset-4">How to set up your sales plan</Link>.</p>
            </div>
            <figure>
              <dl className="divide-y divide-line border-y border-line">
                {s.plan.rows.map(([k, v]) => (
                  <div key={k} className="grid gap-1 py-3.5 sm:grid-cols-[11rem_1fr] sm:gap-6">
                    <dt className="text-[15px] font-medium">{k}</dt>
                    <dd className="text-[16px] text-muted">{v}</dd>
                  </div>
                ))}
              </dl>
              <figcaption className="mt-3 text-[13px] text-muted">{s.plan.label}</figcaption>
            </figure>
          </div>
        </section>
      )}

      {(s.goal || s.inbound || s.limits) && (
        <section className="border-b border-line">
          <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 sm:px-8 lg:grid-cols-3">
            {s.goal && <div><h2 className="text-[1.5rem]">The goal</h2><p className="mt-3 text-[16px] text-muted">{s.goal}</p></div>}
            {s.inbound && <div><h2 className="text-[1.5rem]">When buyers come to you</h2><p className="mt-3 text-[16px] text-muted">{s.inbound}</p></div>}
            {s.limits && (
              <div>
                <h2 className="text-[1.5rem]">What it doesn&apos;t do</h2>
                <ul className="mt-3 space-y-2 text-[16px] text-muted">{s.limits.map((x) => <li key={x}>{x}</li>)}</ul>
              </div>
            )}
          </div>
        </section>
      )}

      <section className="border-b border-line">
        <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 sm:px-8 lg:grid-cols-[1fr_1.6fr]">
          <h2 className="text-[1.75rem]">Questions</h2>
          <dl className="divide-y divide-line border-y border-line">
            {s.faq.map(([q, a]) => (
              <div key={q} className="py-5">
                <dt className="text-[17px] font-medium">{q}</dt>
                <dd className="mt-2 max-w-[62ch] text-[16px] text-muted">{a}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-12 sm:px-8">
          <h2 className="text-[15px] text-muted">Also built for</h2>
          <ul className="mt-3 flex flex-wrap gap-x-6 gap-y-2 text-[16px]">
            {SOLUTIONS.filter((x) => x.slug !== s.slug).map((x) => <li key={x.slug}><Link href={`/solutions/${x.slug}`} className="text-lav-ink underline underline-offset-4">{x.menu}</Link></li>)}
          </ul>
        </div>
      </section>
      <CtaBand />
    </>
  );
}
