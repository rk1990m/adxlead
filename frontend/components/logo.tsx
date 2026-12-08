/** AdxLead brand mark.
 *  Wordmark "@dxlead": the first a is an @ (email outreach) and one stroke of the x is a long arrow going up
 *  (sales growing). Icon: the same x on a slate tile, for the collapsed sidebar, favicon and app icon.
 *  The text is the site font (Sora); the x is drawn so the arrow reaches the top of the l. */

type MarkColors = { main?: string; accent?: string; bg?: string };

/** The x with the long arrow, sized to the surrounding text (1em font size). */
export function ArrowX({ main = "currentColor", accent = "var(--color-lav-ink)", bg = "var(--color-paper, #f5f5fa)",
  className }: MarkColors & { className?: string }) {
  return (
    <svg viewBox="0 -28 91 93" className={className} style={{ height: "0.772em", width: "auto" }} fill="none" aria-hidden>
      <path d="M8 8 L57 57" stroke={main} strokeWidth="16" strokeLinecap="round" />
      <path d="M10 57 L81 -22" stroke={bg} strokeWidth="27" strokeLinecap="round" />
      <path d="M10 57 L81 -22 M57 -22 H81 V2" stroke={accent} strokeWidth="14" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** "@dxlead" wordmark. Text colour comes from the parent (currentColor); `accent` colours the @ and the arrow,
 *  `bg` must match the background behind the logo (it draws the small gap where the arrow crosses the x). */
export function Wordmark({ className = "text-[19px]", accent = "var(--color-lav-ink)", bg = "var(--color-paper, #f5f5fa)" }:
  { className?: string; accent?: string; bg?: string }) {
  return (
    <span className={`inline-flex items-baseline font-semibold leading-none tracking-[-0.02em] ${className}`}>
      {/* The visible letters come from CSS (attr), so page text and crawlers read only "AdxLead", never "@ d lead". */}
      <span className="sr-only">AdxLead</span>
      <span aria-hidden data-t="@" className="before:content-[attr(data-t)]" style={{ color: accent }} />
      <span aria-hidden data-t="d" className="before:content-[attr(data-t)]" />
      <span aria-hidden className="ml-[0.03em] mr-[0.01em] inline-flex"><ArrowX accent={accent} bg={bg} /></span>
      <span aria-hidden data-t="lead" className="ml-[0.04em] before:content-[attr(data-t)]" />
    </span>
  );
}

/** Square icon: the arrow x on a tile (same drawing as app/icon.svg). */
export function Logo({ className = "size-7", color = "var(--color-post)" }: { className?: string; color?: string }) {
  return (
    <svg viewBox="0 0 28 28" className={`${className} shrink-0`} aria-hidden>
      <rect width="28" height="28" rx="7" fill={color} />
      <path d="M8 8 L17.5 17.5" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
      <path d="M8 20 L20 8" stroke={color} strokeWidth="5.2" strokeLinecap="round" />
      <path d="M8 20 L20 8 M14.6 8 H20 V13.4" stroke="#b9a7ff" strokeWidth="2.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
