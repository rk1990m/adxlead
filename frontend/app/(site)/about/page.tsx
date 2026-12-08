import { pageMeta } from "@/components/site/meta";
import { CtaBand, PageIntro } from "@/components/site/chrome";

export const metadata = pageMeta({
  title: "About AdxLead: a sales tool built for Cloudesk Work first",
  description: "AdxLead started as the AI sales agent that finds clients for Cloudesk Work, a company that provides developers on monthly plans. Now it's open to other businesses.",
  path: "/about", absolute: true,
});

export default function About() {
  return (
    <>
      <PageIntro title="A sales tool built for a real company first" />
      <section className="border-b border-line">
        <div className="mx-auto max-w-3xl px-5 py-16 sm:px-8">
          <div className="letter space-y-5 text-[19px] leading-[1.65]">
            <p>AdxLead started inside Cloudesk Work, a company that provides developers on monthly plans. We needed to find companies that were hiring developers, reach the right person and follow up without anything slipping.</p>
            <p>So we built a set of agents to do it: one finds companies, one checks them, one writes, one sends, one reads the replies and one sends the proposal. The rules came from real outreach: send from your own mailbox, go slowly, never guess an address, and let a person handle anything sensitive.</p>
            <p>We are opening it to other businesses that sell to businesses: developer and IT services, web, marketing and AI automation agencies, and anyone doing B2B outreach by email.</p>
          </div>
          <p className="mt-8 text-[16px]">Rohit Maurya, founder</p>
        </div>
      </section>
      <CtaBand title="Want to try it on your own buyers?" />
    </>
  );
}
