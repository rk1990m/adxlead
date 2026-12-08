import Link from "next/link";
import { CtaBand, PageIntro } from "@/components/site/chrome";
import { TERMS } from "@/components/site/glossary-data";
import { pageMeta } from "@/components/site/meta";
import { JsonLd, breadcrumbs } from "@/components/site/schema";

export const metadata = pageMeta({
  title: "B2B sales and email deliverability glossary",
  description: "Plain definitions of B2B sales and deliverability terms: speed to lead, AI SDR, email deliverability, inbound lead qualification, close rate and DMARC alignment.",
  path: "/glossary",
});

export default function Glossary() {
  return (
    <>
      <JsonLd data={breadcrumbs([["Home", "/"], ["Glossary", "/glossary"]])} />
      <PageIntro title="Glossary"><p>Short, plain definitions of the sales and email terms that come up when you sell to businesses.</p></PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8">
          <dl className="divide-y divide-line border-y border-line">
            {TERMS.map((t) => (
              <div key={t.slug} className="grid gap-1 py-5 sm:grid-cols-[16rem_1fr] sm:gap-6">
                <dt><Link href={`/glossary/${t.slug}`} className="text-[17px] font-medium hover:text-lav-ink">{t.term}</Link></dt>
                <dd className="text-[15px] text-muted">{t.short}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>
      <CtaBand />
    </>
  );
}
