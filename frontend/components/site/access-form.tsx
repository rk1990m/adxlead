"use client";
import { track } from "@/components/site/track";
import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { cx } from "@/components/ui";
import { btn } from "./chrome";
import { usePlans } from "./pricing";

const input = "mt-1.5 w-full rounded-lg border border-line-strong bg-white px-3.5 py-2.5 text-[16px] outline-none transition-colors duration-150 focus:border-lav-ink";

/** Early-access request (sign-up isn't open yet). Same endpoint as before: rate-limited, honeypot, CSRF. */
export function AccessForm() {
  const plans = usePlans();
  const [f, setF] = useState({ name: "", email: "", company: "", website: "", sells: "", plan: "", company_url: "" });
  const [touched, setTouched] = useState(false);
  useEffect(() => {
    const p = new URLSearchParams(window.location.search).get("plan");
    if (p) setF((x) => ({ ...x, plan: p }));
  }, []);
  const emailOk = /^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$/.test(f.email.trim());
  const send = useMutation({ mutationFn: () => api.post("/public/waitlist", f), onSuccess: () => track("generate_lead", { form: "early_access" }) });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  if (send.isSuccess) {
    return (
      <div className="rounded-lg border border-line bg-white p-8" role="status">
        <h2 className="text-[1.5rem]">Thanks, we have your request</h2>
        <p className="mt-2 max-w-[50ch] text-[16px] text-muted">We&apos;ll write to {f.email.trim()} within two working days to set up your account. Nothing else is sent to that address.</p>
      </div>
    );
  }
  const err = touched && !emailOk;
  return (
    <form noValidate onSubmit={(e) => { e.preventDefault(); setTouched(true); if (emailOk) send.mutate(); }} className="space-y-5 rounded-lg border border-line bg-white p-6 sm:p-8">
      <div className="grid gap-5 sm:grid-cols-2">
        <label className="block text-[15px] font-medium">Your name<input className={input} autoComplete="name" value={f.name} onChange={set("name")} /></label>
        <label className="block text-[15px] font-medium">Work email
          <input className={cx(input, err && "border-danger")} type="email" autoComplete="email" required aria-invalid={err} aria-describedby={err ? "af-email-err" : undefined}
            value={f.email} onChange={set("email")} onBlur={() => f.email && setTouched(true)} />
          {err && <span id="af-email-err" className="mt-1 block text-[14px] font-normal text-danger">Enter an email like you@company.com.</span>}
        </label>
        <label className="block text-[15px] font-medium">Company<input className={input} autoComplete="organization" value={f.company} onChange={set("company")} /></label>
        <label className="block text-[15px] font-medium">Website <span className="font-normal text-muted">(optional)</span><input className={input} inputMode="url" placeholder="yourcompany.com" value={f.website} onChange={set("website")} /></label>
      </div>
      <label className="block text-[15px] font-medium">What do you sell, and to whom?
        <textarea className={cx(input, "min-h-24")} value={f.sells} onChange={set("sells")} />
        <span className="mt-1 block text-[14px] font-normal text-muted">One line is enough, for example: React developers for US startups.</span>
      </label>
      <label className="block text-[15px] font-medium">Plan
        <select className={input} value={f.plan} onChange={set("plan")}>
          <option value="">Not sure yet</option>
          {plans.data?.plans.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </label>
      <div aria-hidden className="absolute -left-[9999px] h-0 w-0 overflow-hidden"><label>Company URL<input tabIndex={-1} autoComplete="off" value={f.company_url} onChange={set("company_url")} /></label></div>
      {send.isError && <p className="rounded-lg bg-danger-tint px-3.5 py-2.5 text-[15px] text-danger">{(send.error as Error).message || "The request didn't go through. Try again in a minute."}</p>}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-[14px] text-muted">We only use your email to set up your account.</p>
        <button type="submit" className={btn} disabled={send.isPending}>{send.isPending ? "Sending..." : "Request access"}</button>
      </div>
    </form>
  );
}
