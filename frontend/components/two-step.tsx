"use client";
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import qrcode from "qrcode-generator";
import { CheckCircle2, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button, ErrorState, Field, Input, PasswordInput, SkeletonRows } from "@/components/ui";
import { FoldPanel } from "@/components/ui/fold";
import { useToast } from "@/components/ui/feedback";

type Status = { enabled: boolean; recovery_left: number };

/** The QR code is drawn here in the browser, so the secret never goes to another service. */
function Qr({ uri }: { uri: string }) {
  const src = useMemo(() => { const q = qrcode(0, "M"); q.addData(uri); q.make(); return q.createDataURL(5, 4); }, [uri]);
  // eslint-disable-next-line @next/next/no-img-element
  return <img data-private="" src={src} alt="QR code for your authenticator app" width={200} height={200} className="rounded-md border border-line bg-white" />;
}

/** Two-step sign-in for the platform owner: a code from an authenticator app after the password. */
export function TwoStepPanel() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["2fa"], queryFn: () => api.get<Status>("/settings/2fa") });
  const [setup, setSetup] = useState<{ secret: string; uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [offPw, setOffPw] = useState("");
  const [offCode, setOffCode] = useState("");
  const start = useMutation({ mutationFn: () => api.post<{ secret: string; uri: string }>("/settings/2fa/start"), onSuccess: (d) => { setSetup(d); setCode(""); }, onError: toast.error });
  const confirm = useMutation({
    mutationFn: () => api.post<Status & { recovery_codes: string[] }>("/settings/2fa/confirm", { code }),
    onSuccess: (d) => { setCodes(d.recovery_codes); setSetup(null); qc.setQueryData(["2fa"], { enabled: d.enabled, recovery_left: d.recovery_left }); toast.success("Two-step sign-in is on"); },
    onError: toast.error,
  });
  const off = useMutation({
    mutationFn: () => api.post<Status>("/settings/2fa/disable", { password: offPw, code: offCode }),
    onSuccess: (d) => { qc.setQueryData(["2fa"], d); setOffPw(""); setOffCode(""); toast.success("Two-step sign-in is off"); },
    onError: toast.error,
  });

  return (
    <FoldPanel id="settings:two-step" forceOpen={!!codes || !!setup} title={<span className="inline-flex items-center gap-2"><ShieldCheck className="size-4 text-muted" /> Two-step sign-in</span>}
      badge={q.data?.enabled ? <Badge tone="bg-pine-tint text-pine">On</Badge> : undefined}
      guide={{ what: "A 6-digit code from your phone is asked for after your password, so a stolen password alone can't open the account.",
        steps: ["Install an authenticator app on your phone (Google Authenticator, Microsoft Authenticator, 1Password or Authy).", "Press Set up two-step sign-in and scan the code with the app.", "Type the 6-digit code the app shows, then save the recovery codes somewhere safe."] }}>
      {q.error ? <ErrorState error={q.error} retry={q.refetch} /> : !q.data ? <SkeletonRows rows={2} /> : (
        <div className="space-y-4 text-[13px]">
          <p className="max-w-[72ch] text-muted">Your account runs every customer account, so a password alone shouldn&apos;t be enough. With this on, signing in also asks for a 6-digit code from an app on your phone (Google Authenticator, Microsoft Authenticator, 1Password, Authy).</p>

          {codes && (
            <div className="rounded-[var(--radius-control)] border border-amber/40 bg-amber-tint p-3">
              <p className="font-medium text-amber">Save these recovery codes now. They are shown only once.</p>
              <p className="mt-1 text-muted">If you lose your phone, each code signs you in once. Keep them in a password manager or on paper, not on this server.</p>
              <ul data-private="" className="num mt-2 grid grid-cols-2 gap-1 font-mono text-[13px] sm:grid-cols-5">{codes.map((c) => <li key={c}>{c}</li>)}</ul>
              <div className="mt-3 flex gap-2">
                <Button size="sm" type="button" onClick={() => { navigator.clipboard?.writeText(codes.join("\n")); toast.success("Copied"); }}>Copy codes</Button>
                <Button size="sm" type="button" variant="ghost" onClick={() => setCodes(null)}>I&apos;ve saved them</Button>
              </div>
            </div>
          )}

          {q.data.enabled ? (
            <>
              <p className="flex flex-wrap items-center gap-2"><Badge tone="bg-pine-tint text-pine"><CheckCircle2 className="size-3" /> On</Badge>{q.data.recovery_left} recovery code{q.data.recovery_left === 1 ? "" : "s"} left.</p>
              <form className="grid max-w-xl gap-3 border-t border-line pt-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); off.mutate(); }}>
                <Field label="Password" htmlFor="off-pw"><PasswordInput id="off-pw" autoComplete="current-password" value={offPw} onChange={(e) => setOffPw(e.target.value)} /></Field>
                <Field label="Code from the app" htmlFor="off-code"><Input data-private="" id="off-code" autoComplete="one-time-code" inputMode="numeric" value={offCode} onChange={(e) => setOffCode(e.target.value)} /></Field>
                <Button type="submit" variant="ghost" loading={off.isPending} disabled={!offPw || !offCode}>Turn off</Button>
              </form>
            </>
          ) : setup ? (
            <div className="flex flex-wrap items-start gap-5">
              <Qr uri={setup.uri} />
              <form className="max-w-sm space-y-3" onSubmit={(e) => { e.preventDefault(); confirm.mutate(); }}>
                <p>1. In your authenticator app, add an account and scan this code.</p>
                <p className="text-muted">Can&apos;t scan? Enter this key: <span data-private="" className="font-mono text-ink break-all">{setup.secret.replace(/(.{4})/g, "$1 ").trim()}</span></p>
                <Field label="2. Enter the 6-digit code the app shows" htmlFor="setup-code"><Input data-private="" id="setup-code" autoComplete="one-time-code" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} autoFocus /></Field>
                <div className="flex gap-2">
                  <Button type="submit" variant="primary" loading={confirm.isPending} disabled={code.replace(/\D/g, "").length !== 6}>Turn on</Button>
                  <Button type="button" variant="ghost" onClick={() => setSetup(null)}>Cancel</Button>
                </div>
              </form>
            </div>
          ) : (
            <Button type="button" variant="primary" loading={start.isPending} onClick={() => start.mutate()}>Set up two-step sign-in</Button>
          )}
        </div>
      )}
    </FoldPanel>
  );
}
