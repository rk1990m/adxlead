import Link from "next/link";
import { CtaBand, PageIntro } from "@/components/site/chrome";
import { pageMeta } from "@/components/site/meta";
import { JsonLd, breadcrumbs } from "@/components/site/schema";
import { GROUPS, TEMPLATES } from "@/components/site/templates-data";

export const metadata = pageMeta({
  title: "Free cold email and sales reply templates",
  description: "26 free B2B email templates: cold emails for agencies, inbound lead replies, proposal follow-ups and objection handlers. Copy them, or send them with AdxLead.",
  path: "/templates",
});

export default function Templates() {
  return (
    <>
      <JsonLd data={breadcrumbs([["Home", "/"], ["Templates", "/templates"]])} />
      <PageIntro title="Free B2B sales email templates">
        <p>Short, honest emails for every step of a sale: the first cold email, the answer to an inbound lead, the proposal follow-up and the reply to a price or NDA question. Copy any of them, or let AdxLead personalise and send them for you.</p>
      </PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl space-y-14 px-5 py-14 sm:px-8">
          {(Object.keys(GROUPS) as (keyof typeof GROUPS)[]).map((g) => (
            <div key={g}>
              <h2 className="text-[1.75rem]">{GROUPS[g].title}</h2>
              <p className="mt-1 text-[16px] text-muted">{GROUPS[g].about}</p>
              <ul className="mt-5 divide-y divide-line border-y border-line">
                {TEMPLATES.filter((t) => t.group === g).map((t) => (
                  <li key={t.slug}>
                    <Link href={`/templates/${t.slug}`} className="group grid gap-1 py-4 sm:grid-cols-[1fr_16rem] sm:gap-6">
                      <span className="text-[17px] font-medium group-hover:text-lav-ink">{t.title}</span>
                      <span className="text-[14px] text-muted">{t.for}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>
      <CtaBand title="Personalise and send these automatically" text="AdxLead fills each template from what it found about the company, sends it from your mailbox and follows up, with every email waiting for your approval at first." />
    </>
  );
}
