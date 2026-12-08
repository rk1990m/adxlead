"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { api } from "@/lib/api";
import { cx } from "@/components/ui";
import { btn, btnGhost } from "./chrome";
import generated from "./plans.generated.json";

type Limits = { business_profiles?: number | null; campaigns?: number | null; mailboxes?: number | null; contacted_per_month?: number | null; inbound_per_month?: number | null };
export type PublicPlan = { id: string; name: string; price_usd: number; price_inr: number | null; for: string; features: string[]; featured: boolean; limits: Limits };
type Currency = "usd" | "inr";

/** India sees rupees (Razorpay), everyone else dollars (Stripe). Guessed from the browser's time zone; can be switched. */
function useCurrency(): [Currency, (c: Currency) => void] {
  const [c, setC] = useState<Currency>("usd");
  useEffect(() => {
    let saved: string | null = null;
    try { saved = localStorage.getItem("adx-currency"); } catch { /* storage blocked */ }
    if (saved === "usd" || saved === "inr") return setC(saved);
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
    if (tz === "Asia/Kolkata" || tz === "Asia/Calcutta") setC("inr");
  }, []);
  return [c, (v) => { setC(v); try { localStorage.setItem("adx-currency", v); } catch { /* storage blocked */ } }];
}

export const price = (p: PublicPlan, c: Currency) =>
  c === "inr" && p.price_inr ? `₹${p.price_inr.toLocaleString("en-IN")}` : `$${p.price_usd.toLocaleString("en-US")}`;

export function usePlans() {
  // The build-time copy (generated from plans.py) is in the static HTML, so search engines and readers see real
  // prices without JavaScript; the API answer replaces it right after load.
  return useQuery({ queryKey: ["public-plans"], queryFn: () => api.get<{ plans: PublicPlan[] }>("/public/plans"), staleTime: 300_000,
    initialData: generated as { plans: PublicPlan[] }, initialDataUpdatedAt: 0 });
}

const fmtN = (v?: number | null) => (v ?? 0).toLocaleString("en-US");
/** Five short lines per plan for the home page, built from the plan's real limits. */
function summary(p: PublicPlan): string[] {
  const l = p.limits;
  return [
    `${fmtN(l.contacted_per_month)} qualified leads emailed a month, plus 2 free follow-ups each (${fmtN((l.contacted_per_month ?? 0) * 3)} emails)`,
    `${fmtN(l.inbound_per_month)} genuine inbound leads a month (spam and duplicates not counted)`,
    `${fmtN(l.mailboxes)} sending mailbox${l.mailboxes === 1 ? "" : "es"} that take turns, ${fmtN(l.campaigns)} campaign${l.campaigns === 1 ? "" : "s"}`,
    "Unlimited replies and proposals with payment links",
    "Approval mode on by default",
  ];
}

