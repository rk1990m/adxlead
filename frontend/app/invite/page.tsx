"use client";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api";
import { AuthLayout } from "@/components/auth-layout";
import { Button, Checkbox, Field, Input, PasswordInput, SkeletonRows } from "@/components/ui";

/** Accept a team invite: pick a name and password. The link itself proves the email address. */
function InviteForm() {
  const token = useSearchParams().get("token") || "";
  const info = useQuery({ queryKey: ["invite", token], queryFn: () => api.get<{ email: string; account: string }>(`/auth/invite?token=${encodeURIComponent(token)}`), enabled: !!token, retry: false });
  const [f, setF] = useState({ name: "", password: "", accept_terms: false });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  if (!token || info.error) {
    return (
      <AuthLayout title="This invite can't be used">
        <p className="text-[15px] leading-relaxed text-muted">{info.error instanceof ApiError ? info.error.message : "The link is incomplete. Ask the person who invited you to send a new one."}</p>
        <a href="/login" className="mt-6 inline-block text-[14px] font-medium text-pine hover:underline">Go to log in</a>
      </AuthLayout>
    );
  }
  if (!info.data) return <AuthLayout title="Join your team"><SkeletonRows rows={3} /></AuthLayout>;
  if (done) {
    return (
      <AuthLayout title="You're in">
        <p className="text-[15px] leading-relaxed text-muted">Your login for <b className="text-ink">{info.data.account}</b> is ready. Log in with <b className="text-ink">{info.data.email}</b> and the password you just chose.</p>
        <a href="/login" className="mt-6 inline-block text-[14px] font-medium text-pine hover:underline">Log in</a>
      </AuthLayout>
    );
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!f.name.trim()) return setError("Enter your name.");
    if (f.password.length < 10) return setError("Use at least 10 characters for the password.");
    if (!f.accept_terms) return setError("Please accept the terms to continue.");
    setBusy(true); setError("");
    try {
      await api.post("/auth/accept-invite", { token, ...f });
      setDone(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout title={`Join ${info.data.account}`} subtitle={`You're invited as ${info.data.email}.`}>
      <form onSubmit={submit} className="space-y-4" noValidate>
        <Field label="Your name" htmlFor="name"><Input id="name" autoComplete="name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} autoFocus /></Field>
        <Field label="Choose a password" htmlFor="password" hint="At least 10 characters. A short sentence works well." error={error}>
          <PasswordInput id="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        </Field>
        <Checkbox checked={f.accept_terms} onChange={(e) => setF({ ...f, accept_terms: e.target.checked })} label={<span className="text-[13px] leading-snug">I agree to the <a href="/terms" target="_blank" className="text-pine underline">terms</a>, <a href="/acceptable-use" target="_blank" className="text-pine underline">acceptable use policy</a> and <a href="/privacy" target="_blank" className="text-pine underline">privacy policy</a>.</span>} />
        <Button type="submit" variant="primary" loading={busy} className="w-full">Join the team</Button>
      </form>
    </AuthLayout>
  );
}

export default function InvitePage() {
  return <Suspense fallback={null}><InviteForm /></Suspense>;
}
