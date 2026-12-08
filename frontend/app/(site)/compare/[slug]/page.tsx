import Link from "next/link";
import { notFound } from "next/navigation";
import { CHECKED, COMPARES } from "@/components/site/compare-data";
import { LandingPage } from "@/components/site/landing";
import { pageMeta } from "@/components/site/meta";
import { MicroOffer } from "@/components/site/micro-offer";
import { VideoSlot } from "@/components/site/video";

export function generateStaticParams() {
  return COMPARES.map((c) => ({ slug: c.slug }));
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const c = COMPARES.find((x) => x.slug === slug);
  return c ? pageMeta({ title: c.title, description: c.description, path: `/compare/${c.slug}` }) : {};
}

export default async function ComparePage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const c = COMPARES.find((x) => x.slug === slug);
  if (!c) notFound();
  const table = (
    <section className="border-b border-line">
      <div className="mx-auto max-w-4xl px-5 py-14 sm:px-8">
        <h2 className="text-center text-[1.85rem]">AdxLead vs {c.name} at a glance</h2>
        <div className="mt-8 overflow-x-auto rounded-lg border border-line bg-white">
          <table className="w-full min-w-[600px] text-[15px]">
            <caption className="sr-only">AdxLead compared with {c.them}</caption>
            <thead><tr className="border-b border-line">
              <th scope="col" className="px-4 py-3.5 text-left font-medium text-muted"><span className="sr-only">What</span></th>
              <th scope="col" className="bg-post-tint/60 px-4 py-3.5 text-center font-semibold">AdxLead</th>
              <th scope="col" className="px-4 py-3.5 text-center font-semibold">{c.them}</th>
            </tr></thead>
            <tbody className="divide-y divide-line">
              {c.rows.map(([what, us, them]) => (
                <tr key={what}>
                  <th scope="row" className="px-4 py-3.5 text-left align-top font-medium">{what}</th>
                  <td className="bg-post-tint/60 px-4 py-3.5 text-center align-top">{us}</td>
                  <td className="px-4 py-3.5 text-center align-top text-muted">{them}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-[13px] text-muted">
          {c.name} details from {c.sources.map(([t, u], i) => <span key={u}><a href={u} rel="nofollow noopener" target="_blank" className="underline underline-offset-2">{t}</a>{i < c.sources.length - 1 ? ", " : ""}</span>)}, checked {CHECKED}. Prices change; check their page before you decide.
        </p>
      </div>
    </section>
  );
  return (
    <LandingPage
      title={c.h1}
      crumbs={[["Compare", "/compare"], [`AdxLead vs ${c.name}`, `/compare/${c.slug}`]]}
      intro={<p>{c.intro}</p>}
      faq={c.faq}
      extra={<>{table}<VideoSlot slot="compare" className="mx-auto max-w-4xl px-5 py-10 sm:px-8" /><MicroOffer /></>}
      sections={[...c.sections.map((s) => ({ h2: s.h2, body: <>{s.paras.map((p) => <p key={p.slice(0, 40)}>{p}</p>)}</> })),
        { h2: "Try it on your own buyers", body: <p>Start a 14-day trial with your business email: up to 100 leads and 100 cold emails, with every email waiting for your approval. See <Link href="/features">every feature</Link> or <Link href="/pricing">compare plans</Link>.</p> }]}
    />
  );
}
