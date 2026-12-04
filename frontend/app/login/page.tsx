"use client";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, setCsrf } from "@/lib/api";
import { useAuth } from "@/components/providers";
import { Button, Field, Input, PasswordInput } from "@/components/ui";

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const { me, refresh } = useAuth();
  const [user, setUser] = useState("admin");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const next = params.get("next");
  const safeNext = next && next.startsWith("/") && !next.startsWith("//") && next !== "/" ? next : "/overview";

  useEffect(() => { if (me?.authenticated) router.replace(safeNext); }, [me, router, safeNext]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!password) { setError("Enter your password."); return; }
    setBusy(true);
    setError("");
    try {
      const r = await api.post<{ csrf: string; first_login: boolean }>("/auth/login", { user, password });
      setCsrf(r.csrf);
      await refresh();
      router.replace(r.first_login ? "/settings?tab=security&first=1" : safeNext);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {params.get("expired") && <p className="rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-[13px] text-amber">Your session ended. Log in again to continue.</p>}
      <Field label="User name" htmlFor="user"><Input id="user" autoComplete="username" value={user} onChange={(e) => setUser(e.target.value)} /></Field>
      <Field label="Password" htmlFor="password" error={error}>
        <PasswordInput id="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} autoFocus />
      </Field>
      <Button type="submit" variant="primary" loading={busy} className="w-full">Log in</Button>
      {me?.first_login && (
        <p className="text-[12.5px] leading-relaxed text-muted">
          First time here? Your first password is on the server in <code className="rounded bg-sunken px-1">/opt/cloudesk-sales-agent/data/FIRST_LOGIN_PASSWORD.txt</code>. The update script prints it.
        </p>
      )}
    </form>
  );
}

export default function LoginPage() {
  return (
    <main className="grid min-h-screen lg:grid-cols-[1fr_minmax(420px,520px)]">
      <section className="hidden flex-col justify-between bg-pine-deep p-10 text-white lg:flex">
        <div className="flex items-center gap-2 text-[15px] font-semibold">
          <span className="grid size-7 place-items-center rounded-[7px] bg-white text-pine-deep">A</span> AdxLead
        </div>
        <div className="max-w-[460px]">
          <p className="text-[30px] font-semibold leading-[1.15] tracking-[-0.02em]">Find better leads. Automate your sales. Close more deals.</p>
          <ol className="mt-8 space-y-3 text-[14px] text-white/80">
            {["Finds companies that need you", "Audits their website and finds the decision maker", "Writes and sends personal emails, then follows up",
              "Answers replies and books calls", "Sends the proposal and payment link"].map((s, i) => (
              <li key={s} className="flex gap-3"><span className="num w-5 text-white/50">{i + 1}</span>{s}</li>
            ))}
          </ol>
        </div>
        <p className="text-[12px] text-white/50">adxlead.com</p>
      </section>
      <section className="flex items-center justify-center p-6">
        <div className="w-full max-w-[360px]">
          <h1 className="text-[22px] font-semibold tracking-[-0.015em]">Log in to AdxLead</h1>
          <p className="mb-6 mt-1 text-sm text-muted">Your sales workspace.</p>
          <Suspense fallback={null}><LoginForm /></Suspense>
        </div>
      </section>
    </main>
  );
}
