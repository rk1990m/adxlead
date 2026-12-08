"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { cx } from "@/components/ui";
import { btn } from "./styles";
import { track } from "./track";


const field = "w-full rounded-lg border border-line-strong bg-white px-3.5 py-2.5 text-[16px] outline-none transition-colors duration-150 focus:border-lav-ink";

type Tone = "ok" | "warn" | "bad" | "none";
const TONE: Record<Tone, string> = { ok: "bg-pine", warn: "bg-amber", bad: "bg-danger", none: "bg-faint" };

function Mark({ tone, children }: { tone: Tone; children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2 text-[14px] font-medium">
      <span aria-hidden className={cx("h-2 w-2 rounded-full", TONE[tone])} />{children}
    </span>
  );
}

/** Shared form: one or two inputs, keeps the query in the address bar so a result can be shared or reloaded. */
function useTool<T>(path: string, keys: string[]) {
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(keys.map((k) => [k, ""])));
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(v: Record<string, string>) {
    if (!v[keys[0]].trim()) { setError("Enter something to check."); return; }
    setBusy(true); setError(""); setData(null);
    const qs = new URLSearchParams(Object.entries(v).filter(([, x]) => x.trim()).map(([k, x]) => [k, x.trim()])).toString();
    window.history.replaceState(null, "", `?${qs}`);
    track("tool_used", { tool: path.split("/").pop() || "" });
    try {
      setData(await api.get<T>(`${path}?${qs}`));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    const p = new URLSearchParams(window.location.search);
    const v = Object.fromEntries(keys.map((k) => [k, p.get(k) || ""]));
    if (v[keys[0]]) { setValues(v); run(v); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return { values, setValues, data, error, busy, run };
}

function Shell({ onSubmit, children, busy, button, error }: {
  onSubmit: () => void; children: React.ReactNode; busy: boolean; button: string; error: string;
}) {
  return (
    <form className="rounded-lg border border-line bg-white p-5 sm:p-6" onSubmit={(e) => { e.preventDefault(); onSubmit(); }}>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">{children}
        <button type="submit" className={cx(btn, "shrink-0 disabled:opacity-60")} disabled={busy}>{busy ? "Checking…" : button}</button>
      </div>
      {error && <p role="alert" className="mt-3 text-[15px] text-danger">{error}</p>}
      <p className="mt-3 text-[13px] text-muted">Free, no sign-up. We don't store what you check.</p>
    </form>
  );
}

function Result({ children }: { children: React.ReactNode }) {
  return <div aria-live="polite" className="mt-6 rounded-lg border border-line bg-white">{children}</div>;
}

function Copy({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" className="text-[13px] font-medium text-lav-ink hover:underline"
      onClick={() => navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); })}>
      {done ? "Copied" : "Copy"}
    </button>
  );
}

function NextStep({ text, tool, target }: { text: string; tool: string; target: string }) {
  return (
    <>
      <p className="border-t border-line px-5 py-4 text-[15px] text-muted sm:px-6">
        {text} <Link href="/features" className="text-lav-ink underline underline-offset-4">See how AdxLead does it</Link>.
      </p>
      <ShareBar tool={tool} target={target} />
    </>
  );
}

