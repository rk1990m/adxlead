import Link from "next/link";
import { CtaBand, PageIntro } from "./chrome";
import { TOOLS } from "./tools-list";
import { JsonLd, breadcrumbs } from "./schema";

/** Layout for one free tool: intro, the tool, plain explanations, FAQ, the other tools. */
export function ToolPage({ slug, title, intro, tool, sections, faq }: {
  slug: string; title: string; intro: React.ReactNode; tool: React.ReactNode;
  sections: [string, React.ReactNode][]; faq: [string, string][];
}) {
  const others = TOOLS.filter((t) => t.slug !== slug);
  const ld = {
    "@context": "https://schema.org",
    "@graph": [
      { "@type": "WebApplication", name: title, url: `https://adxlead.com/tools/${slug}`, applicationCategory: "BusinessApplication",
        operatingSystem: "Any", offers: { "@type": "Offer", price: "0", priceCurrency: "USD" } },
      { "@type": "FAQPage", mainEntity: faq.map(([q, a]) => ({ "@type": "Question", name: q, acceptedAnswer: { "@type": "Answer", text: a } })) },
    ],
  };
  return (
    <>
      <JsonLd data={ld} />
      <JsonLd data={breadcrumbs([["Home", "/"], ["Free tools", "/tools"], [title, `/tools/${slug}`]])} />
      <PageIntro title={title}>{intro}</PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto max-w-4xl px-5 py-12 sm:px-8">{tool}</div>
      </section>
      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8">
          <dl className="divide-y divide-line border-y border-line">
            {sections.map(([t, d]) => (
              <div key={t} className="grid gap-2 py-7 md:grid-cols-[18rem_1fr] md:gap-10">
                <dt className="text-[18px] font-medium">{t}</dt>
                <dd className="prose-site max-w-[66ch] text-[16px] text-muted [&>p:first-child]:mt-0">{d}</dd>
              </div>
            ))}
          </dl>
          <h2 className="mt-14 text-[1.75rem]">Questions</h2>
          <div className="mt-4 divide-y divide-line border-y border-line">
            {faq.map(([q, a]) => (
              <details key={q} className="group py-5">
                <summary className="cursor-pointer list-none text-[17px] font-medium marker:hidden">{q}</summary>
                <p className="mt-2 max-w-[66ch] text-[16px] text-muted">{a}</p>
              </details>
            ))}
          </div>
          <h2 className="mt-14 text-[1.75rem]">More free tools</h2>
          <ul className="mt-4 divide-y divide-line border-y border-line">
            {others.map((t) => (
              <li key={t.slug}>
                <Link href={`/tools/${t.slug}`} className="group block py-5">
                  <span className="block text-[17px] font-medium group-hover:text-lav-ink">{t.name}</span>
                  <span className="mt-1 block text-[15px] text-muted">{t.summary}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </section>
      <CtaBand title="Find clients and email them from a domain that's ready"
        text="AdxLead finds your buyers, checks your mailboxes and follows up until they reply." />
    </>
  );
}
