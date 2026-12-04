"use client";
import { pct, number } from "@/lib/format";
import { cx } from "@/components/ui";

/** The sales journey: each stage with its count and its share of all leads found.
 *  (Stages aren't strictly nested - a lead can be moved by hand - so "vs previous stage" can exceed 100%.) */
export function Journey({ steps }: { steps: { stage: string; value: number }[] }) {
  const max = Math.max(1, ...steps.map((s) => s.value));
  return (
    <section aria-label="Sales journey" className="overflow-hidden rounded-[var(--radius-panel)] border border-line bg-surface">
      <ol className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7">
        {steps.map((s, i) => {
          const top = i > 0 ? steps[0].value : null;
          const last = i === steps.length - 1;
          return (
            <li key={s.stage} className={cx("relative border-line px-4 pb-4 pt-3.5",
              "border-b sm:border-b-0", i % 2 === 0 ? "border-r" : "sm:border-r", "lg:border-r", last && "lg:border-r-0",
              last && s.value > 0 && "bg-pine-tint/60")}>
              <div className="flex items-center justify-between gap-2">
                <span className="text-[12.5px] font-medium text-muted">{s.stage}</span>
                {top != null && <span className="num text-[11.5px] text-faint" title={`${s.value} of ${top} leads found`}>{pct(Math.min(s.value, top), top)}</span>}
              </div>
              <div className={cx("num mt-1 text-[28px] font-semibold leading-none tracking-[-0.02em]", last && s.value > 0 ? "text-pine" : "text-ink")}>
                {number(s.value)}
              </div>
              <div className="mt-3 h-1 rounded-full bg-sunken" aria-hidden>
                <div className={cx("h-full rounded-full", last ? "bg-pine" : "bg-ink/70")} style={{ width: `${Math.max(s.value > 0 ? 3 : 0, (s.value / max) * 100)}%` }} />
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
