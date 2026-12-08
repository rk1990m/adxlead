import { CtaBand, PageIntro } from "@/components/site/chrome";
import { EmailGenerator } from "@/components/site/email-generator";
import { pageMeta } from "@/components/site/meta";
import { JsonLd, breadcrumbs } from "@/components/site/schema";

export const metadata = pageMeta({
  title: "Try AdxLead: sample emails for your business",
  description: "No sign-up demo: tell AdxLead what you sell and who buys it, and see a sample cold email, a reply to an inbound lead and a proposal outline for your business.",
  path: "/demo",
});

export default function Demo() {
  return (
    <>
      <JsonLd data={breadcrumbs([["Home", "/"], ["Demo", "/demo"]])} />
      <PageIntro title="See it on your own business in 30 seconds">
        <p>No sign-up. Tell us what you sell and who buys it, and see the three things AdxLead does for every lead: a first cold email, a first reply to an inbound lead, and a proposal with a payment link. These samples are built only from what you type; the real product writes from what it finds about each company.</p>
      </PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto max-w-6xl px-5 py-12 sm:px-8"><EmailGenerator mode="demo" /></div>
      </section>
      <CtaBand />
    </>
  );
}
