"use client";
import { useEffect, useState } from "react";
import { btn, btnGhost } from "./chrome";

declare global {
  interface Window { __adxConsent?: { optIn: boolean; choice: string | null }; __adxLoadGtm?: () => void }
}

/** Cookie banner: shown to UK/EU visitors until they choose, and to anyone who opens "Cookie settings". */
export function ConsentBanner() {
  const [show, setShow] = useState(false);
  useEffect(() => {
    const c = window.__adxConsent;
    if (c && c.optIn && !c.choice) setShow(true);
    const open = () => setShow(true);
    window.addEventListener("adx:cookie-settings", open);
    return () => window.removeEventListener("adx:cookie-settings", open);
  }, []);
  const choose = (v: "granted" | "denied") => {
    try { localStorage.setItem("adx-consent", v); } catch { /* storage blocked: choice lasts this page only */ }
    setShow(false);
    if (v === "granted") window.__adxLoadGtm?.();
    else if ((window as unknown as { __adxGtm?: number }).__adxGtm) window.location.reload();   // stop tags already loaded
  };
  if (!show) return null;
  return (
    <div role="dialog" aria-label="Cookie settings" className="fixed inset-x-3 bottom-3 z-50 mx-auto max-w-xl rounded-lg border border-line bg-white p-5 shadow-[0_8px_24px_rgba(20,23,28,0.12)]">
      <p className="text-[15px]">We use Google Analytics and ad measurement on this website to count visits and see which pages help. They set cookies only if you agree. The app itself has no tracking. <a href="/cookies" className="text-lav-ink underline underline-offset-4">Cookie policy</a></p>
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" className={btn} onClick={() => choose("granted")}>Accept analytics</button>
        <button type="button" className={btnGhost} onClick={() => choose("denied")}>Reject</button>
      </div>
    </div>
  );
}

export function CookieSettingsLink({ className }: { className?: string }) {
  return <button type="button" className={className} onClick={() => window.dispatchEvent(new Event("adx:cookie-settings"))}>Cookie settings</button>;
}
