import Link from "next/link";
import { notFound } from "next/navigation";
import { CtaBand } from "@/components/site/chrome";
import { TERMS } from "@/components/site/glossary-data";
import { pageMeta } from "@/components/site/meta";
import { JsonLd, breadcrumbs, faqPage } from "@/components/site/schema";

export function generateStaticParams() {
  return TERMS.map((t) => ({ slug: t.slug }));
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const t = TERMS.find((x) => x.slug === slug);
  return t ? pageMeta({ title: t.question || `What is ${t.term.toLowerCase()}?`, description: t.description, path: `/glossary/${t.slug}` }) : {};
}

export default async function TermPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const t = TERMS.find((x) => x.slug === slug);
  if (!t) notFound();
  const term = { "@context": "https://schema.org", "@type": "DefinedTerm", name: t.term, description: t.short,
    inDefinedTermSet: { "@type": "DefinedTermSet", name: "AdxLead glossary", url: "https://adxlead.com/glossary" } };
  return (
    <>
      <JsonLd data={term} />
      <JsonLd data={faqPage(t.faq)} />
      <JsonLd data={breadcrumbs([["Home", "/"], ["Glossary", "/glossary"], [t.term, `/glossary/${t.slug}`]])} />
      <article className="mx-auto max-w-3xl px-5 py-14 sm:px-8">
        <nav aria-label="Breadcrumb" className="text-[14px] text-muted"><Link href="/glossary" className="hover:text-ink">Glossary</Link></nav>
        <h1 className="mt-3 text-[2.25rem]">{t.question || `What is ${t.term.toLowerCase()}?`}</h1>
        <p className="mt-4 text-[19px] leading-relaxed"><strong className="font-semibold">{t.term}</strong> is {t.short.charAt(0).toLowerCase() + t.short.slice(1)}</p>
        <div className="prose-site mt-8 text-[17px] leading-[1.7]">
          {t.sections.map((s) => <section key={s.h2}><h2>{s.h2}</h2>{s.paras.map((p) => <p key={p.slice(0, 30)}>{p}</p>)}</section>)}
          <h2>Questions</h2>
          {t.faq.map(([q, a]) => <div key={q}><h3>{q}</h3><p>{a}</p></div>)}
          <h2>Related</h2>
          <ul>{t.links.map(([l, h]) => <li key={h}><Link href={h}>{l}</Link></li>)}<li><Link href="/glossary">All terms</Link></li></ul>
        </div>
      </article>
      <CtaBand />
    </>
  );
}
