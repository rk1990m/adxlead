"use client";
import { useEffect } from "react";
import { track } from "@/components/site/track";

/** Where a new sign-up lands. The sign_up event fires once (the marker is removed from the address right away). */
export function Welcome() {
  useEffect(() => {
    const u = new URL(window.location.href);
    if (u.searchParams.get("from") === "signup") {
      track("sign_up", { method: "email" });
      u.searchParams.delete("from");
      window.history.replaceState(null, "", u.pathname + u.search);
    }
  }, []);
  return (
    <section className="mx-auto max-w-[42rem] px-5 py-20">
      <h1 className="text-[2rem] leading-tight">Check your email</h1>
      <p className="mt-4 text-[17px] leading-relaxed text-muted">We sent you a link to confirm your email address. Open it to finish signing up.</p>
      <p className="mt-3 text-[17px] leading-relaxed text-muted">Open the link in that email to confirm your address. Your 14-day free trial starts as soon as you confirm, with no card needed. If we need to check anything first, we'll email you.</p>
      <a href="/login" className="mt-8 inline-block text-[15px] font-medium text-lav-ink hover:underline">Go to log in</a>
    </section>
  );
}
