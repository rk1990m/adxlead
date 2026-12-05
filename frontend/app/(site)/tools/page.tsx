import type { Metadata } from "next";
import Link from "next/link";
import { CtaBand, PageIntro } from "@/components/site/chrome";
import { TOOLS } from "@/components/site/tools-list";

export const metadata: Metadata = {
  title: "Free email deliverability and website tools | AdxLead",
  description: "Free tools, no sign-up: SPF, DKIM and DMARC checker, domain and IP blacklist checker, email spam checker and a website audit tool.",
  alternates: { canonical: "/tools" },
};

export default function Tools() {
  return (
    <>
      <PageIntro title="Free tools">Check that your domain can send email, that it isn't on a spam list, that your email text won't trip spam filters, and how a website holds up. No sign-up.</PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8">
          <ul className="divide-y divide-line border-y border-line">
            {TOOLS.map((t) => (
              <li key={t.slug}>
                <Link href={`/tools/${t.slug}`} className="group block py-6">
                  <span className="block text-[20px] font-medium group-hover:text-lav-ink">{t.name}</span>
                  <span className="mt-1 block max-w-[66ch] text-[16px] text-muted">{t.summary}</span>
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
