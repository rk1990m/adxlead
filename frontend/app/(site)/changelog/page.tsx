import { CtaBand, PageIntro } from "@/components/site/chrome";
import { CHANGES } from "@/components/site/changelog-data";
import { pageMeta } from "@/components/site/meta";
import { JsonLd, breadcrumbs } from "@/components/site/schema";

export const metadata = pageMeta({
  title: "Changelog: what's new in AdxLead",
  description: "What changed in AdxLead and when: new features for the outbound and inbound sales agents, safety improvements, integrations and free tools, newest first.",
  path: "/changelog",
});

const fmt = (d: string) => new Date(d + "T00:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

export default function Changelog() {
  return (
    <>
      <JsonLd data={breadcrumbs([["Home", "/"], ["Changelog", "/changelog"]])} />
      <PageIntro title="Changelog"><p>What we shipped, newest first.</p></PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto max-w-3xl px-5 py-14 sm:px-8">
          {CHANGES.map((c) => (
            <article key={c.date} className="border-t border-line py-8 first:border-t-0 first:pt-0">
              <p className="text-[14px] text-muted"><time dateTime={c.date}>{fmt(c.date)}</time></p>
              <h2 className="mt-1 text-[1.5rem]">{c.title}</h2>
              <ul className="mt-4 list-disc space-y-2 pl-5 text-[16px]">{c.items.map((i) => <li key={i}>{i}</li>)}</ul>
            </article>
          ))}
        </div>
      </section>
      <CtaBand />
    </>
  );
}
