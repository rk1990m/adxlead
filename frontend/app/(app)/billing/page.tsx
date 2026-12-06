"use client";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/components/providers";
import { Button, ErrorState, PageHeader, Panel, SkeletonRows, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

type Plan = { id: string; name: string; price_usd: number; price_inr: number | null; for: string; features: string[]; featured: boolean };
type Billing = { owner?: boolean; plan: { id: string; name: string }; status: string | null; provider: string | null; period_end: string | null;
  currency: string | null; has_subscription: boolean; expired: boolean; grace_days: number; configured: { stripe: boolean; razorpay: boolean }; plans: Plan[] };

const STATUS: Record<string, string> = { active: "Paid and active", past_due: "Payment failed", cancelling: "Ends at the end of this period", cancelled: "Cancelled" };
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
  useEffect(() => { if (new URLSearchParams(window.location.search).get("paid")) toast.success("Thanks. Your plan switches on as soon as the payment is confirmed (usually within a minute)."); }, [toast]);
  const pay = useMutation({
    mutationFn: (plan: string) => api.post<{ url: string }>("/billing/checkout", { plan, currency }),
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
  if (b.owner) return <PageHeader title="Plan and billing" description="The owner account isn't billed." />;
  const price = (p: Plan) => (currency === "INR" && p.price_inr ? `₹${p.price_inr.toLocaleString("en-IN")}` : `$${p.price_usd.toLocaleString("en-US")}`);
  const pending = me?.account_status === "pending";
  const ready = currency === "INR" ? b.configured.razorpay : b.configured.stripe;

  return (
    <div className="space-y-6">
      <PageHeader title="Plan and billing" description="Plans renew every month until you cancel. Taxes are added where they apply." />
      {me?.role === "member" && <p className="rounded-[var(--radius-control)] bg-sunken px-3 py-2.5 text-[13px] text-muted">Only the account owner can change or cancel the plan.</p>}
      <Panel>
        <dl className="grid gap-4 text-[14px] sm:grid-cols-3">
          <div><dt className="text-muted">Current plan</dt><dd className="mt-0.5 font-semibold">{b.plan.name}</dd></div>
          <div><dt className="text-muted">Status</dt><dd className={cx("mt-0.5", b.status === "past_due" || b.expired ? "text-danger" : "")}>
            {b.plan.id === "trial" ? (me?.plan?.expired ? "Trial ended" : me?.plan?.trial_days_left != null ? `Trial, ${me.plan.trial_days_left} days left` : "Trial starts when your account is approved")
              : b.expired ? "Stopped: choose a plan to continue" : STATUS[b.status || ""] || "Active"}</dd></div>
          <div><dt className="text-muted">{b.status === "cancelling" || b.status === "cancelled" ? "Ends" : "Next payment"}</dt><dd className="mt-0.5">{date(b.period_end) || "None"}</dd></div>
        </dl>
        {b.status === "past_due" && <p className="mt-4 text-[13.5px] text-danger">Your last payment didn&apos;t go through. Update your card or pay again within {b.grace_days} days of the due date, or finding and sending stop. Replies keep arriving.</p>}
        {b.has_subscription && b.status === "active" && (
          <button type="button" className="mt-4 text-[13px] font-medium text-danger hover:underline" disabled={cancel.isPending}
            onClick={async () => { if (await confirm({ title: "Cancel your plan?", body: "It stays active until the end of the period you paid for. Nothing is refunded for the current period (see the refund policy).", confirm: "Cancel plan", danger: true })) cancel.mutate(); }}>
            Cancel plan
          </button>
        )}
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
      <div className="grid gap-3 md:grid-cols-3">
        {b.plans.map((p) => (
          <Panel key={p.id} className={cx(p.featured && "border-pine")}>
            <div className="flex items-baseline justify-between"><h3 className="text-[15px] font-semibold">{p.name}</h3><span className="num text-[18px] font-semibold">{price(p)}<span className="text-[12px] font-normal text-muted"> / month</span></span></div>
            <p className="mt-1 text-[13px] text-muted">{p.for}</p>
            <ul className="mt-3 space-y-1 text-[13px]">{p.features.map((f) => <li key={f}>{f}</li>)}</ul>
            <Button className="mt-4 w-full" variant={p.featured ? "primary" : "secondary"} loading={pay.isPending && pay.variables === p.id}
              disabled={pending || !ready || (b.plan.id === p.id && b.status === "active")} onClick={() => pay.mutate(p.id)}>
              {b.plan.id === p.id && b.status === "active" ? "Your plan" : `Choose ${p.name}`}
            </Button>
          </Panel>
        ))}
      </div>
      <p className="text-[12.5px] text-muted">Payments are handled by {currency === "INR" ? "Razorpay" : "Stripe"}; card details never reach AdxLead. See the <a href="/refunds" className="underline">refund policy</a>.</p>
    </div>
  );
}
