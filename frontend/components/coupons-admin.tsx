"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Badge, Button, EmptyState, ErrorState, Field, Input, Panel, SkeletonRows } from "@/components/ui";
import { useToast } from "@/components/ui/feedback";

type Coupon = { id: number; label: string; hint: string; percent: number; months: number; free_months: number; max_uses: number; used: number;
  new_only: boolean; plans: string[]; expires_at: string; active: boolean; expired: boolean };
type List = { items: Coupon[]; max_percent: number; max_free_months: number; max_uses: number; max_days: number; plans: { id: string; name: string }[] };

/** Admin: discount codes for AdxLead plans. The server makes the code; it is shown once and only its hash is kept. */
export function CouponsAdmin() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["admin-coupons"], queryFn: () => api.get<List>("/admin/coupons") });
  const [f, setF] = useState({ kind: "percent", label: "", percent: "20", months: "3", free_months: "1", max_uses: "10", days: "30",
    new_only: true, plans: [] as string[] });
  const free = f.kind === "free";
  const [made, setMade] = useState<{ code: string; label: string } | null>(null);
  const create = useMutation({
    mutationFn: () => api.post<{ code: string; coupon: Coupon }>("/admin/coupons", {
      label: f.label, percent: Number(f.percent), months: Number(f.months), max_uses: Number(f.max_uses), days: Number(f.days),
      new_only: free || f.new_only, plans: f.plans, free_months: free ? Number(f.free_months) : 0 }),
    onSuccess: (r) => { setMade({ code: r.code, label: r.coupon.label }); qc.invalidateQueries({ queryKey: ["admin-coupons"] }); },
    onError: (e: Error) => toast.error(e),
  });
  const toggle = useMutation({
    mutationFn: (c: Coupon) => api.post(`/admin/coupons/${c.id}/active`, { on: !c.active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-coupons"] }),
    onError: (e: Error) => toast.error(e),
  });
  if (q.isLoading) return <SkeletonRows />;
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  const d = q.data!;
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF((x) => ({ ...x, [k]: e.target.value }));

  return (
    <div className="space-y-3">
      <Panel title="New discount code">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Kind">
            <select className="w-full rounded-md border border-line bg-surface px-2 py-2 text-[14px]" value={f.kind} onChange={set("kind")}>
              <option value="percent">Percent off</option>
              <option value="free">Free months (card needed, then automatic payment)</option>
            </select>
          </Field>
          <Field label="Name (only you see it)"><Input value={f.label} onChange={set("label")} maxLength={60} placeholder="Launch week" /></Field>
          {free ? (
            <Field label="Free months">
              <select className="w-full rounded-md border border-line bg-surface px-2 py-2 text-[14px]" value={f.free_months} onChange={set("free_months")}>
                {Array.from({ length: d.max_free_months }, (_, i) => i + 1).map((m) => <option key={m} value={m}>{m} month{m === 1 ? "" : "s"} free, then full price</option>)}
              </select>
            </Field>
          ) : (<>
            <Field label={`Discount % (1-${d.max_percent})`}><Input type="number" min={1} max={d.max_percent} value={f.percent} onChange={set("percent")} /></Field>
            <Field label="For how many months">
              <select className="w-full rounded-md border border-line bg-surface px-2 py-2 text-[14px]" value={f.months} onChange={set("months")}>
                {[1, 2, 3, 6, 12].map((m) => <option key={m} value={m}>{m} month{m === 1 ? "" : "s"}, then full price</option>)}
                <option value="0">As long as they stay subscribed</option>
              </select>
            </Field>
          </>)}
          <Field label={`How many customers can use it (1-${d.max_uses})`}><Input type="number" min={1} max={d.max_uses} value={f.max_uses} onChange={set("max_uses")} /></Field>
          <Field label={`Code works for (days, 1-${d.max_days})`}><Input type="number" min={1} max={d.max_days} value={f.days} onChange={set("days")} /></Field>
          <Field label="Plans">
            <div className="flex flex-wrap gap-3 pt-1.5 text-[13.5px]">
              {d.plans.map((p) => (
                <label key={p.id} className="inline-flex items-center gap-1.5">
                  <input type="checkbox" checked={f.plans.includes(p.id)}
                    onChange={(e) => setF((x) => ({ ...x, plans: e.target.checked ? [...x.plans, p.id] : x.plans.filter((i) => i !== p.id) }))} />{p.name}
                </label>
              ))}
            </div>
            <p className="mt-1 text-[12px] text-muted">{free ? "Tick the plan the free months are for." : "None ticked: every plan."}</p>
          </Field>
        </div>
        {free ? (
          <p className="mt-3 text-[13px] text-muted">The customer adds a card or UPI mandate and pays nothing now. The first payment, at the full price, is taken automatically after the free months unless they cancel. Only for customers who have never paid before.</p>
        ) : (
          <label className="mt-3 inline-flex items-center gap-2 text-[13.5px]">
            <input type="checkbox" checked={f.new_only} onChange={(e) => setF((x) => ({ ...x, new_only: e.target.checked }))} />
            Only customers who have never paid before
          </label>
        )}
        <div className="mt-3"><Button loading={create.isPending} onClick={() => create.mutate()}>Make code</Button></div>
        {made && (
          <div className="mt-4 rounded-[var(--radius-control)] border border-pine bg-sunken p-3" data-private>
            <p className="text-[13px]">Your code{made.label ? ` for ${made.label}` : ""}. Copy it now: it is not shown again (only its last 4 characters are kept).</p>
            <div className="mt-2 flex items-center gap-2">
              <code className="num rounded bg-surface px-2 py-1 text-[15px] font-semibold">{made.code}</code>
              <Button variant="secondary" onClick={async () => { await navigator.clipboard.writeText(made.code); toast.success("Copied"); }}>Copy</Button>
              <Button variant="secondary" onClick={() => setMade(null)}>Done</Button>
            </div>
          </div>
        )}
        <p className="mt-3 text-[12px] text-muted">Each customer can use one code, once. Codes are made by AdxLead (no guessable words), wrong tries are limited, and the discount is checked again when the payment arrives.</p>
      </Panel>
      <Panel title="Codes">
        {d.items.length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-[13.5px]">
              <thead className="text-[12px] text-muted"><tr><th className="py-2 pr-3 font-normal">Name</th><th className="py-2 pr-3 font-normal">Code</th>
                <th className="py-2 pr-3 font-normal">Discount</th><th className="py-2 pr-3 font-normal">Used</th><th className="py-2 pr-3 font-normal">Ends</th>
                <th className="py-2 pr-3 font-normal">Status</th><th /></tr></thead>
              <tbody>
                {d.items.map((c) => (
                  <tr key={c.id} className="border-t border-line">
                    <td className="py-2 pr-3">{c.label || "—"}{c.new_only && <span className="block text-[12px] text-muted">New customers only</span>}</td>
                    <td className="num py-2 pr-3">····{c.hint}</td>
                    <td className="py-2 pr-3">{c.free_months ? `${c.free_months} mo free, card needed` : `${c.percent}% ${c.months ? `for ${c.months} mo` : "while subscribed"}`}{c.plans.length ? <span className="block text-[12px] text-muted">{c.plans.join(", ")}</span> : null}</td>
                    <td className="num py-2 pr-3">{c.used} of {c.max_uses}</td>
                    <td className="py-2 pr-3">{c.expires_at.slice(0, 10)}</td>
                    <td className="py-2 pr-3">{c.expired ? <Badge>Ended</Badge> : c.active ? <Badge tone="bg-pine-tint text-pine">Active</Badge> : <Badge>Off</Badge>}</td>
                    <td className="py-2 text-right">{!c.expired && <button type="button" className="text-[13px] font-medium text-pine hover:underline"
                      disabled={toggle.isPending} onClick={() => toggle.mutate(c)}>{c.active ? "Turn off" : "Turn on"}</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState title="No codes yet" body="Make one above and share it with the customers you choose." />}
      </Panel>
    </div>
  );
}
