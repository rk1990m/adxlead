import { CtaBand, PageIntro } from "./chrome";

/** A text page: intro + titled sections (definition-list style), used by Safety, Security, Agencies and legal pages. */
export function SectionsPage({ title, intro, sections, cta = true, note }: {
  title: string; intro: React.ReactNode; sections: [string, React.ReactNode][]; cta?: boolean; note?: React.ReactNode;
}) {
  return (
    <>
      <PageIntro title={title}>{intro}</PageIntro>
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
          {note && <p className="mt-8 max-w-[66ch] text-[14px] text-muted">{note}</p>}
        </div>
      </section>
      {cta && <CtaBand />}
    </>
  );
}
