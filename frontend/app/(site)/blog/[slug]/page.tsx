import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { POSTS } from "@/components/site/blog";
import { CtaBand } from "@/components/site/chrome";
import { Md } from "@/components/site/md";
import { JsonLd, breadcrumbs, faqPage } from "@/components/site/schema";
import { BlogCover } from "@/components/site/blog-cover";

const fmtDate = (d: string) => new Date(d + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

export function generateStaticParams() {
  return POSTS.map((p) => ({ slug: p.slug }));
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const { slug } = await params;
  const p = POSTS.find((x) => x.slug === slug);
  return p ? { title: { absolute: p.seo || p.title }, description: p.description, alternates: { canonical: `/blog/${p.slug}` },
    openGraph: { type: "article", title: p.title, description: p.description, publishedTime: p.date, siteName: "AdxLead", url: `/blog/${p.slug}`,
      images: [{ url: "/og.png", width: 1200, height: 630, alt: "AdxLead" }] },
    twitter: { card: "summary_large_image", title: p.title, description: p.description, images: ["/og.png"] } } : {};
}

export default async function PostPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const p = POSTS.find((x) => x.slug === slug);
  if (!p) notFound();
  const others = POSTS.filter((x) => x.slug !== p.slug).slice(0, 3);
  const ld = { "@context": "https://schema.org", "@type": "BlogPosting", headline: p.title, description: p.description,
    datePublished: p.date, dateModified: p.date, url: `https://adxlead.com/blog/${p.slug}`,
    author: { "@id": "https://adxlead.com/#org" }, publisher: { "@id": "https://adxlead.com/#org" },
    image: "https://adxlead.com/og.png", mainEntityOfPage: `https://adxlead.com/blog/${p.slug}` };
  return (
    <>
      <JsonLd data={ld} />
      <JsonLd data={breadcrumbs([["Home", "/"], ["Blog", "/blog"], [p.title, `/blog/${p.slug}`]])} />
      {p.faq && p.faq.length > 0 && <JsonLd data={faqPage(p.faq)} />}
      <article className="mx-auto max-w-3xl px-5 py-14 sm:px-8">
        <nav aria-label="Breadcrumb" className="text-[14px] text-muted"><Link href="/blog" className="hover:text-ink">Blog</Link></nav>
        <h1 className="mt-3 text-[2.25rem] sm:text-[2.6rem]">{p.title}</h1>
        <p className="mt-3 text-[15px] text-muted">By the AdxLead team, <time dateTime={p.date}>{fmtDate(p.date)}</time>, {p.minutes} min read</p>
        <div className="mt-8"><BlogCover title={p.title} kicker={p.kicker || "AdxLead blog"} /></div>
        <div className="prose-site mt-8 border-t border-line pt-4 text-[17px]"><Md text={p.body} /></div>
        {p.faq && p.faq.length > 0 && (
          <section className="mt-12 border-t border-line pt-6">
            <h2 className="text-[1.6rem]">Questions</h2>
            <div className="mt-3 divide-y divide-line border-y border-line">
              {p.faq.map(([q, a]) => (
                <details key={q} className="py-4">
                  <summary className="min-h-12 cursor-pointer list-none text-[17px] font-medium">{q}</summary>
                  <p className="mt-2 text-[16px] text-muted">{a}</p>
                </details>
              ))}
            </div>
          </section>
        )}
        {others.length > 0 && (
          <div className="mt-14 border-t border-line pt-6">
            <h2 className="text-[1.4rem]">More from the blog</h2>
            <ul className="mt-3 space-y-2 text-[16px]">
              {others.map((o) => <li key={o.slug}><Link href={`/blog/${o.slug}`} className="text-lav-ink underline underline-offset-4">{o.title}</Link></li>)}
            </ul>
          </div>
        )}
      </article>
      <CtaBand />
    </>
  );
}
