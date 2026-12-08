"use client";
import Link from "next/link";
import { useId, useState } from "react";
import { CopyButton } from "./copy-button";
import { inboundReply, outboundEmail, proposalPreview, type GenInput } from "./email-gen";
import { btn } from "./styles";
import { track } from "./track";

const EMPTY: GenInput = { service: "", buyer: "", signal: "", myName: "", myCompany: "", leadQuestion: "" };

function Field({ label, hint, value, onChange, area }: { label: string; hint?: string; value: string; onChange: (v: string) => void; area?: boolean }) {
  const id = useId();
  const cls = "mt-1.5 w-full rounded-lg border border-line-strong bg-white px-3 py-3 text-[16px] outline-none focus:border-ink";
  return (
    <div>
      <label htmlFor={id} className="block text-[15px] font-medium">{label}</label>
      {hint && <p className="text-[13px] text-muted">{hint}</p>}
      {area ? <textarea id={id} className={`${cls} min-h-20`} value={value} maxLength={200} onChange={(e) => onChange(e.target.value)} />
        : <input id={id} className={`${cls} min-h-12`} value={value} maxLength={120} onChange={(e) => onChange(e.target.value)} />}
    </div>
  );
}

/** Free generator (and the /demo sandbox): a spam-safe first cold email, an inbound reply and a proposal outline. */
export function EmailGenerator({ mode = "tool" }: { mode?: "tool" | "demo" }) {
  const [v, setV] = useState<GenInput>(EMPTY);
  const [out, setOut] = useState<{ o: ReturnType<typeof outboundEmail>; i: ReturnType<typeof inboundReply>; p: ReturnType<typeof proposalPreview> } | null>(null);
  const set = (k: keyof GenInput) => (x: string) => setV((s) => ({ ...s, [k]: x }));
  const go = (e: React.FormEvent) => {
    e.preventDefault();
    setOut({ o: outboundEmail(v), i: inboundReply(v), p: proposalPreview(v) });
    track(mode === "demo" ? "demo_simulated" : "tool_used", { tool: "sales-email-generator" });
  };
  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_1.2fr]">
      <form onSubmit={go} className="space-y-4 rounded-lg border border-line bg-white p-5 sm:p-6" aria-label="Email generator">
        <Field label="What do you sell?" hint="For example: booking websites, React developers, SEO" value={v.service} onChange={set("service")} />
        <Field label="Who buys it?" hint="For example: dental clinics in Leeds, SaaS startups in the US" value={v.buyer} onChange={set("buyer")} />
        <Field label="A real reason to write (optional)" hint="Something you saw, e.g. their booking form doesn't work on phones" value={v.signal} onChange={set("signal")} area />
        <Field label="What an inbound lead asked (optional)" hint="e.g. a price for a new website for two clinics" value={v.leadQuestion} onChange={set("leadQuestion")} area />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Your name" value={v.myName} onChange={set("myName")} />
          <Field label="Your company" value={v.myCompany} onChange={set("myCompany")} />
        </div>
        <button type="submit" className={btn}>{mode === "demo" ? "Show my samples" : "Write my emails"}</button>
        <p className="text-[13px] text-muted">Runs in your browser. Nothing you type is sent or saved.</p>
      </form>
      <div aria-live="polite" className="space-y-5">
        {!out ? <p className="rounded-lg border border-dashed border-line-strong p-6 text-[15px] text-muted">Fill in what you sell and who buys it to see a first cold email, a reply to an inbound lead and a proposal outline.</p> : <>
          <section className="rounded-lg border border-line bg-white">
            <h2 className="border-b border-line px-5 py-3 text-[16px] font-semibold">1. Outbound: first cold email</h2>
            <p className="px-5 pt-4 text-[15px]"><span className="text-muted">Subject:</span> {out.o.subject}</p>
            <pre className="letter whitespace-pre-wrap px-5 py-4 font-[inherit] text-[16px] leading-[1.6]">{out.o.body}</pre>
            <div className="border-t border-line px-5 py-3"><CopyButton text={`Subject: ${out.o.subject}\n\n${out.o.body}`} event={{ template: "generator-outbound" }} /></div>
          </section>
          <section className="rounded-lg border border-line bg-white">
            <h2 className="border-b border-line px-5 py-3 text-[16px] font-semibold">2. Inbound: first reply to a lead</h2>
            <pre className="letter whitespace-pre-wrap px-5 py-4 font-[inherit] text-[16px] leading-[1.6]">{out.i.body}</pre>
            <div className="border-t border-line px-5 py-3"><CopyButton text={out.i.body} event={{ template: "generator-inbound" }} /></div>
          </section>
          <section className="rounded-lg border border-line bg-white">
            <h2 className="border-b border-line px-5 py-3 text-[16px] font-semibold">3. Proposal with a payment link</h2>
            <div className="px-5 py-4">
              <p className="font-medium">{out.p.title}</p>
              <table className="mt-3 w-full text-[15px]"><tbody>{out.p.lines.map(([a, b]) => <tr key={a} className="border-b border-line"><td className="py-2">{a}</td><td className="py-2 text-right text-muted">{b}</td></tr>)}</tbody></table>
              <p className="mt-3 text-[14px] text-muted">{out.p.note}</p>
            </div>
          </section>
          <div className="rounded-lg bg-post-tint/60 p-5">
            <p className="text-[15px]">These are samples from what you typed. AdxLead writes each email from what it finds about the real company, sends it from your mailbox and follows up, with every email waiting for your approval at first.</p>
            <div className="mt-3 flex flex-wrap gap-3">
              <a href="/signup" className={btn} onClick={() => track("signup_started", { from: mode })}>Start 14-day free trial</a>
              <Link href="/tools/email-spam-checker" className="inline-flex min-h-12 items-center text-[15px] text-lav-ink underline underline-offset-4">Check an email for spam words</Link>
            </div>
          </div>
        </>}
      </div>
    </div>
  );
}
