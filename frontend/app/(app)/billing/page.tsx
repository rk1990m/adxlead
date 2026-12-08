"use client";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/components/providers";
import { Button, ErrorState, Field, Input, PageHeader, Panel, SkeletonRows, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

type Plan = { id: string; name: string; price_usd: number; price_inr: number | null; for: string; features: string[]; featured: boolean };
type Pack = { id: string; emails: number; price_inr: number };
type Bulk = { monthly: number | null; used: number; monthly_left: number | null; credits: number; left: number | null };
type Profile = { business: string | null; domain: string | null; status: string | null; since: string | null;
  you: { name: string | null; email: string; role: string } | null; members: number };
type Billing = { owner?: boolean; plan: { id: string; name: string }; status: string | null; provider: string | null; period_end: string | null;
  currency: string | null; has_subscription: boolean; expired: boolean; grace_days: number; configured: { stripe: boolean; razorpay: boolean }; plans: Plan[];
  bulk_packs: Pack[]; bulk_per_month: number | null; bulk: Bulk; account: Profile };

const STATUS: Record<string, string> = { active: "Paid and active", trialing: "Free month, card added", past_due: "Payment failed", cancelling: "Ends at the end of this period", cancelled: "Cancelled" };
const date = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" }) : "");

/** A customer's plan: current status and choosing or cancelling a plan. Prices come from the server. */
export default function BillingPage() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const q = useQuery({ queryKey: ["billing"], queryFn: () => api.get<Billing>("/billing") });
  const [currency, setCurrency] = useState<"USD" | "INR">("USD");
  useEffect(() => { if ((Intl.DateTimeFormat().resolvedOptions().timeZone || "").match(/Asia\/(Kolkata|Calcutta)/)) setCurrency("INR"); }, []);
  useEffect(() => {
    const p = new URLSearchParams(window.location.search);
    if (p.get("paid")) toast.success("Thanks. Your plan switches on as soon as the payment is confirmed (usually within a minute).");
    if (p.get("pack")) toast.success("Thanks. The emails are added as soon as the payment is confirmed (usually within a minute).");
  }, [toast]);
  const buyPack = useMutation({
    mutationFn: (pack: string) => api.post<{ url: string }>("/billing/bulk-pack", { pack }),
    onSuccess: (r) => { window.location.href = r.url; },
    onError: (e: Error) => toast.error(e),
  });
  const [code, setCode] = useState("");
  const [deal, setDeal] = useState<{ plan: string; currency: string; percent: number; months: number; free_months: number; price: number; full: number } | null>(null);
  const [codeError, setCodeError] = useState("");
  const tryCode = useMutation({
    mutationFn: (plan: string) => api.post<{ percent: number; months: number; free_months: number; price: number; full: number; currency: string }>("/billing/coupon", { code, plan, currency }),
    onSuccess: (r, plan) => { setCodeError(""); setDeal({ plan, ...r }); },
    onError: (e: Error) => { setDeal(null); setCodeError(e.message); },
  });
  const pay = useMutation({
    mutationFn: (plan: string) => api.post<{ url: string }>("/billing/checkout", { plan, currency, ...(code.trim() ? { coupon: code.trim() } : {}) }),
    onSuccess: (r) => { window.location.href = r.url; },
    onError: (e: Error) => toast.error(e),
  });
  const cancel = useMutation({
    mutationFn: () => api.post("/billing/cancel", { confirm: true }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["billing"] }); toast.success("Your plan ends at the end of this period."); },
    onError: (e: Error) => toast.error(e),
  });
  if (q.isLoading) return <SkeletonRows />;
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  const b = q.data!;
  if (b.owner) return <PageHeader title="Account and plan" description="The owner account isn't billed." />;
  const price = (p: Plan) => (currency === "INR" && p.price_inr ? `₹${p.price_inr.toLocaleString("en-IN")}` : `$${p.price_usd.toLocaleString("en-US")}`);
  const pending = me?.account_status === "pending";
  const ready = currency === "INR" ? b.configured.razorpay : b.configured.stripe || b.configured.razorpay;

  return (
    <div className="space-y-6">
      <PageHeader title="Account and plan" description="Your account, your plan and your bulk emails. Plans renew every month until you cancel. Taxes are added where they apply." />
      {me?.role === "member" && <p className="rounded-[var(--radius-control)] bg-sunken px-3 py-2.5 text-[13px] text-muted">Only the account owner can change or cancel the plan or buy packs.</p>}
      <Panel title="Your account">
        <dl className="grid gap-4 text-[14px] sm:grid-cols-3">
          <div><dt className="text-muted">Business</dt><dd className="mt-0.5 font-semibold">{b.account.business || "Not set"}</dd>
            {b.account.domain && <dd className="text-[13px] text-muted">{b.account.domain}</dd>}</div>
          <div><dt className="text-muted">You</dt><dd className="mt-0.5">{b.account.you?.name || b.account.you?.email || me?.user}</dd>
            {b.account.you && <dd className="text-[13px] text-muted">{b.account.you.email}, {b.account.you.role === "owner" ? "account owner" : "team member"}</dd>}</div>
          <div><dt className="text-muted">Team</dt><dd className="mt-0.5">{b.account.members} {b.account.members === 1 ? "person" : "people"}</dd>
            {b.account.since && <dd className="text-[13px] text-muted">Customer since {date(b.account.since)}</dd>}</div>
        </dl>
        <p className="mt-3 text-[13px] text-muted">Team, your data and closing the account are in <a href="/settings?tab=team" className="text-pine hover:underline">Settings</a>.</p>
      </Panel>
      <Panel title="Current plan">
        <dl className="grid gap-4 text-[14px] sm:grid-cols-3">
          <div><dt className="text-muted">Current plan</dt><dd className="mt-0.5 font-semibold">{b.plan.name}</dd></div>
          <div><dt className="text-muted">Status</dt><dd className={cx("mt-0.5", b.status === "past_due" || b.expired ? "text-danger" : "")}>
            {b.plan.id === "trial" ? (me?.plan?.expired ? "Trial ended" : me?.plan?.trial_days_left != null ? `Trial, ${me.plan.trial_days_left} days left` : "Trial starts when your account is approved")
              : b.expired ? "Stopped: choose a plan to continue" : STATUS[b.status || ""] || "Active"}</dd></div>
          <div><dt className="text-muted">{b.status === "cancelling" || b.status === "cancelled" ? "Ends" : "Next payment"}</dt><dd className="mt-0.5">{date(b.period_end) || "None"}</dd></div>
        </dl>
        {b.status === "past_due" && <p className="mt-4 text-[13.5px] text-danger">Your last payment didn&apos;t go through. Update your card or pay again within {b.grace_days} days of the due date, or finding and sending stop. Replies keep arriving.</p>}
        {b.has_subscription && (b.status === "active" || b.status === "trialing") && (
          <button type="button" className="mt-4 text-[13px] font-medium text-danger hover:underline" disabled={cancel.isPending}
            onClick={async () => { if (await confirm({ title: "Cancel your plan?", body: b.status === "trialing" ? "It stays active until the free months end, and no payment is taken." : "It stays active until the end of the period you paid for. Nothing is refunded for the current period (see the refund policy).", confirm: "Cancel plan", danger: true })) cancel.mutate(); }}>
            Cancel plan
          </button>
        )}
      </Panel>

      <Panel title="Bulk email">
        <p className="text-[13.5px]">
          {b.bulk.left === null ? "No limit."
            : <>This month: {b.bulk.used.toLocaleString("en-IN")} sent. {(b.bulk.monthly_left ?? 0).toLocaleString("en-IN")} of {(b.bulk.monthly ?? 0).toLocaleString("en-IN")} included emails left
              {b.bulk.credits > 0 && <>, plus {b.bulk.credits.toLocaleString("en-IN")} from packs</>}.</>}
        </p>
        <p className="mt-1 text-[13px] text-muted">Each plan includes newsletter emails every month (they don&apos;t carry over). Need more? A pack adds emails for 12 months, used after the monthly ones. <a href="/bulk" className="text-pine hover:underline">Send a newsletter</a></p>
        {b.plan.id === "trial" || b.expired
          ? <p className="mt-3 text-[13px] text-muted">Packs are available with a paid plan.</p>
          : <div className="mt-3 grid gap-2 sm:grid-cols-3">
            {b.bulk_packs.map((p) => (
              <div key={p.id} className="rounded-lg border border-line p-3">
                <p className="text-[14px] font-semibold">{p.emails.toLocaleString("en-IN")} emails</p>
                <p className="num text-[13px] text-muted">₹{p.price_inr.toLocaleString("en-IN")}, valid 12 months</p>
                <Button size="sm" className="mt-2 w-full" loading={buyPack.isPending && buyPack.variables === p.id}
                  disabled={!b.configured.razorpay || me?.role === "member"} onClick={() => buyPack.mutate(p.id)}>Buy</Button>
              </div>
            ))}
          </div>}
        {!b.configured.razorpay && b.plan.id !== "trial" && <p className="mt-2 text-[12.5px] text-muted">Pack payments aren&apos;t open yet. Write to us and we&apos;ll add the emails for you.</p>}
      </Panel>

      <div className="flex items-center justify-between">
        <h2 className="text-[15px] font-semibold">Choose a plan</h2>
        <div role="group" aria-label="Currency" className="inline-flex rounded-md border border-line p-0.5 text-[13px]">
          {(["USD", "INR"] as const).map((c) => (
            <button key={c} type="button" aria-pressed={currency === c} onClick={() => setCurrency(c)}
              className={cx("rounded px-3 py-1", currency === c ? "bg-ink text-white" : "text-muted hover:text-ink")}>{c === "USD" ? "US dollars" : "Indian rupees"}</button>
          ))}
        </div>
      </div>
      {pending && <p className="text-[13.5px] text-muted">You can choose a plan once your account is approved.</p>}
      {!ready && !pending && <p className="text-[13.5px] text-muted">Payments in {currency === "INR" ? "rupees" : "US dollars"} aren&apos;t open yet. Write to us and we&apos;ll set up your plan.</p>}
      <div className="flex flex-wrap items-end gap-2">
        <div className="w-64"><Field label="Discount code (optional)"><Input value={code} maxLength={40} autoComplete="off" spellCheck={false}
          onChange={(e) => { setCode(e.target.value); setDeal(null); setCodeError(""); }} placeholder="ADX-XXXX-XXXX-XX" /></Field></div>
        {codeError && <p className="pb-2 text-[13px] text-danger">{codeError}</p>}
      </div>
      <div className="grid gap-3 md:grid-cols-3">
        {b.plans.map((p) => (
          <Panel key={p.id} className={cx(p.featured && "border-pine")}>
            <div className="flex items-baseline justify-between"><h3 className="text-[15px] font-semibold">{p.name}</h3><span className="num text-[18px] font-semibold">{price(p)}<span className="text-[12px] font-normal text-muted"> / month</span></span></div>
            <p className="mt-1 text-[13px] text-muted">{p.for}</p>
            {deal && deal.plan === p.id && deal.currency === currency && (
              deal.free_months ? (
                <p className="mt-2 text-[13px] text-pine">{deal.free_months} month{deal.free_months === 1 ? "" : "s"} free, then {price(p)} a month.
                  <span className="block text-muted">You add a card or UPI now and pay nothing today. The first payment is taken automatically after the free {deal.free_months === 1 ? "month" : "months"} unless you cancel before then.</span></p>
              ) : (
              <p className="mt-2 text-[13px] text-pine">{deal.percent}% off: {currency === "INR" ? `₹${deal.price.toLocaleString("en-IN")}` : `$${deal.price.toLocaleString("en-US")}`} a month
                {deal.months ? ` for ${deal.months} month${deal.months === 1 ? "" : "s"}, then ${price(p)}` : ""}</p>))}
            <ul className="mt-3 space-y-1 text-[13px]">{p.features.map((f) => <li key={f}>{f}</li>)}</ul>
            {code.trim() && !(deal && deal.plan === p.id && deal.currency === currency) && (
              <button type="button" className="mt-3 text-[13px] font-medium text-pine hover:underline" disabled={tryCode.isPending || pending}
                onClick={() => tryCode.mutate(p.id)}>Check the code for {p.name}</button>)}
            <Button className="mt-4 w-full" variant={p.featured ? "primary" : "secondary"} loading={pay.isPending && pay.variables === p.id}
              disabled={pending || !ready || (b.plan.id === p.id && (b.status === "active" || b.status === "trialing"))} onClick={() => pay.mutate(p.id)}>
              {b.plan.id === p.id && (b.status === "active" || b.status === "trialing") ? "Your plan" : `Choose ${p.name}`}
            </Button>
          </Panel>
        ))}
      </div>
      <p className="text-[12.5px] text-muted">Payments are handled by {currency === "INR" || !b.configured.stripe ? "Razorpay" : "Stripe"}; card details never reach AdxLead. See the <a href="/refunds" className="underline">refund policy</a>.</p>
    </div>
  );
}
