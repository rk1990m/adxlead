import Link from "next/link";
import { CtaBand, PageIntro } from "./chrome";
import { btn, btnGhost } from "./styles";
import { JsonLd, breadcrumbs, faqPage } from "./schema";

export type LandingSection = { h2: string; body: React.ReactNode; id?: string };

/** A long-form landing page: one H1, prose sections with H2s, a FAQ (FAQPage JSON-LD) and breadcrumbs.
 *  Used by the agent, proposal, agency and comparison pages. */
export function LandingPage({ title, intro, crumbs, sections, faq, cta, extra }: {
  title: string; intro: React.ReactNode; crumbs: [string, string][]; sections: LandingSection[];
  faq: [string, string][]; cta?: { title: string; text: string }; extra?: React.ReactNode;
}) {
  return (
    <>
      <JsonLd data={breadcrumbs([["Home", "/"], ...crumbs])} />
      {faq.length > 0 && <JsonLd data={faqPage(faq)} />}
      <PageIntro title={title} actions={<><a href="/signup" className={btn}>Start free trial</a><Link href="/pricing" className={btnGhost}>See pricing</Link></>}>
        {intro}
      </PageIntro>
      <article className="border-b border-line">
        <div className="mx-auto max-w-3xl px-5 py-14 sm:px-8">
          {sections.map((s) => (
            <section key={s.h2} id={s.id} className="mt-12 first:mt-0">
              <h2 className="text-[1.85rem]">{s.h2}</h2>
              <div className="prose-site mt-4 space-y-4 text-[17px] leading-[1.7] text-ink/90">{s.body}</div>
            </section>
          ))}
        </div>
      </article>
      {extra}
      {faq.length > 0 && (
        <section className="border-b border-line">
          <div className="mx-auto max-w-3xl px-5 py-14 sm:px-8">
            <h2 className="text-[1.85rem]">Questions</h2>
            <div className="mt-4 divide-y divide-line border-y border-line">
              {faq.map(([q, a]) => (
                <details key={q} className="py-5">
                  <summary className="min-h-12 cursor-pointer list-none text-[17px] font-medium">{q}</summary>
                  <p className="mt-2 text-[16px] text-muted">{a}</p>
                </details>
              ))}
            </div>
          </div>
        </section>
      )}
      <CtaBand {...(cta || {})} />
    </>
  );
}
