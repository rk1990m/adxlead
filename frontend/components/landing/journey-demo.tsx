"use client";
import { useEffect, useRef, useState } from "react";
import { cx } from "@/components/ui";

/** One example lead travelling the whole pipeline. The single moving thing on the page:
 *  it advances once on load, stops when the visitor picks a stage, and never moves with reduced motion. */
const STAGES: { id: string; label: string; agent: string; body: React.ReactNode }[] = [
  {
    id: "found", label: "Found", agent: "Hunter",
    body: (
      <Row k="Where" v="Google Maps search: dental clinic, Austin TX">
        <Row k="Business" v="Example Dental Studio" />
        <Row k="Website" v="exampledental.example" />
        <Row k="Why it matched" v="Small clinic, online booking, no developer on staff" />
      </Row>
    ),
  },
  {
    id: "audited", label: "Audited", agent: "Auditor",
    body: (
      <ul className="space-y-2">
        {[["The booking page takes about 6 seconds to load on a phone", "amber"], ["No HTTPS on the contact form", "amber"],
          ["Missing page descriptions, so search results show random text", "muted"], ["Contact found: owner's email, domain accepts mail", "pine"]].map(([t, tone]) => (
          <li key={t} className="flex gap-2.5 text-[14.5px] leading-snug">
            <span className={cx("mt-1.5 size-2 shrink-0 rounded-full", tone === "amber" ? "bg-amber" : tone === "pine" ? "bg-pine" : "bg-line-strong")} />{t}
          </li>
        ))}
      </ul>
    ),
  },
  {
    id: "emailed", label: "Emailed", agent: "Writer",
    body: (
      <div className="text-[14.5px] leading-relaxed">
        <p className="text-muted">Subject: Your booking page on a phone</p>
        <p className="mt-2">Hi Dr. Patel, I opened your booking page on my phone and it took about six seconds to load, which is
          where most people give up. I put the details in a short report: <span className="text-pine underline decoration-pine/40">open the report</span>.</p>
        <p className="mt-2 text-[13px] text-faint">Sent Tuesday 9:40 in Austin. Follow-ups wait 3, 4 and 7 days.</p>
      </div>
    ),
  },
  {
    id: "replied", label: "Replied", agent: "Closer",
    body: (
      <div className="text-[14.5px] leading-relaxed">
        <p>&ldquo;Thanks, I had no idea. Can we talk next week?&rdquo;</p>
        <p className="mt-3 flex flex-wrap items-center gap-2 text-[13px]">
          <span className="rounded bg-pine-tint px-1.5 py-0.5 font-medium text-pine">Sorted: interested</span>
          <span className="text-muted">Answered with your booking link. Questions about contracts or refunds would have come to you instead.</span>
        </p>
      </div>
    ),
  },
  {
    id: "meeting", label: "Meeting", agent: "Closer",
    body: <Row k="Booked" v="Thursday, 30-minute call, from your calendar link"><Row k="Next" v="You take the call. Notes you add become the proposal scope." /></Row>,
  },
  {
    id: "proposal", label: "Proposal", agent: "Deal agent",
    body: (
      <div className="text-[14.5px]">
        <Row k="Scope" v="Faster booking page, HTTPS, page descriptions" />
        <Row k="Price" v="Your price list and discounts, each discount shown" />
        <Row k="Payment" v="Payment link in the proposal" />
        <p className="mt-2 text-[13px] text-faint">Sent only after you press Send.</p>
      </div>
    ),
  },
  {
    id: "paid", label: "Paid", agent: "Deal agent",
    body: <Row k="Status" v="Paid through the link. Marked won, welcome email sent, you get an alert."><Row k="Your part" v="One call and one click on Send." /></Row>,
  },
];

function Row({ k, v, children }: { k: string; v: string; children?: React.ReactNode }) {
  return (
    <>
      <div className="grid grid-cols-[110px_1fr] gap-3 py-1 text-[14.5px] leading-snug"><span className="text-muted">{k}</span><span>{v}</span></div>
      {children}
    </>
  );
}

export function JourneyDemo() {
  const [i, setI] = useState(0);
  const [auto, setAuto] = useState(true);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    if (!auto || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    timer.current = setInterval(() => setI((n) => (n >= STAGES.length - 1 ? n : n + 1)), 2200);
    return () => { if (timer.current) clearInterval(timer.current); };
  }, [auto]);
  useEffect(() => { if (i >= STAGES.length - 1) setAuto(false); }, [i]);

  const pick = (n: number) => { setAuto(false); setI(n); };
  const s = STAGES[i];
  const progress = (i / (STAGES.length - 1)) * 100;

  return (
    <div className="rounded-[14px] border border-line bg-surface">
      <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5 text-[12.5px] text-muted sm:px-6">
        <span>Example lead, start to finish</span>
        <span className="hidden sm:inline">Pick a stage</span>
      </div>
      {/* the rail */}
      <div className="overflow-x-auto px-4 pt-6 sm:px-6">
        <div className="relative min-w-[560px]">
          <div className="absolute left-[7%] right-[7%] top-[9px] h-[3px] rounded-full bg-sunken" aria-hidden>
            <div className="h-full rounded-full bg-pine transition-[width] duration-700 ease-out motion-reduce:transition-none" style={{ width: `${progress}%` }} />
          </div>
          <ol className="relative grid grid-cols-7" role="tablist" aria-label="Pipeline stages">
            {STAGES.map((st, n) => (
              <li key={st.id} className="flex justify-center">
                <button role="tab" aria-selected={n === i} onClick={() => pick(n)}
                  className="group flex flex-col items-center gap-2 rounded-md px-1 pb-1 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-pine">
                  <span className={cx("grid size-[21px] place-items-center rounded-full border-2 transition-colors duration-300",
                    n < i ? "border-pine bg-pine" : n === i ? "border-pine bg-surface" : "border-line-strong bg-surface group-hover:border-ink/40")}>
                    {n === i && <span className="size-2 rounded-full bg-pine" />}
                  </span>
                  <span className={cx("text-[13px] font-medium", n === i ? "text-ink" : n < i ? "text-pine" : "text-muted group-hover:text-ink")}>{st.label}</span>
                </button>
              </li>
            ))}
          </ol>
        </div>
      </div>
      {/* what the agent did */}
      <div className="grid gap-4 px-4 pb-6 pt-5 sm:grid-cols-[160px_1fr] sm:px-6" role="tabpanel" aria-live="polite">
        <div>
          <p className="text-[13px] text-muted">Done by</p>
          <p className="text-[17px] font-semibold tracking-[-0.01em]">{s.agent}</p>
        </div>
        <div key={s.id} className="min-h-[148px] animate-[fade_.35s_ease-out] motion-reduce:animate-none">{s.body}</div>
      </div>
    </div>
  );
}