/** Share the result (the link re-runs the check; nothing is stored), print or save it as a PDF, or get it by email. */
function ShareBar({ tool, target }: { tool: string; target: string }) {
  const [copied, setCopied] = useState(false);
  const [email, setEmail] = useState("");
  const [hp, setHp] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "sent">("idle");
  const [err, setErr] = useState("");
  const canLink = tool !== "email-spam-checker";
  const small = "inline-flex min-h-12 items-center rounded-lg border border-line-strong bg-white px-4 text-[15px] font-medium hover:border-ink";
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(""); setState("busy");
    try {
      await api.post("/public/tools/report-email", { tool, target, email, website_url: hp });
      setState("sent"); track("generate_lead", { form: "tool_report", tool });
    } catch (x) { setErr(x instanceof ApiError ? x.message : "Couldn't send it. Try again."); setState("idle"); }
  };
  return (
    <div className="no-print border-t border-line px-5 py-5 sm:px-6">
      <div className="flex flex-wrap gap-3">
        {canLink && <button type="button" className={small} onClick={() => navigator.clipboard?.writeText(window.location.href).then(() => {
          setCopied(true); setTimeout(() => setCopied(false), 1500); track("report_shared", { tool, how: "link" }); })}>{copied ? "Link copied" : "Copy share link"}</button>}
        <button type="button" className={small} onClick={() => { track("report_shared", { tool, how: "print" }); window.print(); }}>Print or save as PDF</button>
      </div>
      {canLink && <p className="mt-2 text-[13px] text-muted">The link runs the same check again when it&apos;s opened. Nothing is stored.</p>}
      {state === "sent" ? <p role="status" className="mt-4 text-[15px]">Sent. Check your inbox for the report and the checklist.</p> : (
        <form onSubmit={send} className="mt-5">
          <label className="block text-[15px] font-medium">Email me this report and a 10-point deliverability checklist
            <span className="mt-1.5 flex flex-col gap-2 sm:flex-row">
              <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" autoComplete="email"
                className="min-h-12 flex-1 rounded-lg border border-line-strong bg-white px-3 text-[16px] font-normal outline-none focus:border-ink" />
              <button type="submit" className={btn} disabled={state === "busy"}>{state === "busy" ? "Sending…" : "Email it to me"}</button>
            </span>
          </label>
          <div aria-hidden className="absolute -left-[9999px] h-0 w-0 overflow-hidden"><label>Website<input tabIndex={-1} autoComplete="off" value={hp} onChange={(e) => setHp(e.target.value)} /></label></div>
          <p className="mt-2 text-[13px] text-muted">We&apos;ll email the report once. AdxLead may follow up about finding clients; reply STOP any time and we won&apos;t write again.</p>
          {err && <p role="alert" className="mt-2 text-[14px] text-danger">{err}</p>}
        </form>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ SPF / DKIM / DMARC
type Fix = { what: string; type: string; host: string; value: string; note: string };
type DnsResult = {
  domain: string; level: "ok" | "warning" | "bad" | "unknown"; free?: boolean; summary: string; mx?: boolean;
  spf?: { ok: boolean; record: string; warning?: string }; dkim?: { ok: boolean; selector: string };
  dmarc?: { ok: boolean; record: string; note?: string }; fixes?: Fix[];
};
const levelTone = (l: string): Tone => (l === "ok" ? "ok" : l === "warning" ? "warn" : l === "bad" ? "bad" : "none");
const levelWord = (l: string) => ({ ok: "Ready to send", warning: "Almost there", bad: "Needs fixing", unknown: "Couldn't check" }[l] || l);

export function DnsTool() {
  const t = useTool<DnsResult>("/public/tools/dns", ["domain", "selector"]);
  const d = t.data;
  const rows = d && !d.free && d.spf ? [
    { name: "SPF", ok: d.spf.ok, warn: !!d.spf.warning, value: d.spf.record || "No SPF record found", note: d.spf.warning },
    { name: "DKIM", ok: !!d.dkim?.ok, warn: !d.dkim?.ok, value: d.dkim?.ok ? `Found with selector "${d.dkim.selector}"` : "Not found with common selectors", note: "" },
    { name: "DMARC", ok: d.dmarc!.ok, warn: false, value: d.dmarc!.record || "No DMARC record found", note: d.dmarc!.note },
    { name: "MX", ok: !!d.mx, warn: false, value: d.mx ? "Found, so replies can arrive" : "No MX record, so replies can't arrive", note: "" },
  ] : [];
  return (
    <>
      <Shell onSubmit={() => t.run(t.values)} busy={t.busy} button="Check domain" error={t.error}>
        <label className="block flex-1 text-[14px] font-medium">Domain
          <input className={cx(field, "mt-1.5")} value={t.values.domain} placeholder="yourbusiness.com" inputMode="url" autoComplete="off"
            onChange={(e) => t.setValues({ ...t.values, domain: e.target.value })} />
        </label>
        <label className="block text-[14px] font-medium sm:w-48">DKIM selector <span className="font-normal text-muted">(optional)</span>
          <input className={cx(field, "mt-1.5")} value={t.values.selector} placeholder="e.g. s1" autoComplete="off"
            onChange={(e) => t.setValues({ ...t.values, selector: e.target.value })} />
        </label>
      </Shell>
      {d && (
        <Result>
          <div className="px-5 py-5 sm:px-6">
            <Mark tone={levelTone(d.level)}>{levelWord(d.level)}</Mark>
            <h2 className="mt-2 text-[22px]">{d.domain}</h2>
            <p className="mt-1 max-w-[66ch] text-[16px] text-muted">{d.summary}</p>
          </div>
          {rows.length > 0 && (
            <dl className="divide-y divide-line border-t border-line">
              {rows.map((r) => (
                <div key={r.name} className="grid gap-1 px-5 py-4 sm:grid-cols-[7rem_9rem_1fr] sm:px-6">
                  <dt className="font-medium">{r.name}</dt>
                  <dd><Mark tone={r.ok ? (r.warn ? "warn" : "ok") : r.name === "DKIM" ? "warn" : "bad"}>{r.ok ? (r.warn ? "Check" : "Passed") : r.name === "DKIM" ? "Not found" : "Missing"}</Mark></dd>
                  <dd className="break-all font-mono text-[13px] text-muted">{r.value}{r.note && <span className="mt-1 block font-sans text-[14px]">{r.note}</span>}</dd>
                </div>
              ))}
            </dl>
          )}
          {!!d.fixes?.length && (
            <div className="border-t border-line px-5 py-5 sm:px-6">
              <h3 className="text-[17px] font-medium">Records to add in your DNS</h3>
              <p className="mt-1 text-[14px] text-muted">Add these where your domain is managed (GoDaddy, BigRock, Cloudflare, Hostinger…). Changes can take up to a few hours to show.</p>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[34rem] text-left text-[14px]">
                  <thead className="text-muted"><tr><th className="py-2 pr-4 font-medium">For</th><th className="py-2 pr-4 font-medium">Type</th><th className="py-2 pr-4 font-medium">Host / name</th><th className="py-2 font-medium">Value</th></tr></thead>
                  <tbody className="divide-y divide-line border-t border-line">
                    {d.fixes.map((f, i) => (
                      <tr key={i} className="align-top">
                        <td className="py-3 pr-4 font-medium">{f.what}</td>
                        <td className="py-3 pr-4">{f.type}</td>
                        <td className="py-3 pr-4 font-mono text-[13px]">{f.host}</td>
                        <td className="py-3"><span className="break-all font-mono text-[13px]">{f.value}</span> {f.value.startsWith("v=") && <Copy text={f.value} />}
                          <span className="mt-1 block text-[13px] text-muted">{f.note}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 text-[14px] text-muted">Step by step: <Link href="/help/spf-dkim-dmarc" className="text-lav-ink underline underline-offset-4">Set up SPF, DKIM and DMARC</Link>.</p>
            </div>
          )}
          <NextStep tool="dmarc-checker" target={d.domain} text="AdxLead checks these records on every mailbox you connect, every day, and slows sending until they're right." />
        </Result>
      )}
    </>
  );
}

// ------------------------------------------------------------------ blacklists
type BlCheck = { target: string; what: string; list: string; link: string; status: "listed" | "clean" | "unknown" };
type BlResult = { query: string; level: "ok" | "bad" | "unknown"; summary: string; checks: BlCheck[]; ips: { ip: string; what: string }[]; unknown: number };

export function BlacklistTool() {
  const t = useTool<BlResult>("/public/tools/blacklist", ["q"]);
  const d = t.data;
  const byTarget = d ? Array.from(new Set(d.checks.map((c) => c.target))) : [];
  return (
    <>
      <Shell onSubmit={() => t.run(t.values)} busy={t.busy} button="Check blacklists" error={t.error}>
        <label className="block flex-1 text-[14px] font-medium">Domain or IPv4 address
          <input className={cx(field, "mt-1.5")} value={t.values.q} placeholder="yourbusiness.com or 203.0.113.10" autoComplete="off"
            onChange={(e) => t.setValues({ q: e.target.value })} />
        </label>
      </Shell>
      {d && (
        <Result>
          <div className="px-5 py-5 sm:px-6">
            <Mark tone={d.level === "ok" ? "ok" : d.level === "bad" ? "bad" : "none"}>{d.level === "ok" ? "Not listed" : d.level === "bad" ? "Listed" : "Couldn't check"}</Mark>
            <h2 className="mt-2 text-[22px]">{d.query}</h2>
            <p className="mt-1 max-w-[66ch] text-[16px] text-muted">{d.summary}</p>
          </div>
          {byTarget.map((target) => {
            const list = d.checks.filter((c) => c.target === target);
            return (
              <div key={target} className="border-t border-line px-5 py-4 sm:px-6">
                <h3 className="text-[16px] font-medium">{target} <span className="font-normal text-muted">· {list[0].what}</span></h3>
                <ul className="mt-2 grid gap-x-8 gap-y-1.5 sm:grid-cols-2">
                  {list.map((c) => (
                    <li key={c.list} className="flex items-center justify-between gap-3 text-[15px]">
                      <a href={c.link} target="_blank" rel="noopener noreferrer" className="hover:text-lav-ink">{c.list}</a>
                      <Mark tone={c.status === "listed" ? "bad" : c.status === "clean" ? "ok" : "none"}>
                        {c.status === "listed" ? "Listed" : c.status === "clean" ? "Not listed" : "Couldn't check"}</Mark>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
          {d.unknown > 0 && <p className="border-t border-line px-5 py-3 text-[14px] text-muted sm:px-6">"Couldn't check" means the list didn't answer in time or limits lookups. It is not a listing.</p>}
          <NextStep tool="blacklist-checker" target={t.values.q} text="AdxLead watches bounces on every mailbox and pauses one before its reputation is damaged." />
        </Result>
      )}
    </>
  );
}

// ------------------------------------------------------------------ website audit
type AuditItem = { code: string; ok: boolean; text: string };
type AuditResult = { url: string; title: string; load_seconds: number; platform: string; tech: string[]; passed: number; total: number; groups: { title: string; items: AuditItem[] }[] };

export function AuditTool() {
  const t = useTool<AuditResult>("/public/tools/audit", ["url"]);
  const d = t.data;
  return (
    <>
      <Shell onSubmit={() => t.run(t.values)} busy={t.busy} button="Audit website" error={t.error}>
        <label className="block flex-1 text-[14px] font-medium">Website address
          <input className={cx(field, "mt-1.5")} value={t.values.url} placeholder="yourbusiness.com" inputMode="url" autoComplete="off"
            onChange={(e) => t.setValues({ url: e.target.value })} />
        </label>
      </Shell>
      {d && (
        <Result>
          <div className="px-5 py-5 sm:px-6">
            <p className="text-[15px] text-muted"><span className="text-[28px] font-semibold text-ink">{d.passed}</span> of {d.total} checks passed</p>
            <h2 className="mt-1 text-[20px] [overflow-wrap:anywhere]">{d.title || d.url}</h2>
            <p className="mt-1 text-[14px] text-muted [overflow-wrap:anywhere]">{[d.url, `loaded in ${d.load_seconds}s`, Array.from(new Set([d.platform, ...d.tech].filter(Boolean))).join(", ")].filter(Boolean).join(", ")}</p>
          </div>
          {d.groups.map((g) => (
            <div key={g.title} className="border-t border-line px-5 py-4 sm:px-6">
              <h3 className="text-[16px] font-medium">{g.title}</h3>
              <ul className="mt-2 space-y-2">
                {g.items.map((i) => (
                  <li key={i.code} className="grid grid-cols-[1.25rem_1fr] gap-2 text-[15px]">
                    <span aria-hidden className={cx("mt-2 h-2 w-2 rounded-full", i.ok ? "bg-pine" : "bg-danger")} />
                    <span className={i.ok ? "text-muted" : ""}><span className="sr-only">{i.ok ? "Passed: " : "Problem: "}</span>{i.text}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
          <p className="border-t border-line px-5 py-3 text-[13px] text-muted sm:px-6">Checks the homepage only, as a first look. Speed is measured from our server, once.</p>
          <NextStep tool="website-audit" target={t.values.url} text="Web agencies use this same audit in AdxLead to start cold emails with something specific about each prospect's site." />
        </Result>
      )}
    </>
  );
}

// ------------------------------------------------------------------ email spam checker
type SpamResult = { score: number; level: "ok" | "warning" | "bad"; summary: string; words: number; links: number;
  findings: { level: "warn" | "bad"; title: string; detail: string }[] };

export function SpamTool() {
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [data, setData] = useState<SpamResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function run() {
    if (body.trim().length < 20) { setError("Paste the email body (at least a sentence) to check it."); return; }
    setBusy(true); setError(""); setData(null);
    track("tool_used", { tool: "spam" });
    try { setData(await api.post<SpamResult>("/public/tools/spam", { subject, body })); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Something went wrong. Try again."); }
    finally { setBusy(false); }
  }
  return (
    <>
      <form className="rounded-lg border border-line bg-white p-5 sm:p-6" onSubmit={(e) => { e.preventDefault(); run(); }}>
        <label className="block text-[14px] font-medium">Subject
          <input className={cx(field, "mt-1.5")} value={subject} maxLength={300} placeholder="Quick question about your clinic's website"
            onChange={(e) => setSubject(e.target.value)} />
        </label>
        <label className="mt-4 block text-[14px] font-medium">Email body
          <textarea className={cx(field, "mt-1.5 min-h-[12rem] resize-y")} value={body} maxLength={8000}
            placeholder="Paste the email you're about to send" onChange={(e) => setBody(e.target.value)} />
        </label>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <button type="submit" className={cx(btn, "disabled:opacity-60")} disabled={busy}>{busy ? "Checking…" : "Check email"}</button>
          <p className="text-[13px] text-muted">Free, no sign-up. We don't store your email.</p>
        </div>
        {error && <p role="alert" className="mt-3 text-[15px] text-danger">{error}</p>}
      </form>
      {data && (
        <Result>
          <div className="px-5 py-5 sm:px-6">
            <Mark tone={levelTone(data.level)}>{data.level === "ok" ? "Looks clean" : data.level === "warning" ? "Some problems" : "Likely to be filtered"}</Mark>
            <p className="mt-2 text-[15px] text-muted"><span className="text-[28px] font-semibold text-ink">{data.score}</span> out of 100</p>
            <p className="mt-1 text-[16px] text-muted">{data.summary} {data.words} words, {data.links} link{data.links === 1 ? "" : "s"}.</p>
          </div>
          {data.findings.length > 0 && (
            <ul className="divide-y divide-line border-t border-line">
              {data.findings.map((f) => (
                <li key={f.title} className="grid grid-cols-[1.25rem_1fr] gap-2 px-5 py-4 sm:px-6">
                  <span aria-hidden className={cx("mt-2 h-2 w-2 rounded-full", f.level === "bad" ? "bg-danger" : "bg-amber")} />
                  <span><span className="block font-medium">{f.title}</span><span className="mt-0.5 block text-[15px] text-muted">{f.detail}</span></span>
                </li>
              ))}
            </ul>
          )}
          <p className="border-t border-line px-5 py-3 text-[13px] text-muted sm:px-6">This checks the text only. Inboxes also weigh your domain setup and sender reputation: check those with the <Link href="/tools/dmarc-checker" className="text-lav-ink underline underline-offset-4">DMARC checker</Link> and <Link href="/tools/blacklist-checker" className="text-lav-ink underline underline-offset-4">blacklist checker</Link>.</p>
          <NextStep tool="email-spam-checker" target="" text="AdxLead runs these checks, plus a second review, on every cold email before it goes out." />
        </Result>
      )}
    </>
  );
}
