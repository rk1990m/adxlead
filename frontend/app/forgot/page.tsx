"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { AuthLayout } from "@/components/auth-layout";
import { Button, Field, Input } from "@/components/ui";

export default function ForgotPage() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!email.trim()) return;
    setBusy(true);
    await api.post("/auth/forgot", { email: email.trim() }).catch(() => null);
    setBusy(false); setSent(true);
  }
  return (
    <AuthLayout title="Reset your password" subtitle={sent ? undefined : "We'll email you a link to set a new one."}>
      {sent
        ? <><p className="text-[15px] leading-relaxed text-muted">If <b className="text-ink">{email.trim()}</b> has an AdxLead account, a reset link is on its way. It works for one hour.</p>
            <a href="/login" className="mt-6 inline-block text-[14px] font-medium text-pine hover:underline">Back to log in</a></>
        : <form onSubmit={submit} className="space-y-4" noValidate>
            <Field label="Work email" htmlFor="email"><Input id="email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></Field>
            <Button type="submit" variant="primary" loading={busy} className="w-full">Send reset link</Button>
            <p className="text-center text-[13px]"><a href="/login" className="text-muted hover:text-ink">Back to log in</a></p>
          </form>}
    </AuthLayout>
  );
}
