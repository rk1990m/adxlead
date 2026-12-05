import type { Metadata } from "next";
import Link from "next/link";
import { PageIntro } from "@/components/site/chrome";
import { GUIDES } from "@/components/site/content";

export const metadata: Metadata = {
  title: { absolute: "AdxLead help centre: setup guides" },
  description: "Step-by-step guides: connect a mailbox, set up SPF, DKIM and DMARC, use your own link domain, create your first campaign, connect Mailchimp or Brevo.",
  alternates: { canonical: "/help" },
};

export default function Help() {
  return (
    <>
      <PageIntro title="Help centre">Setup guides in the order most people need them. Each one takes a few minutes.</PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8">
          <ol className="divide-y divide-line border-y border-line">
            {GUIDES.map((g, i) => (
              <li key={g.slug}>
                <Link href={`/help/${g.slug}`} className="group grid gap-1 py-6 sm:grid-cols-[3rem_1fr_7rem] sm:items-baseline">
                  <span className="num text-[15px] text-muted">{i + 1}</span>
                  <span>
                    <span className="block text-[18px] font-medium group-hover:text-lav-ink">{g.title}</span>
                    <span className="mt-1 block text-[15px] text-muted">{g.summary}</span>
                  </span>
                  <span className="text-[14px] text-muted sm:text-right">{g.minutes} min read</span>
                </Link>
              </li>
            ))}
          </ol>
          <p className="mt-8 text-[16px] text-muted">Stuck on something? <Link href="/contact" className="text-lav-ink underline underline-offset-4">Write to us</Link>.</p>
        </div>
      </section>
    </>
  );
}
