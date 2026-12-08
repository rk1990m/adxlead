import Link from "next/link";
import { notFound } from "next/navigation";
import { INTEGRATIONS } from "@/components/site/integrations-data";
import { LandingPage } from "@/components/site/landing";
import { pageMeta } from "@/components/site/meta";

export function generateStaticParams() {
  return INTEGRATIONS.map((i) => ({ slug: i.slug }));
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const i = INTEGRATIONS.find((x) => x.slug === slug);
  return i ? pageMeta({ title: i.title, description: i.description, path: `/integrations/${i.slug}` }) : {};
}

export default async function IntegrationPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const i = INTEGRATIONS.find((x) => x.slug === slug);
  if (!i) notFound();
  return (
    <LandingPage
      title={i.title}
      crumbs={[["Integrations", "/integrations"], [i.name, `/integrations/${i.slug}`]]}
      intro={<p>{i.summary}</p>}
      faq={i.faq}
      sections={[...i.sections.map((s) => ({ h2: s.h2, body: <>
        {s.paras.map((p) => <p key={p.slice(0, 40)}>{p}</p>)}
        {s.list && <ul className="list-disc space-y-1.5 pl-5">{s.list.map((l) => <li key={l}>{l}</li>)}</ul>}
      </> })), { h2: "Related", body: <ul className="list-disc space-y-1.5 pl-5">
        {i.links.map(([t, h]) => <li key={h}><Link href={h}>{t}</Link></li>)}
        <li><Link href="/integrations">All integrations</Link></li>
      </ul> }]}
    />
  );
}
