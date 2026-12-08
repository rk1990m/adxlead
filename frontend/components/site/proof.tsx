/** Results and testimonials. Hidden until real ones are added: the section renders nothing while both lists are
 *  empty, so no placeholder or invented quote ever reaches the live site.
 *
 *  TODO(owner): add only real, permitted quotes and measured numbers, for example
 *    TESTIMONIALS: [{ quote: "...", name: "Full name", role: "Founder", company: "Company", url: "https://..." }]
 *    RESULTS:      [{ value: "41", label: "replies in the first month", who: "Company, web agency, UK" }]
 *  Keep written permission for each quote. */
type Testimonial = { quote: string; name: string; role: string; company: string; url?: string };
type Result = { value: string; label: string; who: string };

export const TESTIMONIALS: Testimonial[] = [];
export const RESULTS: Result[] = [];

export function Proof() {
  if (!TESTIMONIALS.length && !RESULTS.length) return null;
  return (
    <section className="border-b border-line bg-white">
      <div className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
        <h2 className="text-[2.25rem]">What customers say</h2>
        {RESULTS.length > 0 && (
          <dl className="mt-10 grid gap-8 sm:grid-cols-3">
            {RESULTS.map((r) => (
              <div key={r.label + r.who} className="border-t border-line pt-4">
                <dt className="text-[15px] text-muted">{r.label}</dt>
                <dd className="mt-1 text-[2.25rem] font-semibold leading-none">{r.value}</dd>
                <dd className="mt-2 text-[14px] text-muted">{r.who}</dd>
              </div>
            ))}
          </dl>
        )}
        {TESTIMONIALS.length > 0 && (
          <div className="mt-10 grid gap-8 md:grid-cols-2">
            {TESTIMONIALS.map((t) => (
              <figure key={t.name} className="border-t border-line pt-5">
                <blockquote className="letter text-[18px] leading-[1.6]">&ldquo;{t.quote}&rdquo;</blockquote>
                <figcaption className="mt-3 text-[14px] text-muted">{t.name}, {t.role}, {t.url ? <a href={t.url} rel="noopener" className="underline">{t.company}</a> : t.company}</figcaption>
              </figure>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
