import { pageMeta } from "@/components/site/meta";
import { PageIntro } from "@/components/site/chrome";
import { AccessForm } from "@/components/site/access-form";

export const metadata = pageMeta({
  title: "Contact AdxLead",
  description: "Questions about AdxLead, help setting up your first campaign, or a plan for your agency: tell us what you sell and who buys it, and we reply within two working days.",
  path: "/contact", absolute: true,
});

export default function Contact() {
  return (
    <>
      <PageIntro title="Contact us">
        Questions before you start, help with your first campaign, or a plan for your agency. Tell us what you sell and who buys it. You can also <a href="/signup">start a free trial</a> right away.
      </PageIntro>
      <section className="border-b border-line">
        <div className="mx-auto grid max-w-6xl gap-12 px-5 py-14 sm:px-8 lg:grid-cols-[1.6fr_1fr]">
          <AccessForm />
          <div className="space-y-6 text-[16px]">
            <div><h2 className="text-[18px]">What happens next</h2>
              <ol className="mt-3 list-decimal space-y-2 pl-5 text-muted">
                <li>We reply within two working days.</li>
                <li>If it helps, a short call to understand your buyers.</li>
                <li>We help you set up your mailbox and first campaign.</li>
              </ol>
            </div>
            <div><h2 className="text-[18px]">Already have an account?</h2><p className="mt-2 text-muted"><a href="/login" className="text-lav-ink underline underline-offset-4">Log in</a></p></div>
          </div>
        </div>
      </section>
    </>
  );
}
