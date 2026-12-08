"use client";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { AuthLayout } from "@/components/auth-layout";
import { Button, Checkbox, Field, Input, PasswordInput } from "@/components/ui";

/** Sign-up: business email only; confirming the email starts the trial (unless the owner turned auto-approve off). */
export default function SignupPage() {
  const [f, setF] = useState({ name: "", company: "", website: "", email: "", password: "", accept_terms: false, website_url: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const started = useRef(0);
  useEffect(() => { started.current = Date.now(); }, []);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!f.name.trim() || !f.company.trim()) return setError("Enter your name and your company's name.");
    if (!/^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$/.test(f.email.trim())) return setError("Enter a valid work email.");
    if (f.password.length < 10) return setError("Use at least 10 characters for the password.");
    if (!f.accept_terms) return setError("Please accept the terms to continue.");
    setBusy(true); setError("");
    try {
      await api.post("/auth/signup", { ...f, email: f.email.trim(), started_at: started.current });
      setDone(true);
      window.location.assign("/welcome?from=signup");     // a website page, so Google Tag Manager can count the sign-up
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign-up failed. Try again.");
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <AuthLayout title="Check your email">
        <p className="text-[15px] leading-relaxed text-muted">We sent a confirmation link to <b className="text-ink">{f.email.trim()}</b>. Open it to confirm your address.</p>
        <p className="mt-3 text-[15px] leading-relaxed text-muted">Open the link in that email to confirm your address. Your 14-day free trial starts as soon as you confirm, with no card needed.</p>
        <a href="/login" className="mt-6 inline-block text-[14px] font-medium text-pine hover:underline">Go to log in</a>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Create your AdxLead account" subtitle="Free 14-day trial. No card needed.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <Field label="Your name" htmlFor="name"><Input id="name" autoComplete="name" value={f.name} onChange={set("name")} autoFocus /></Field>
        <Field label="Company" htmlFor="company"><Input id="company" autoComplete="organization" value={f.company} onChange={set("company")} /></Field>
        <Field label="Website (optional)" htmlFor="website"><Input id="website" inputMode="url" placeholder="yourbusiness.com" value={f.website} onChange={set("website")} /></Field>
        <Field label="Work email" htmlFor="email" hint="Gmail, Outlook and other free mailboxes can't be used."><Input id="email" type="email" autoComplete="email" value={f.email} onChange={set("email")} /></Field>
        <Field label="Password" htmlFor="password" hint="At least 10 characters. A short sentence works well."><PasswordInput id="password" autoComplete="new-password" value={f.password} onChange={set("password")} /></Field>
        {/* honeypot: hidden from people, bots fill it */}
        <div aria-hidden className="absolute -left-[9999px] h-0 w-0 overflow-hidden"><label>Website URL<input tabIndex={-1} autoComplete="off" value={f.website_url} onChange={set("website_url")} /></label></div>
        <Checkbox checked={f.accept_terms} onChange={set("accept_terms")} label={<span className="text-[13px] leading-snug">I agree to the <a href="/terms" target="_blank" className="text-pine underline">terms</a>, <a href="/acceptable-use" target="_blank" className="text-pine underline">acceptable use policy</a>, <a href="/privacy" target="_blank" className="text-pine underline">privacy policy</a> and <a href="/refunds" target="_blank" className="text-pine underline">refund policy</a>. I understand that leads come from public sources and may also be found by other users, that opt-outs and complaints apply across all users, that businesses whose interest in an offer ended may be suggested to other users (never saying with whom), and that spam or misuse closes the account without a refund.</span>} />
        {error && <p role="alert" className="text-[13px] text-danger">{error}</p>}
        <Button type="submit" variant="primary" loading={busy} className="w-full">Create account</Button>
        <p className="text-center text-[13px] text-muted">Already have an account? <a href="/login" className="font-medium text-pine hover:underline">Log in</a></p>
      </form>
    </AuthLayout>
  );
}
