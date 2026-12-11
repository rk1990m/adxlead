"use client";
import type { ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { useRememberedOpen } from "@/lib/hooks";
import { cx } from "@/components/ui";

/** Plain instructions shown at the top of a section: what it is for, how to fill it, what is optional. */
export type GuideText = { what: ReactNode; steps?: ReactNode[]; note?: ReactNode };

export function Guide({ guide, className }: { guide: GuideText; className?: string }) {
  return (
    <div className={cx("mb-4 max-w-[80ch] rounded-[var(--radius-control)] border border-line bg-sunken/50 px-3.5 py-3 text-[13px]", className)}>
      <p><span className="font-medium text-ink">What it&apos;s for: </span><span className="text-muted">{guide.what}</span></p>
      {guide.steps && guide.steps.length > 0 && (<>
        <p className="mt-2 font-medium text-ink">How to fill it</p>
        <ol className="mt-1 list-decimal space-y-0.5 pl-5 text-muted">{guide.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
      </>)}
      {guide.note && <p className="mt-2 text-muted"><span className="font-medium text-ink">Good to know: </span>{guide.note}</p>}
    </div>
  );
}

/** A panel that opens and closes on its heading, with plain instructions inside. The heading (and its badge
 *  and buttons) always shows; this browser remembers whether it was left open. forceOpen keeps it open,
 *  e.g. while something in it must be fixed. */
export function FoldPanel({ id, title, badge, action, guide, defaultOpen = false, forceOpen = false, pad = true, className, children }: {
  id: string; title: ReactNode; badge?: ReactNode; action?: ReactNode; guide?: GuideText; defaultOpen?: boolean; forceOpen?: boolean;
  pad?: boolean; className?: string; children?: ReactNode;
}) {
  const [remembered, setOpen] = useRememberedOpen(id, defaultOpen);
  const open = forceOpen || remembered;
  const bodyId = `fold-${id.replace(/[^a-z0-9]+/gi, "-").toLowerCase()}`;
  return (
    <section className={cx("rounded-[var(--radius-panel)] border border-line bg-surface", className)}>
      <header className={cx("flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3", open && "border-b border-line")}>
        <h2 className="min-w-0 flex-1 text-[13px] font-semibold text-ink">
          <button type="button" aria-expanded={open} aria-controls={bodyId} disabled={forceOpen} onClick={() => setOpen(!open)}
            className="-my-1 -ml-1 flex w-full flex-wrap items-center gap-x-2 gap-y-1 rounded-md px-1 py-1 text-left hover:bg-sunken focus-visible:outline-2 disabled:cursor-default disabled:hover:bg-transparent">
            <ChevronDown className={cx("size-4 shrink-0 text-muted transition-transform", !open && "-rotate-90")} aria-hidden />
            <span>{title}</span>{badge}
          </button>
        </h2>
        {action}
      </header>
      {open && <div id={bodyId} className={pad ? "p-4" : ""}>{guide && <Guide guide={guide} />}{children}</div>}
    </section>
  );
}
