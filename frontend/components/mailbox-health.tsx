"use client";
import { useState } from "react";
import { Check, ChevronDown, Copy, X } from "lucide-react";
import type { Mailbox } from "@/lib/campaigns";
import { ago } from "@/lib/format";
import { cx } from "@/components/ui";
import { useToast } from "@/components/ui/feedback";

function Chip({ label, state }: { label: string; state: "ok" | "bad" | "unknown" }) {
  return (
    <span className={cx("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[12px] font-medium",
      state === "ok" ? "bg-pine-tint text-pine" : state === "bad" ? "bg-danger-tint text-danger" : "bg-sunken text-muted")}>
      {state === "ok" ? <Check className="size-3" /> : state === "bad" ? <X className="size-3" /> : <span className="text-[11px]">?</span>}{label}
    </span>
  );
}

/** One-line deliverability status for pickers. */
export function HealthTag({ m }: { m: Mailbox }) {
  if (m.status === "paused" && m.pause_reason) return <span className="text-[12px] text-danger">Paused: {m.pause_reason}</span>;
  const h = m.health;
  if (!h || h.level === "unknown") return null;
  if (h.limited) return <span className="text-[12px] text-amber">Held to 10 a day until DNS is fixed</span>;
  if (h.level === "warning") return <span className="text-[12px] text-muted">DNS mostly set up</span>;
  return <span className="text-[12px] text-pine">DNS set up</span>;
}

/** SPF / DKIM / DMARC status, bounce rate, and the exact records to add. */
export function MailboxHealth({ m }: { m: Mailbox }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const h = m.health;
  const rate = m.bounces.sent ? m.bounces.bounced / m.bounces.sent : 0;
  const copy = (v: string) => navigator.clipboard?.writeText(v).then(() => toast.success("Copied."), () => toast.error(new Error("Couldn't copy. Select the text instead.")));
  return (
    <div className="mt-2 space-y-2">
      {m.status === "paused" && m.pause_reason && (
        <p className="rounded-[var(--radius-control)] bg-danger-tint px-3 py-2 text-[13px] text-danger">
          Paused automatically: {m.pause_reason}. High bounces hurt your domain. Clean the lead list, then resume.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-1.5">
        {!h ? <span className="text-[12.5px] text-muted">DNS not checked yet.</span> : h.level === "unknown" ? <span className="text-[12.5px] text-muted">{h.summary}</span> : h.free ? (
          <Chip label={`Free address (${h.domain})`} state="bad" />
        ) : <>
          <Chip label="SPF" state={h.spf?.ok ? "ok" : "bad"} />
          <Chip label="DKIM" state={h.dkim?.ok ? "ok" : "unknown"} />
          <Chip label="DMARC" state={h.dmarc?.ok ? "ok" : "bad"} />
          {h.mx === false && <Chip label="MX" state="bad" />}
        </>}
        <span className={cx("num ml-1 text-[12.5px]", m.bounces.sent >= m.bounce_limit.min_sent && rate > m.bounce_limit.rate ? "text-danger" : "text-muted")}>
          Bounces {m.bounces.bounced} of {m.bounces.sent} in {m.bounce_limit.days} days{m.bounces.sent ? ` (${Math.round(rate * 100)}%)` : ""}
        </span>
        {h?.checked_at && <span className="text-[12px] text-faint">· checked {ago(h.checked_at)}</span>}
      </div>
      {h && h.level !== "unknown" && h.level !== "ok" && (
        <div>
          <p className={cx("text-[13px]", h.limited ? "text-amber" : "text-muted")}>{h.summary}</p>
          {!!h.fixes?.length && (
            <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="mt-1 inline-flex items-center gap-1 text-[13px] font-medium text-pine hover:underline">
              How to fix<ChevronDown className={cx("size-3.5 transition-transform", open && "rotate-180")} />
            </button>
          )}
          {open && (
            <div className="mt-2 space-y-2 rounded-[var(--radius-control)] border border-line bg-canvas p-3">
              <p className="text-[12.5px] text-muted">Add these at the company where you bought {h.domain} (GoDaddy, Namecheap, Cloudflare, Hostinger...), in its DNS settings. Changes can take up to a few hours.</p>
              {h.fixes!.map((f, i) => (
                <div key={i} className="rounded-[var(--radius-control)] border border-line bg-surface p-2.5 text-[13px]">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1"><b>{f.what}</b><span className="text-muted">Type {f.type}</span><span className="text-muted">Host <code className="num">{f.host}</code></span></div>
                  <div className="mt-1 flex items-start gap-2"><code className="num min-w-0 flex-1 break-all rounded bg-sunken px-2 py-1 text-[12.5px]">{f.value}</code>
                    {!f.value.startsWith("Turn on") && !f.value.startsWith("Merge") && <button type="button" aria-label={`Copy ${f.what} value`} onClick={() => copy(f.value)} className="rounded p-1 text-muted hover:bg-sunken hover:text-ink"><Copy className="size-3.5" /></button>}</div>
                  <p className="mt-1 text-[12px] text-muted">{f.note}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
