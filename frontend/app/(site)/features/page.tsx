import type { Metadata } from "next";
import Link from "next/link";
import { Check } from "lucide-react";
import { CtaBand, PageIntro, btn } from "@/components/site/chrome";
import { FEATURES } from "@/components/site/content";

export const metadata: Metadata = {
  title: "How AdxLead works: find, check, write, send, reply, get paid",
  description: "Six steps for every lead: find businesses that fit, check each one, write a personal email, send it safely from your own mailbox, handle replies and send proposals with a payment link.",
  alternates: { canonical: "/features" },
};

export default function Features() {
  return (
    <>
      <PageIntro title="Six steps for every lead, done for you" actions={<Link href="/contact" className={btn}>Request access</Link>}>
        Each step hands its work to the next. You see every lead, email and reply in one place, and you can step in anywhere.
      </PageIntro>
      <nav aria-label="Steps" className="sticky top-16 z-30 border-b border-line bg-paper/95">
        <ol className="mx-auto flex max-w-6xl gap-1 overflow-x-auto px-5 py-2 text-[15px] sm:px-8">
          {FEATURES.map((f, i) => <li key={f.id}><a href={`#${f.id}`} className="block whitespace-nowrap rounded-md px-3 py-1.5 text-muted hover:text-ink">{i + 1}. {f.title}</a></li>)}
        </ol>
      </nav>
      {FEATURES.map((f, i) => (
        <section key={f.id} id={f.id} className="scroll-mt-32 border-b border-line">
          <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 sm:px-8 lg:grid-cols-[1fr_1fr]">
            <div>
              <p className="num text-[15px] text-post">Step {i + 1}</p>
              <h2 className="mt-2 text-[2rem]">{f.title}</h2>
              <p className="mt-4 max-w-[52ch] text-[17px] text-muted">{f.text}</p>
            </div>
            <ul className="space-y-3 self-center border-l-2 border-post-tint pl-6 text-[16px]">
              {f.points.map((p) => <li key={p} className="flex gap-3"><Check className="mt-1 size-4 shrink-0 text-post" aria-hidden />{p}</li>)}
            </ul>
          </div>
        </section>
      ))}
      <section className="border-b border-line bg-white">
        <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8">
          <h2 className="text-[2rem]">And around it</h2>
          <dl className="mt-8 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
            {[
              ["Campaigns", "One per offer or website, each with its own buyers, mailboxes, prices and payment method."],
              ["Hot leads email", "Replies, proposals and payment emails go from a person's address on your main domain. With several people, new hot leads are shared between them."],
              ["Today", "One screen with what needs you: emails to approve, replies to answer, proposals to send."],
              ["Reports", "Sent, replied, meetings, proposals and revenue, per campaign and per source."],
              ["Bulk email", "Clients and people who said yes join your own Mailchimp or Brevo list."],
              ["Data requests", "Delete a person everywhere in one step. They are never added back."],
            ].map(([t, d]) => (
              <div key={t} className="border-t border-line pt-4">
                <dt className="text-[17px] font-medium">{t}</dt>
                <dd className="mt-1.5 text-[15px] text-muted">{d}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>
      <CtaBand />
    </>
  );
}
