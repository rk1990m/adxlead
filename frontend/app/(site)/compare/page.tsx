import Link from "next/link";
import { CtaBand, PageIntro } from "@/components/site/chrome";
import { COMPARES } from "@/components/site/compare-data";
import { pageMeta } from "@/components/site/meta";
import { JsonLd, breadcrumbs } from "@/components/site/schema";
import { StackCompare } from "@/components/site/stack-compare";

export const metadata = pageMeta({
  title: "Compare AdxLead with other AI sales tools",
  description: "How AdxLead compares with 11x, Artisan and an Apollo + Instantly stack on price, mailboxes, inbound leads, proposals and payment links, from their own pages.",
  path: "/compare",
});

export default function CompareIndex() {
  return (
    <>
      <JsonLd data={breadcrumbs([["Home", "/"], ["Compare", "/compare"]])} />
      <PageIntro title="Compare AdxLead with other AI sales tools">
        <p>Side-by-side comparisons built from each vendor&apos;s own public pages. Where a vendor doesn&apos;t publish something, we say so instead of guessing.</p>
      </PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8">
          <ul className="divide-y divide-line border-y border-line">
            {COMPARES.map((c) => (
              <li key={c.slug}>
                <Link href={`/compare/${c.slug}`} className="group block py-5">
                  <span className="block text-[18px] font-medium group-hover:text-lav-ink">AdxLead vs {c.name}</span>
                  <span className="mt-1 block text-[15px] text-muted">{c.description}</span>
                </Link>
              </li>
            ))}
          </ul>
          <h2 className="mb-6 mt-14 text-center text-[1.75rem]">AdxLead vs a tool stack vs an enterprise AI SDR</h2>
          <StackCompare />
        </div>
      </section>
      <CtaBand />
    </>
  );
}
