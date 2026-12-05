import type { Metadata } from "next";
import { PageIntro } from "@/components/site/chrome";
import { AccessForm } from "@/components/site/access-form";

export const metadata: Metadata = {
  title: { absolute: "Request access to AdxLead" },
  description: "Tell us what you sell and who buys it. We'll set up your account and your first campaign with you.",
  alternates: { canonical: "/contact" },
};

export default function Contact() {
  return (
    <>
      <PageIntro title="Request access">
        AdxLead is in early access. Tell us what you sell and who buys it, and we&apos;ll set up your account and first campaign with you. Questions are welcome here too.
      </PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto grid max-w-6xl gap-12 px-5 py-14 sm:px-8 lg:grid-cols-[1.6fr_1fr]">
          <AccessForm />
          <div className="space-y-6 text-[16px]">
            <div><h2 className="text-[18px]">What happens next</h2>
              <ol className="mt-3 list-decimal space-y-2 pl-5 text-muted">
                <li>We reply within two working days.</li>
                <li>A short call to understand your buyers.</li>
                <li>Your account, mailbox and first campaign, set up together.</li>
              </ol>
            </div>
            <div><h2 className="text-[18px]">Already have an account?</h2><p className="mt-2 text-muted"><a href="/login" className="text-lav-ink underline underline-offset-4">Log in</a></p></div>
          </div>
        </div>
      </section>
    </>
  );
}
