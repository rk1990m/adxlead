import Link from "next/link";
import { CtaBand, PageIntro } from "@/components/site/chrome";
import { INTEGRATIONS } from "@/components/site/integrations-data";
import { pageMeta } from "@/components/site/meta";
import { JsonLd, breadcrumbs } from "@/components/site/schema";

export const metadata = pageMeta({
  title: "Integrations: mailboxes, payments, forms and CRMs",
  description: "What AdxLead connects to: Google Workspace mailboxes, Stripe, Razorpay, website and ad forms, Zapier, Make, n8n, HubSpot, Pipedrive, Zoho, Mailchimp and Calendly.",
  path: "/integrations",
});

export default function Integrations() {
  const groups = [...new Set(INTEGRATIONS.map((i) => i.group))];
  return (
    <>
      <JsonLd data={breadcrumbs([["Home", "/"], ["Integrations", "/integrations"]])} />
      <PageIntro title="Integrations">
        <p>AdxLead works with the mailbox you send from, the payment account you get paid into, the forms your leads fill in and the CRM your team uses. Each page says plainly what works today.</p>
      </PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl space-y-12 px-5 py-14 sm:px-8">
          {groups.map((g) => (
            <div key={g}>
              <h2 className="text-[1.6rem]">{g}</h2>
              <ul className="mt-4 divide-y divide-line border-y border-line">
                {INTEGRATIONS.filter((i) => i.group === g).map((i) => (
                  <li key={i.slug}>
                    <Link href={`/integrations/${i.slug}`} className="group grid gap-1 py-4 sm:grid-cols-[18rem_1fr] sm:gap-6">
                      <span className="text-[17px] font-medium group-hover:text-lav-ink">{i.name}</span>
                      <span className="text-[15px] text-muted">{i.summary}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>
      <CtaBand />
    </>
  );
}
