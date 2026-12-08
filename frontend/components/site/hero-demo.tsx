"use client";
import { useRef, useState } from "react";
import { cx } from "@/components/ui";
import { HeroLetter } from "./letter";

const TRACKS = {
  outbound: {
    label: "Outbound agent",
    steps: ["Search Maps and job boards", "Check the website", "Personal email", "Interested reply", "Proposal and payment link", "Paid"],
  },
  inbound: {
    label: "Inbound agent",
    steps: ["Form or email arrives", "Reply and qualify in minutes", "Follow-up and questions", "Proposal and payment link", "Paid"],
  },
} as const;
type Track = keyof typeof TRACKS;

/** The inbound example: a website form, the first answer, a question about price, and the proposal. */
function InboundExample() {
  return (
    <figure aria-label="Example: a website form lead answered by AdxLead and paid">
      <div className="overflow-hidden rounded-[3px] border border-line bg-white shadow-[0_1px_0_rgba(20,23,28,0.04),0_12px_32px_rgba(20,23,28,0.06)]">
        <div className="airmail h-2" aria-hidden />
        <div className="border-b border-line px-6 py-4 text-[14px]">
          <p className="text-muted">New lead from your website form, 10:14</p>
          <p className="letter mt-1 text-[16px]">&ldquo;We need a new booking site for our two dental clinics in Leeds. What would it cost?&rdquo;</p>
          <p className="mt-1 text-[13px] text-muted">James, practice manager</p>
        </div>
        <div className="letter space-y-3 px-6 py-5 text-[16px] leading-[1.6]">
          <p>Hi James,</p>
          <p>Thanks for writing. For two clinics we usually build one site with a booking page for each location. To give you a price: do you want online payments for deposits, or bookings only?</p>
          <p className="text-muted">Asha, Rank Studio</p>
        </div>
        <div className="flex flex-wrap items-center gap-3 border-t border-line px-6 py-3 text-[14px] text-muted">
          <span className="stamp px-2 py-0.5 text-[13px] font-medium text-post">Answered in minutes</span>
          <span>from your hot leads email</span>
        </div>
      </div>
      <div className="ml-8 mt-4 rounded-[3px] border border-line bg-white px-5 py-4 sm:ml-16">
        <p className="text-[13px] text-muted">Reply, same day</p>
        <p className="letter mt-1 text-[16px]">Bookings only. Can you send a proposal?</p>
        <p className="mt-2 text-[13px] text-lav-ink">Matched to your price list. Proposal with a payment link is ready for you to send.</p>
      </div>
      <figcaption className="mt-4 text-[13px] text-muted">An example. Questions about contracts, refunds or custom prices always come to you.</figcaption>
    </figure>
  );
}

/** Hero preview with two tabs: the outbound and the inbound agent, each with its steps and an example. */
export function HeroDemo() {
  const [track, setTrack] = useState<Track>("outbound");
  const refs = useRef<Record<Track, HTMLButtonElement | null>>({ outbound: null, inbound: null });
  const keys = Object.keys(TRACKS) as Track[];
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const next = keys[(keys.indexOf(track) + (e.key === "ArrowRight" ? 1 : keys.length - 1)) % keys.length];
    setTrack(next);
    refs.current[next]?.focus();
  };
  return (
    <div>
      <div role="tablist" aria-label="Which agent" className="mb-4 inline-flex rounded-lg border border-line bg-white p-1" onKeyDown={onKey}>
        {keys.map((k) => (
          <button key={k} ref={(el) => { refs.current[k] = el; }} type="button" role="tab" id={`tab-${k}`} aria-controls={`panel-${k}`}
            aria-selected={track === k} tabIndex={track === k ? 0 : -1} onClick={() => setTrack(k)}
            className={cx("min-h-11 rounded-md px-4 text-[15px] font-medium transition-colors duration-150",
              track === k ? "bg-post text-white" : "text-muted hover:text-ink")}>
            {TRACKS[k].label}
          </button>
        ))}
      </div>
      {keys.map((k) => (
        <div key={k} role="tabpanel" id={`panel-${k}`} aria-labelledby={`tab-${k}`} hidden={track !== k}>
          <ul className="mb-5 flex flex-wrap gap-x-2 gap-y-1.5 text-[13.5px] text-muted" aria-label={`${TRACKS[k].label} steps`}>
            {TRACKS[k].steps.map((s, i) => (
              <li key={s} className="flex items-center gap-2">
                <span className={i === TRACKS[k].steps.length - 1 ? "font-medium text-paid" : ""}>{s}</span>
                {i < TRACKS[k].steps.length - 1 && <span aria-hidden className="text-line-strong">/</span>}
              </li>
            ))}
          </ul>
          {k === "outbound" ? <HeroLetter /> : <InboundExample />}
        </div>
      ))}
    </div>
  );
}
