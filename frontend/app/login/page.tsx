"use client";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, ApiError, setCsrf } from "@/lib/api";
import { useAuth } from "@/components/providers";
import { Button, Field, Input, PasswordInput } from "@/components/ui";
import { AuthLayout } from "@/components/auth-layout";

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const { me, refresh } = useAuth();
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [unverified, setUnverified] = useState(false);
  const [resent, setResent] = useState(false);
  const [needCode, setNeedCode] = useState(false);
  const [code, setCode] = useState("");
  const next = params.get("next");
  const safeNext = next && /^\/(?![\/\\])[\w\-./?=&%]*$/.test(next) && next !== "/" ? next : "/overview";

  useEffect(() => { if (me?.authenticated) router.replace(safeNext); }, [me, router, safeNext]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!user.trim()) { setError("Enter your email."); return; }
    if (!password) { setError("Enter your password."); return; }
    if (needCode && !code.trim()) { setError("Enter the code from your authenticator app."); return; }
    setBusy(true);
    setError("");
    try {
      const r = await api.post<{ csrf: string; first_login: boolean }>("/auth/login", { user: user.trim(), password, ...(needCode ? { code: code.trim() } : {}) });
      setCsrf(r.csrf);
      await refresh();
      router.replace(r.first_login ? "/settings?tab=security&first=1" : safeNext);
    } catch (err) {
      setUnverified(err instanceof ApiError && err.code === "unverified");
      if (err instanceof ApiError && err.code === "code_required") { setNeedCode(true); setError(""); return; }
      setError(err instanceof Error ? err.message : "Login failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {params.get("expired") && <p className="rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-[13px] text-amber">Your session ended. Log in again to continue.</p>}
      <Field label="Email" htmlFor="user"><Input id="user" autoComplete="username" inputMode="email" value={user} onChange={(e) => setUser(e.target.value)} autoFocus /></Field>
      <Field label="Password" htmlFor="password" error={error}>
        <PasswordInput id="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      </Field>
      {needCode && (
        <Field label="Code from your authenticator app" htmlFor="code" hint="6 digits, or one of your recovery codes.">
          <Input id="code" autoComplete="one-time-code" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} autoFocus />
        </Field>
      )}
      <Button type="submit" variant="primary" loading={busy} className="w-full">{needCode ? "Verify and log in" : "Log in"}</Button>
      {unverified && (resent
        ? <p className="text-[13px] text-muted">If that email has an account, a new confirmation link is on its way.</p>
        : <button type="button" className="text-[13px] font-medium text-pine hover:underline" onClick={async () => { await api.post("/auth/resend-verify", { email: user.trim() }).catch(() => null); setResent(true); }}>Send a new confirmation link</button>)}
      <div className="flex justify-between text-[13px]">
        <a href="/forgot" className="text-muted hover:text-ink">Forgot password?</a>
        <a href="/signup" className="font-medium text-pine hover:underline">Create an account</a>
      </div>
    </form>
  );
}

export default function LoginPage() {
  return (
    <AuthLayout title="Log in to AdxLead" subtitle="Your sales workspace.">
      <Suspense fallback={null}><LoginForm /></Suspense>
    </AuthLayout>
  );
}
