"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { track } from "./track";

/** A small, dismissible offer on pricing and comparison pages: shown once per visit when the pointer leaves the page
 *  toward the browser bar, or after most of the page has been read. Points to the no-sign-up demo. */
export function MicroOffer() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let seen = false;
    try { seen = sessionStorage.getItem("adx-offer") === "1"; } catch { /* storage blocked */ }
    if (seen) return;
    const show = () => {
      setOpen(true);
      try { sessionStorage.setItem("adx-offer", "1"); } catch { /* storage blocked */ }
      track("micro_offer_shown");
      cleanup();
    };
    const onLeave = (e: MouseEvent) => { if (e.clientY <= 0) show(); };
    const onScroll = () => { if (window.scrollY + window.innerHeight > document.body.scrollHeight * 0.7) show(); };
    const cleanup = () => { document.removeEventListener("mouseout", onLeave); window.removeEventListener("scroll", onScroll); };
    const t = setTimeout(() => { document.addEventListener("mouseout", onLeave); window.addEventListener("scroll", onScroll, { passive: true }); }, 8000);
    return () => { clearTimeout(t); cleanup(); };
  }, []);
  if (!open) return null;
  return (
    <aside aria-label="Try the demo" className="no-print fixed bottom-4 right-4 z-40 w-[min(22rem,calc(100vw-2rem))] rounded-lg border border-line bg-white p-5 shadow-[0_8px_24px_rgba(20,23,28,0.12)]">
      <button type="button" aria-label="Close" onClick={() => setOpen(false)} className="absolute right-2 top-2 grid size-10 place-items-center rounded-md text-muted hover:text-ink">×</button>
      <p className="pr-8 text-[17px] font-medium">Want to see it on your business first?</p>
      <p className="mt-1.5 text-[15px] text-muted">Tell us what you sell and who buys it, and see a sample cold email, inbound reply and proposal. No sign-up.</p>
      <Link href="/demo" onClick={() => track("micro_offer_clicked")} className="mt-3 inline-flex min-h-12 items-center rounded-lg bg-post px-4 text-[15px] font-medium text-white hover:bg-post-deep">Show me sample emails</Link>
    </aside>
  );
}