export function PricingTable({ compact = false }: { compact?: boolean }) {
  const q = usePlans();
  const [cur, setCur] = useCurrency();
  if (q.error) return <p className="text-[16px] text-muted">Prices couldn&apos;t load. Reload the page, or <Link href="/contact" className="text-lav-ink underline">ask us</Link> and we&apos;ll send them.</p>;
  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <p className="text-[15px] text-muted">Every plan includes all of it: finding, checking, writing, replies and proposals. AI is included.</p>
        <div role="radiogroup" aria-label="Currency" className="inline-flex rounded-lg border border-line bg-white p-1 text-[14px]">
          {(["usd", "inr"] as const).map((c) => (
            <button key={c} type="button" role="radio" aria-checked={cur === c} onClick={() => setCur(c)}
              className={cx("rounded-md px-3 py-1.5 transition-colors duration-150", cur === c ? "bg-ink text-white" : "text-muted hover:text-ink")}>
              {c === "usd" ? "US dollars" : "Indian rupees"}
            </button>
          ))}
        </div>
      </div>
      <div className="grid overflow-hidden rounded-lg border border-line bg-white md:grid-cols-3">
        {(q.data?.plans || [null, null, null]).map((p, i) => (
          <div key={p?.id ?? i} className={cx("flex flex-col p-7", i > 0 && "border-t border-line md:border-l md:border-t-0", p?.featured && "bg-post-tint/60")}>
            {!p ? <div className="h-64 animate-pulse rounded bg-paper" /> : <>
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-[19px]">{p.name}</h3>
                {p.featured && <span className="text-[13px] text-lav-ink">Where most teams start</span>}
              </div>
              <p className="mt-4"><span className="text-[2.75rem] font-semibold leading-none tracking-[-0.02em]">{price(p, cur)}</span><span className="text-[15px] text-muted"> a month</span></p>
              <p className="mt-3 text-[15px] text-muted">{p.for}</p>
              {compact && (
                <ul className="mt-5 space-y-2 text-[15px]">
                  {summary(p).map((f) => <li key={f} className="flex gap-2.5"><Check className="mt-1 size-4 shrink-0 text-lav-ink" aria-hidden />{f}</li>)}
                </ul>
              )}
              {!compact && (
                <ul className="mt-5 space-y-2 text-[15px]">
                  {p.features.map((f) => <li key={f} className="flex gap-2.5"><Check className="mt-1 size-4 shrink-0 text-lav-ink" aria-hidden />{f}</li>)}
                </ul>
              )}
              <div className="mt-auto pt-7">
                <a href={`/signup?plan=${p.id}`} className={cx(p.featured ? btn : btnGhost, "w-full")}>Start with {p.name}</a>
              </div>
            </>}
          </div>
        ))}
      </div>
      <p className="mt-4 text-[14px] text-muted">
        {cur === "inr" ? "Prices in rupees are for businesses in India, paid with Razorpay. Taxes extra where they apply." : "Paid by card with Stripe. Taxes extra where they apply."} Every account starts with a free 14-day trial, no card needed.
      </p>
    </div>
  );
}

const n = (v: number | null | undefined) => (v == null ? "No limit" : v.toLocaleString("en-US"));

/** Plans side by side. Numbers come from the plans the server sells; the yes/no rows describe what each plan includes. */
export function PlanCompare() {
  const q = usePlans();
  if (!q.data) return <div className="h-72 animate-pulse rounded-lg bg-paper" />;
  const ps = q.data.plans;
  const idx = (id: string) => ps.findIndex((p) => p.id === id);
  const yes = (from: string) => ps.map((_, i) => (i >= idx(from) && idx(from) >= 0 ? "Yes" : ""));
  const rows: [string, string[]][] = [
    ["Qualified leads emailed a month", ps.map((p) => n(p.limits.contacted_per_month))],
    ["Follow-ups (2 per lead, free)", ps.map((p) => p.limits.contacted_per_month == null ? "No limit" : `${((p.limits.contacted_per_month ?? 0) * 2).toLocaleString("en-US")}`)],
    ["Total cold emails a month", ps.map((p) => p.limits.contacted_per_month == null ? "No limit" : `up to ${((p.limits.contacted_per_month ?? 0) * 3).toLocaleString("en-US")}`)],
    ["Genuine inbound leads a month", ps.map((p) => n(p.limits.inbound_per_month))],
    ["Replies and proposals", ps.map(() => "Unlimited")],
    ["Campaigns", ps.map((p) => n(p.limits.campaigns))],
    ["Businesses", ps.map((p) => n(p.limits.business_profiles))],
    ["Sending mailboxes", ps.map((p) => n(p.limits.mailboxes))],
    ["Hot leads emails", yes("starter")],
    ["Proposals and payment links", yes("starter")],
    ["Subscriptions (Stripe, Razorpay)", yes("growth")],
    ["Mailchimp and Brevo", yes("starter")],
    ["Team members and client reports", yes("agency")],
  ];
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-[15px]">
        <thead><tr className="border-b border-line-strong"><td className="py-3 pr-4" />{ps.map((p) => <th key={p.id} scope="col" className="py-3 pr-4 font-semibold">{p.name}</th>)}</tr></thead>
        <tbody className="divide-y divide-line">
          {rows.map(([label, v]) => (
            <tr key={label}><th scope="row" className="py-3 pr-4 font-normal">{label}</th>{v.map((x, i) => <td key={i} className="num py-3 pr-4">{x || <span className="text-faint">Not included</span>}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
