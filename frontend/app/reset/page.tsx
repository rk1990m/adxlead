"use client";
import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { AuthLayout } from "@/components/auth-layout";
import { Button, Field, PasswordInput } from "@/components/ui";

export default function ResetPage() {
  const [token, setToken] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  useEffect(() => {
    setToken(new URLSearchParams(window.location.search).get("token") || "");
    window.history.replaceState(null, "", "/reset");
  }, []);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (password.length < 10) return setError("Use at least 10 characters.");
    setBusy(true); setError("");
    try { await api.post("/auth/reset", { token, password }); setDone(true); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Something went wrong."); }
    finally { setBusy(false); }
  }
  return (
    <AuthLayout title={done ? "Password changed" : "Set a new password"}>
      {done
        ? <><p className="text-[15px] text-muted">You can log in with your new password. Other devices were signed out.</p><a href="/login" className="mt-6 inline-block text-[14px] font-medium text-pine hover:underline">Log in</a></>
        : <form onSubmit={submit} className="space-y-4" noValidate>
            <Field label="New password" htmlFor="password" hint="At least 10 characters." error={error}><PasswordInput id="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} autoFocus /></Field>
            <Button type="submit" variant="primary" loading={busy} className="w-full">Save password</Button>
          </form>}
    </AuthLayout>
  );
}
