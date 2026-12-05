import type { Metadata } from "next";
import Link from "next/link";
import { CtaBand, PageIntro } from "@/components/site/chrome";
import { POSTS } from "@/components/site/blog";

export const metadata: Metadata = {
  title: "AdxLead blog: cold email, deliverability and finding clients",
  description: "Practical guides on cold email follow-ups, SPF, DKIM and DMARC, Google Postmaster Tools and getting more clients for your agency.",
  alternates: { canonical: "/blog" },
};


export default function Blog() {
  const posts = [...POSTS].sort((a, b) => b.date.localeCompare(a.date));
  return (
    <>
      <PageIntro title="Blog">Plain guides on cold email, staying out of spam and finding your next clients.</PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8">
          <ul className="divide-y divide-line border-y border-line">
            {posts.map((p) => (
              <li key={p.slug}>
                <Link href={`/blog/${p.slug}`} className="group grid gap-1 py-7 md:grid-cols-[1fr_11rem] md:gap-10">
                  <span>
                    <span className="block text-[20px] font-medium group-hover:text-lav-ink">{p.title}</span>
                    <span className="mt-1 block max-w-[66ch] text-[16px] text-muted">{p.description}</span>
                  </span>
                  <span className="text-[14px] text-muted md:text-right">{new Date(p.date + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" })}, {p.minutes} min read</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </section>
      <CtaBand />
    </>
  );
}
