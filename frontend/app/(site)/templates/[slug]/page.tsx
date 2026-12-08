import Link from "next/link";
import { notFound } from "next/navigation";
import { CtaBand } from "@/components/site/chrome";
import { CopyButton } from "@/components/site/copy-button";
import { pageMeta } from "@/components/site/meta";
import { JsonLd, breadcrumbs } from "@/components/site/schema";
import { btn } from "@/components/site/styles";
import { GROUPS, TEMPLATES } from "@/components/site/templates-data";

export function generateStaticParams() {
  return TEMPLATES.map((t) => ({ slug: t.slug }));
}

const desc = (t: (typeof TEMPLATES)[number]) => {
  const d = `Free ${GROUPS[t.group].title.toLowerCase().replace(/s$/, "")} template: ${t.title.split(": ").pop()}. ${t.when} Copy it, or let AdxLead personalise and send it.`;
  return d.length > 160 ? d.slice(0, 157).replace(/\s+\S*$/, "") + "..." : d;
};

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const t = TEMPLATES.find((x) => x.slug === slug);
  if (!t) return {};
  const full = `${t.title} (email template)`;
  const title = full.length <= 50 ? full : t.title.length <= 50 ? t.title : t.title.slice(0, 50).replace(/\s+\S*$/, "");
  return pageMeta({ title, description: desc(t), path: `/templates/${t.slug}` });
}

export default async function TemplatePage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const t = TEMPLATES.find((x) => x.slug === slug);
  if (!t) notFound();
  const text = `Subject: ${t.subject}\n\n${t.body}`;
  const related = TEMPLATES.filter((x) => x.group === t.group && x.slug !== t.slug).slice(0, 4);
  return (
    <>
      <JsonLd data={breadcrumbs([["Home", "/"], ["Templates", "/templates"], [t.title, `/templates/${t.slug}`]])} />
      <article className="mx-auto max-w-3xl px-5 py-14 sm:px-8">
        <nav aria-label="Breadcrumb" className="text-[14px] text-muted"><Link href="/templates" className="hover:text-ink">Templates</Link> / {GROUPS[t.group].title}</nav>
        <h1 className="mt-3 text-[2.1rem] sm:text-[2.5rem]">{t.title}</h1>
        <p className="mt-3 text-[17px] text-muted"><strong className="font-medium text-ink">For:</strong> {t.for}. <strong className="font-medium text-ink">When:</strong> {t.when}</p>
        <div className="mt-8 rounded-lg border border-line bg-white">
          <p className="border-b border-line px-5 py-3 text-[15px]"><span className="text-muted">Subject:</span> {t.subject}</p>
          <pre className="letter whitespace-pre-wrap px-5 py-5 font-[inherit] text-[16.5px] leading-[1.65]">{t.body}</pre>
        </div>
        <div className="mt-4 flex flex-wrap gap-3">
          <CopyButton text={text} event={{ template: t.slug }} />
          <a href="/signup" className={btn}>Personalise and send this with AdxLead</a>
        </div>
        <p className="mt-3 text-[14px] text-muted">Replace every {"{placeholder}"} with something true before you send. Add your postal address and a line to opt out to every cold email.</p>
        <h2 className="mt-12 text-[1.6rem]">Tips</h2>
        <ul className="mt-3 list-disc space-y-2 pl-5 text-[16px]">{t.tips.map((x) => <li key={x}>{x}</li>)}</ul>
        <h2 className="mt-12 text-[1.6rem]">Before you send</h2>
        <p className="mt-3 text-[16px]">Paste your version into the free <Link href="/tools/email-spam-checker" className="text-lav-ink underline underline-offset-4">email spam checker</Link>, and read our guide to <Link href="/blog/cold-email-follow-up" className="text-lav-ink underline underline-offset-4">cold email follow-up</Link>. AdxLead&apos;s <Link href={t.group === "inbound" ? "/inbound-sales-agent" : "/outbound-sales-agent"} className="text-lav-ink underline underline-offset-4">{t.group === "inbound" ? "inbound" : "outbound"} sales agent</Link> fills templates like this from what it found about each company.</p>
        {related.length > 0 && <>
          <h2 className="mt-12 text-[1.6rem]">More {GROUPS[t.group].title.toLowerCase()}</h2>
          <ul className="mt-3 space-y-2 text-[16px]">{related.map((r) => <li key={r.slug}><Link href={`/templates/${r.slug}`} className="text-lav-ink underline underline-offset-4">{r.title}</Link></li>)}</ul>
        </>}
      </article>
      <CtaBand title="Send this to the right people, automatically" text="AdxLead finds businesses with a real reason to hear from you, fills the template from their website, and follows up from your mailbox." />
    </>
  );
}
