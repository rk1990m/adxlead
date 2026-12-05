"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, Send } from "lucide-react";
import { api } from "@/lib/api";
import type { Lead } from "@/lib/api";
import type { Campaign } from "@/lib/campaigns";
import { useDebounced } from "@/lib/hooks";
import { dateTime } from "@/lib/format";
import { Button, EmptyState, Field, Input, Panel, SkeletonRows, StatusBadge, Textarea, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

type Line = { id: string; name: string; description: string; billing: string; billing_label: string; qty: number; unit_price: number; total: number };
export type ListQuote = {
  kind: "list"; currency: string; lines: Line[]; subtotal: number; discounts: { label: string; percent: number; amount: number; applies: string }[];
  first_payment: number; recurring: { billing: string; label: string; amount: number }[]; valid_until?: string;
  subscription?: boolean; warning?: string;
};
type ListDeal = { id: number; lead_id: number; status: string; quote: ListQuote; scope: string | null; notes: string | null; payment_url: string | null;
  views: number; followups_sent: number; sent_at: string | null; paid_at: string | null; url: string; payment_provider?: string | null };

const SYM: Record<string, string> = { USD: "$", EUR: "€", GBP: "£", INR: "₹", AUD: "A$", CAD: "C$", SGD: "S$", AED: "AED " };
const cash = (n: number, c: string) => `${SYM[c] ?? c + " "}${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** Proposal from a campaign's own price list: pick items, set quantities, preview, save, confirm and send. */
export function ListProposal({ lead, campaignId, deal }: { lead: Lead; campaignId: number; deal?: ListDeal }) {
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const camp = useQuery({ queryKey: ["campaign", campaignId], queryFn: () => api.get<{ campaign: Campaign }>(`/campaigns/${campaignId}`) });
  const maxDiscount = useQuery({ queryKey: ["campaigns"], queryFn: () => api.get<{ max_extra_discount: number }>("/campaigns") }).data?.max_extra_discount ?? 0;
  const [qty, setQty] = useState<Record<string, number>>(() => Object.fromEntries((deal?.quote.lines || []).map((l) => [l.id, l.qty])));
  const [discount, setDiscount] = useState(deal?.quote.discounts[0]?.percent || 0);
  const [scope, setScope] = useState(deal?.scope || "");
  const [notes, setNotes] = useState(deal?.notes || "");
  const editable = !deal || deal.status === "draft";
  const items = useMemo(() => Object.entries(qty).filter(([, n]) => n > 0).map(([id, n]) => ({ id, qty: n })), [qty]);
  const payload = useDebounced({ items, extra_discount: discount, lead_id: lead.id }, 250);
  const quote = useQuery({
    queryKey: ["list-quote", payload], queryFn: () => api.post<{ quote: ListQuote }>("/deals/quote", payload),
    enabled: editable && payload.items.length > 0, placeholderData: (p) => p,
  });
  const q = editable ? (items.length ? quote.data?.quote : undefined) : deal?.quote;
  const invalidate = () => { qc.invalidateQueries({ queryKey: ["deals"] }); qc.invalidateQueries({ queryKey: ["deal", String(deal?.id)] }); };

  const save = useMutation({
    mutationFn: () => deal ? api.patch<{ deal: ListDeal }>(`/deals/${deal.id}`, { items, extra_discount: discount, scope, notes })
      : api.post<{ deal: ListDeal }>("/deals", { lead_id: lead.id, items, extra_discount: discount, scope: scope || undefined, notes }),
    onSuccess: (r) => { toast.success("Draft saved."); invalidate(); if (!deal) router.replace(`/proposals/edit?id=${r.deal.id}`); else setScope(r.deal.scope || ""); },
    onError: toast.error,
  });
  const send = useMutation({
    mutationFn: () => api.post(`/deals/${deal!.id}/send`, { confirm: true }),
    onSuccess: () => { toast.success("Proposal queued. It's emailed on the next run."); invalidate(); },
    onError: toast.error,
  });
  const paid = useMutation({ mutationFn: () => api.post(`/deals/${deal!.id}/paid`), onSuccess: () => { toast.success("Marked as paid. A welcome email goes out on the next run."); invalidate(); }, onError: toast.error });

  if (camp.isLoading) return <SkeletonRows rows={8} />;
  const plist = camp.data?.campaign.price_list || [];
  const cur = camp.data?.campaign.currency || q?.currency || "USD";
  if (!plist.length && editable) {
    return <EmptyState title="This campaign's price list is empty" body="Add items to the price list in the campaign first."
      action={<Link href={`/campaigns/edit?id=${campaignId}`}><Button>Open the campaign</Button></Link>} />;
  }
  const payWith = camp.data?.campaign.payment.effective;
  const auto = payWith === "stripe" || payWith === "razorpay";
  const mixWarning = auto && q?.warning;

  return (
    <>
      <Link href={deal ? "/proposals" : `/leads/view?id=${lead.id}`} className="mb-3 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft className="size-3.5" /> {deal ? "Proposals" : lead.company}</Link>
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-[22px] font-semibold tracking-[-0.015em]">Proposal for {lead.company}</h1>
          <p className="mt-1 text-[13px] text-muted">{camp.data?.campaign.name} · {lead.email || "no email on file"} · paid by {{ razorpay: "Razorpay", stripe: "Stripe", link: "your payment link", manual: "bank transfer", none: "no payment step" }[payWith || "none"]}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {deal && <StatusBadge status={deal.status} label={{ draft: "Draft", sent: "Waiting for payment", paid: "Paid" }[deal.status]} />}
          {deal && <a href={deal.url} target="_blank" rel="noopener noreferrer"><Button icon={<ExternalLink className="size-4" />}>Preview page</Button></a>}
          {editable && <Button loading={save.isPending} disabled={!items.length} onClick={() => save.mutate()}>Save draft</Button>}
          {editable && deal && <Button variant="primary" icon={<Send className="size-4" />} loading={send.isPending} disabled={!lead.email || !q || !!mixWarning}
            onClick={async () => {
              await save.mutateAsync();
              if (await confirm({ title: `Send proposal to ${lead.company}?`, body: <>The proposal for <b className="text-ink">{q && cash(q.first_payment, cur)}</b> is emailed to <b className="text-ink">{lead.email}</b>{payWith === "razorpay" || payWith === "stripe" ? " with a payment link" : ""}. You can&apos;t edit it after sending.</>, confirm: "Send proposal" })) send.mutate();
            }}>Send proposal</Button>}
          {deal?.status === "sent" && <Button onClick={async () => { if (await confirm({ title: "Mark as paid?", body: "Use this when the client paid by bank transfer or your own link. A welcome email is sent.", confirm: "Mark as paid" })) paid.mutate(); }}>Mark as paid</Button>}
        </div>
      </div>
      {mixWarning && <p className="mb-4 rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-[13px] text-amber">{q?.warning}</p>}
      {q?.subscription && auto && !mixWarning && <p className="mb-4 rounded-[var(--radius-control)] bg-pine-tint px-3 py-2 text-[13px] text-pine-deep">
        This proposal has recurring items: the client pays the first payment today and {payWith === "stripe" ? "Stripe" : "Razorpay"} charges the rest automatically each period.</p>}
      {!deal && <p className="mb-4 rounded-[var(--radius-control)] bg-sky-tint px-3 py-2 text-[13px] text-sky">Save the draft first. If you leave the scope empty, it's written from your notes and items.</p>}
      {deal && deal.status !== "draft" && (
        <div className="mb-4 grid gap-px overflow-hidden rounded-[var(--radius-panel)] border border-line bg-line sm:grid-cols-4">
          {[["Sent", dateTime(deal.sent_at)], ["Opened", `${deal.views} times`], ["Follow-ups sent", String(deal.followups_sent)], ["Paid", deal.paid_at ? dateTime(deal.paid_at) : "Not yet"]].map(([l, v]) => (
            <div key={l} className="bg-surface px-4 py-3"><div className="text-[12px] text-muted">{l}</div><div className="text-[14px] font-medium">{v}</div></div>))}
        </div>
      )}
      <div className="grid gap-6 xl:grid-cols-[minmax(0,480px)_minmax(0,1fr)]">
        <div className="space-y-4">
          <Panel title="Items" pad={false}>
            <ul className="divide-y divide-line">
              {(editable ? plist : (deal?.quote.lines || []).map((l) => ({ id: l.id, name: l.name, price: l.unit_price, billing: l.billing, description: l.description }))).map((it) => {
                const id = String(it.id);
                const n = qty[id] || 0;
                return (
                  <li key={id} className={cx("flex items-center gap-3 px-4 py-2.5", n > 0 && "bg-pine-tint/30")}>
                    <input type="checkbox" aria-label={`Include ${it.name}`} className="size-4 accent-[var(--color-pine)]" disabled={!editable} checked={n > 0}
                      onChange={(e) => setQty((x) => ({ ...x, [id]: e.target.checked ? 1 : 0 }))} />
                    <div className="min-w-0 flex-1"><div className="text-[13.5px] font-medium">{it.name}</div>
                      <div className="truncate text-[12px] text-muted">{cash(Number(it.price), cur)} {({ one_time: "one-time", hourly: "per hour", weekly: "per week", monthly: "per month", yearly: "per year" } as Record<string, string>)[it.billing]}{it.description ? ` · ${it.description}` : ""}</div></div>
                    {n > 0 && <div className="w-20"><Input aria-label={`Quantity of ${it.name}`} type="number" min={1} disabled={!editable} value={n}
                      onChange={(e) => setQty((x) => ({ ...x, [id]: Math.max(1, Number(e.target.value) || 1) }))} /></div>}
                  </li>
                );
              })}
            </ul>
          </Panel>
          {maxDiscount > 0 && editable && (
            <Panel><Field label={`Discount on the first payment (up to ${maxDiscount}%)`} htmlFor="ld">
              <div className="w-24"><Input id="ld" type="number" min={0} max={maxDiscount} value={discount} onChange={(e) => setDiscount(Math.min(maxDiscount, Math.max(0, Number(e.target.value) || 0)))} /></div>
            </Field></Panel>
          )}
          <Panel title="Scope">
            <Textarea aria-label="Scope" disabled={!editable} value={scope} onChange={(e) => setScope(e.target.value)} className="min-h-32" placeholder={"- What you'll deliver\n- When"} />
            <Field label="Call notes (private)" htmlFor="ln" hint="Used to write the scope if it's empty. Not shown to the client.">
              <Textarea id="ln" disabled={!editable} value={notes} onChange={(e) => setNotes(e.target.value)} className="mt-1 min-h-20" />
            </Field>
          </Panel>
        </div>
        <section aria-label="Proposal preview" className="self-start rounded-[var(--radius-panel)] border border-line bg-[#f6f7f9] p-3 sm:p-5 xl:sticky xl:top-20">
          <div className="mb-2 flex justify-between text-[12px] text-muted"><span>Live preview</span>{quote.isFetching && <span>Updating…</span>}</div>
          <div className="rounded-[var(--radius-panel)] bg-white p-5 sm:p-7">
            <p className="text-[12px] font-medium text-muted">{camp.data?.campaign.settings.offer?.company || camp.data?.campaign.name} · Proposal</p>
            <h2 className="mt-2 text-[22px] font-semibold tracking-[-0.015em]">Proposal for {lead.company}</h2>
            {scope && <pre className="mt-4 whitespace-pre-wrap font-[inherit] text-[13.5px] leading-relaxed">{scope}</pre>}
            {!q ? <p className="mt-6 text-[13px] text-muted">Pick an item to see the price.</p> : (
              <table className="mt-5 w-full text-[13px]"><tbody>
                {q.lines.map((l) => <tr key={l.id} className="border-b border-line"><td className="py-1.5">{l.qty} × {l.name}<div className="text-[12px] text-muted">{l.billing_label}</div></td><td className="num py-1.5 text-right">{cash(l.total, q.currency)}</td></tr>)}
                {q.discounts.map((d) => <tr key={d.label} className="border-b border-line"><td className="py-1.5">{d.label} ({d.percent}%)</td><td className="num py-1.5 text-right text-pine">− {cash(d.amount, q.currency)}</td></tr>)}
                <tr><td className="pt-3 text-[15px] font-semibold">First payment</td><td className="num pt-3 text-right text-[18px] font-semibold">{cash(q.first_payment, q.currency)}</td></tr>
                {q.recurring.map((r) => <tr key={r.billing}><td colSpan={2} className="pt-1 text-[12.5px] text-muted">Then {cash(r.amount, q.currency)} {r.label}{auto ? ", charged automatically" : ", with a reminder email before each payment"}</td></tr>)}
              </tbody></table>
            )}
          </div>
        </section>
      </div>
    </>
  );
}
