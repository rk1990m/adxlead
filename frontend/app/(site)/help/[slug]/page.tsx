import { pageMeta } from "@/components/site/meta";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { GUIDES } from "@/components/site/content";
import { Md } from "@/components/site/md";
import { JsonLd, breadcrumbs } from "@/components/site/schema";

export function generateStaticParams() {
  return GUIDES.map((g) => ({ slug: g.slug }));
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const { slug } = await params;
  const g = GUIDES.find((x) => x.slug === slug);
  return g ? pageMeta({ title: g.title, description: g.summary.length > 110 ? g.summary : `${g.summary} A step-by-step guide from the AdxLead help centre, about ${g.minutes} minutes.`, path: `/help/${g.slug}` }) : {};
}

export default async function Guide({ params }: { params: Promise<{ slug: string }> }) {
  const slug = (await params).slug;
  const i = GUIDES.findIndex((x) => x.slug === slug);
  if (i < 0) notFound();
  const g = GUIDES[i];
  const nextG = GUIDES[i + 1];
  return (
    <article className="mx-auto max-w-3xl px-5 py-14 sm:px-8">
      <JsonLd data={breadcrumbs([["Home", "/"], ["Help centre", "/help"], [g.title, `/help/${g.slug}`]])} />
      <nav aria-label="Breadcrumb" className="text-[14px] text-muted"><Link href="/help" className="hover:text-ink">Help centre</Link></nav>
      <h1 className="mt-3 text-[2.25rem]">{g.title}</h1>
      <p className="mt-3 text-[18px] text-muted">{g.summary} <span className="text-[15px]">({g.minutes} min read)</span></p>
      <div className="prose-site mt-8 border-t border-line pt-4 text-[17px]"><Md text={g.body} /></div>
      <div className="mt-12 flex flex-wrap justify-between gap-4 border-t border-line pt-6 text-[16px]">
        <Link href="/help" className="text-lav-ink underline underline-offset-4">All guides</Link>
        {nextG && <Link href={`/help/${nextG.slug}`} className="text-lav-ink underline underline-offset-4">Next: {nextG.title}</Link>}
      </div>
    </article>
  );
}
