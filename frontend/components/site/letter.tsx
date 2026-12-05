/** The hero: one example lead's email, written, sent in their morning, answered, and paid.
 *  One orchestrated moment on load (CSS only, staggered delays); reduced motion shows the final state. */
const LINES = [
  "Hi Maria,",
  "I tried booking an appointment on your site from my phone and the form was cut off. The page also takes about 8 seconds to load on mobile.",
  "I put the details in a short report you can open here.",
  "Happy to fix both this month. Would that be useful?",
];

export function HeroLetter() {
  let t = 300;
  const next = (step = 300) => { const d = t; t += step; return { animationDelay: `${d}ms` }; };
  return (
    <figure className="relative" aria-label="Example: an email AdxLead wrote to a clinic, and the reply">
      <div className="overflow-hidden rounded-[3px] border border-line bg-white shadow-[0_1px_0_rgba(20,23,28,0.04),0_12px_32px_rgba(20,23,28,0.06)]">
        <div className="airmail h-2" aria-hidden />
        <div className="space-y-1 border-b border-line px-6 py-4 text-[14px]">
          <p className="flex"><span className="w-16 shrink-0 text-muted">To</span><span>Maria, owner of a physio clinic in Austin</span></p>
          <p className="flex"><span className="w-16 shrink-0 text-muted">Subject</span><span>Your booking page on phones</span></p>
        </div>
        <div className="letter space-y-3 px-6 py-5 text-[16.5px] leading-[1.6]">
          {LINES.map((l, i) => <p key={i} className="seq" style={next(i === 1 ? 500 : 300)}>{l}</p>)}
          <p className="seq text-muted" style={next(400)}>Asha, Rank Studio</p>
        </div>
        <div className="flex flex-wrap items-center gap-3 border-t border-line px-6 py-3 text-[14px] text-muted">
          <span className="seq-stamp stamp px-2 py-0.5 text-[13px] font-medium text-post" style={next(500)}>Sent 9:42, her time</span>
          <span className="seq" style={next(200)}>from your own mailbox</span>
        </div>
      </div>

      <div className="seq ml-8 mt-4 rounded-[3px] border border-line bg-white px-5 py-4 sm:ml-16" style={next(700)}>
        <p className="text-[13px] text-muted">Reply, 2 days later</p>
        <p className="letter mt-1 text-[16px]">Yes, that form has been a problem for months. What would it cost?</p>
        <p className="mt-2 text-[13px] text-lav-ink">Sorted as interested. Your proposal is ready to send.</p>
      </div>

      <span className="seq-stamp stamp absolute -right-2 bottom-6 bg-post-tint px-3 py-1 text-[15px] font-semibold text-paid sm:-right-6" style={next(700)}>Paid</span>
      <figcaption className="mt-4 text-[13px] text-muted">An example. Names and details change for every lead.</figcaption>
    </figure>
  );
}
