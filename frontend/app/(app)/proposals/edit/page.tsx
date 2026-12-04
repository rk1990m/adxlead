"use client";
import Link from "next/link";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, Plus, Send, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import type { Deal, Lead, Quote } from "@/lib/api";
import { useDebounced, useMeta } from "@/lib/hooks";
import { dateTime, money } from "@/lib/format";
import { Badge, Button, Checkbox, EmptyState, ErrorState, Field, Input, Panel, Select, SkeletonRows, StatusBadge, Textarea, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { ListProposal } from "@/components/list-proposal";

type RoleRow = { role: string; seats: number };

function Builder() {
  const params = useSearchParams();
  const dealId = params.get("id");
  const leadParam = params.get("lead");
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const { data: meta } = useMeta();

  const deal = useQuery({ queryKey: ["deal", dealId], queryFn: () => api.get<{ deal: Deal }>(`/deals/${dealId}`), enabled: !!dealId });
  const leadId = dealId ? deal.data?.deal.lead_id : leadParam ? Number(leadParam) : null;
  const lead = useQuery({ queryKey: ["lead-basic", leadId], queryFn: () => api.get<{ lead: Lead }>(`/leads/${leadId}`), enabled: !!leadId && !dealId });

  const [roles, setRoles] = useState<RoleRow[]>([{ role: "full-stack-developer", seats: 1 }]);
  const [pkg, setPkg] = useState("growth");
  const [billing, setBilling] = useState("monthly");
  const [partner, setPartner] = useState(false);
  const [extra, setExtra] = useState(0);
  const [scope, setScope] = useState("");
  const [notes, setNotes] = useState("");
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    const d = deal.data?.deal;
    if (!d || loaded) return;
    setRoles(d.quote.lines.map((l) => ({ role: l.role, seats: l.seats })));
    setPkg(d.quote.package);
    setBilling(d.quote.billing);
    setPartner(d.quote.discounts.some((x) => x.label === "Partner code"));
    setExtra(d.quote.discounts.find((x) => x.label === "Special discount")?.percent || 0);
    setScope(d.scope || "");
    setNotes(d.notes || "");
    setLoaded(true);
  }, [deal.data, loaded]);

  const status = deal.data?.deal.status || "new";
  const editable = status === "new" || status === "draft";
  const payload = useMemo(() => ({ roles: roles.filter((r) => r.role && r.seats > 0), package: pkg, billing, partner_code: partner, extra_discount: extra }), [roles, pkg, billing, partner, extra]);
  const debounced = useDebounced(payload, 250);
  const quote = useQuery({
    queryKey: ["quote", debounced],
    queryFn: () => api.post<{ quote: Quote }>("/deals/quote", debounced),
    enabled: editable && debounced.roles.length > 0,
    placeholderData: (p) => p,
  });
  const q: Quote | undefined = editable ? quote.data?.quote : deal.data?.deal.quote;

  const save = useMutation({
    mutationFn: async () => {
      if (dealId) return api.patch<{ deal: Deal }>(`/deals/${dealId}`, { ...payload, scope, notes });
      return api.post<{ deal: Deal }>("/deals", { ...payload, lead_id: leadId, scope: scope || undefined, notes });
    },
    onSuccess: (r) => {
      toast.success("Draft saved.");
      qc.invalidateQueries({ queryKey: ["deals"] });
      qc.setQueryData(["deal", String(r.deal.id)], { deal: r.deal });
      if (!dealId) { setScope(r.deal.scope || ""); router.replace(`/proposals/edit?id=${r.deal.id}`); }
    },
    onError: toast.error,
  });
  const send = useMutation({
    mutationFn: () => api.post<{ deal: Deal; payment_url: string }>(`/deals/${dealId}/send`, { confirm: true }),
    onSuccess: () => { toast.success("Proposal queued. It's emailed on the next run."); qc.invalidateQueries({ queryKey: ["deal", dealId] }); qc.invalidateQueries({ queryKey: ["deals"] }); },
    onError: toast.error,
  });
  const paid = useMutation({
    mutationFn: () => api.post(`/deals/${dealId}/paid`),
    onSuccess: () => { toast.success("Marked as paid. A welcome email goes out on the next run."); qc.invalidateQueries({ queryKey: ["deal", dealId] }); },
    onError: toast.error,
  });

  if (!dealId && !leadParam) return <EmptyState title="Open a lead to create a proposal" action={<Link href="/pipeline"><Button>Go to the pipeline</Button></Link>} />;
  if (deal.error) return <ErrorState error={deal.error} retry={deal.refetch} />;
  if ((dealId && !deal.data) || (!dealId && !lead.data) || !meta) return <SkeletonRows rows={10} />;
  const theLead = dealId ? deal.data!.deal.lead : lead.data!.lead;
  const d = deal.data?.deal;
  const leadCamp = meta.campaigns.find((c) => c.id === theLead.campaign_id) || meta.campaigns.find((c) => c.is_default);
  if ((d && (d.quote as unknown as { kind?: string }).kind === "list") || (!d && leadCamp?.pricing === "list")) {
    return <ListProposal lead={theLead} campaignId={leadCamp!.id} deal={d as unknown as Parameters<typeof ListProposal>[0]["deal"]} />;
  }
  if (!dealId && leadCamp && leadCamp.pricing !== "cloudesk") {
    return <EmptyState title={`${leadCamp.name} has no price list`} body="Send your quote to this lead by email, or add a price list to the campaign."
      action={<Link href={`/campaigns/edit?id=${leadCamp.id}`}><Button>Open the campaign</Button></Link>} />;
  }

  async function confirmSend() {
    if (!q) return;
    await save.mutateAsync();
    const ok = await confirm({
      title: `Send proposal to ${theLead.company}?`,
      body: <>A payment link for <b className="text-ink">{money(q.first_payment, 2)}</b> is created and the proposal is emailed to <b className="text-ink">{theLead.email || "the lead"}</b>. You can't edit it after sending.</>,
      confirm: "Send proposal",
    });
    if (ok) send.mutate();
  }

  return (
    <>
      <Link href={dealId ? "/proposals" : `/leads/view?id=${theLead.id}`} className="mb-3 inline-flex items-center gap-1 text-[13px] text-muted hover:text-ink"><ArrowLeft className="size-3.5" /> {dealId ? "Proposals" : theLead.company}</Link>
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-[22px] font-semibold tracking-[-0.015em]">Proposal for {theLead.company}</h1>
          <p className="mt-1 text-[13px] text-muted">{theLead.contact_name ? `${theLead.contact_name} · ` : ""}{theLead.email || "no email on file"}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {d && <StatusBadge status={d.status} label={{ draft: "Draft", sent: "Waiting for payment", paid: "Paid" }[d.status]} />}
          {d && <a href={d.url} target="_blank" rel="noopener noreferrer"><Button icon={<ExternalLink className="size-4" />}>Preview page</Button></a>}
          {editable && <Button loading={save.isPending && !send.isPending} disabled={!payload.roles.length} onClick={() => save.mutate()}>Save draft</Button>}
          {editable && dealId && <Button variant="primary" icon={<Send className="size-4" />} loading={send.isPending} disabled={!theLead.email || !q} onClick={confirmSend}>Send proposal</Button>}
          {status === "sent" && <Button onClick={async () => { if (await confirm({ title: "Mark as paid?", body: "Only if the client paid outside the payment link. A welcome email is sent.", confirm: "Mark as paid" })) paid.mutate(); }}>Mark as paid</Button>}
        </div>
      </div>
      {editable && !dealId && <p className="mb-4 rounded-[var(--radius-control)] bg-sky-tint px-3 py-2 text-[13px] text-sky">Save the draft first. If you leave the scope empty, Claude writes it from your notes.</p>}
      {!theLead.email && <p className="mb-4 rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-[13px] text-amber">This lead has no email address. Add one on the lead page before sending.</p>}
      {d && d.status !== "draft" && (
        <div className="mb-4 grid gap-px overflow-hidden rounded-[var(--radius-panel)] border border-line bg-line sm:grid-cols-4">
          {[["Sent", dateTime(d.sent_at)], ["Opened", `${d.views} time${d.views === 1 ? "" : "s"}`], ["Follow-ups sent", String(d.followups_sent)], ["Paid", d.paid_at ? dateTime(d.paid_at) : "Not yet"]].map(([l, v]) => (
            <div key={l} className="bg-surface px-4 py-3"><div className="text-[12px] text-muted">{l}</div><div className="text-[14px] font-medium">{v}</div></div>
          ))}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,440px)_minmax(0,1fr)]">
        <div className="space-y-4">
          <Panel title="Team">
            <fieldset disabled={!editable} className="space-y-2">
              {roles.map((r, i) => (
                <div key={i} className="flex gap-2">
                  <div className="min-w-0 flex-1"><Select aria-label="Role" value={r.role} onChange={(e) => setRoles(roles.map((x, j) => (j === i ? { ...x, role: e.target.value } : x)))}>
                    {meta.roles.map((ro) => <option key={ro.slug} value={ro.slug}>{ro.name} (${ro.hourly}/h)</option>)}
                  </Select></div>
                  <div className="w-20 shrink-0"><Input aria-label="Seats" type="number" min={1} max={20} value={r.seats} onChange={(e) => setRoles(roles.map((x, j) => (j === i ? { ...x, seats: Math.max(1, Number(e.target.value) || 1) } : x)))} /></div>
                  {roles.length > 1 && <Button variant="ghost" aria-label="Remove role" icon={<Trash2 className="size-4" />} onClick={() => setRoles(roles.filter((_, j) => j !== i))} />}
                </div>
              ))}
              {editable && <Button size="sm" variant="ghost" icon={<Plus className="size-3.5" />} onClick={() => setRoles([...roles, { role: meta.roles[0].slug, seats: 1 }])}>Add role</Button>}
            </fieldset>
          </Panel>
          <Panel title="Plan and discounts">
            <fieldset disabled={!editable} className="space-y-4">
              <Field label="Package">
                <div className="grid grid-cols-3 gap-2">{meta.packages.map((p) => (
                  <button key={p.id} type="button" onClick={() => setPkg(p.id)} aria-pressed={pkg === p.id}
                    className={cx("rounded-[var(--radius-control)] border px-2 py-2 text-left", pkg === p.id ? "border-pine bg-pine-tint/50" : "border-line hover:border-line-strong")}>
                    <span className="block text-[13px] font-medium">{p.name}</span>
                    <span className="block text-[11.5px] text-muted">{billing === "monthly" ? `${p.monthly} h/month` : `${p.weekly} h/week`}</span>
                  </button>))}</div>
              </Field>
              <Field label="Billing">
                <div className="inline-flex rounded-[var(--radius-control)] border border-line p-0.5">
                  {["monthly", "weekly"].map((b) => (
                    <button key={b} type="button" onClick={() => setBilling(b)} aria-pressed={billing === b}
                      className={cx("rounded px-3 py-1 text-[13px] font-medium capitalize", billing === b ? "bg-ink text-white" : "text-muted hover:text-ink")}>{b}</button>))}
                </div>
                {billing === "monthly" && <p className="mt-1.5 text-[12px] text-pine">20% OFF New Year Discount, applicable on Monthly Plans (first 12 months)</p>}
              </Field>
              <Checkbox label="Partner code (10% off the first payment)" checked={partner} onChange={(e) => setPartner(e.target.checked)} />
              {meta.max_extra_discount > 0 && (
                <Field label={`Extra discount (up to ${meta.max_extra_discount}%)`} htmlFor="extra">
                  <div className="w-24"><Input id="extra" type="number" min={0} max={meta.max_extra_discount} value={extra}
                    onChange={(e) => setExtra(Math.min(meta.max_extra_discount, Math.max(0, Number(e.target.value) || 0)))} /></div>
                </Field>
              )}
            </fieldset>
          </Panel>
          <Panel title="Scope of work">
            <Textarea aria-label="Scope of work" disabled={!editable} value={scope} onChange={(e) => setScope(e.target.value)} placeholder={"- Rebuild the booking page\n- Connect online payments\n- Weekly staging QC and GitHub handover"} className="min-h-36" />
            <Field label="Call notes (private)" htmlFor="notes" hint="Used to write the scope if it's empty. Not shown to the client.">
              <Textarea id="notes" disabled={!editable} value={notes} onChange={(e) => setNotes(e.target.value)} className="mt-1 min-h-24" />
            </Field>
          </Panel>
        </div>

        <ProposalPreview q={q} lead={theLead} scope={scope} loading={quote.isFetching} />
      </div>
    </>
  );
}

function ProposalPreview({ q, lead, scope, loading }: { q: Quote | undefined; lead: Lead; scope: string; loading: boolean }) {
  return (
    <section aria-label="Proposal preview" className="self-start rounded-[var(--radius-panel)] border border-line bg-[#f6f7f9] p-3 sm:p-5 xl:sticky xl:top-20">
      <div className="mb-2 flex items-center justify-between text-[12px] text-muted"><span>Live preview</span>{loading && <span>Updating…</span>}</div>
      <div className="rounded-[var(--radius-panel)] bg-white p-5 sm:p-7">
        <p className="text-[12px] font-medium text-muted">Cloudesk Work · Proposal</p>
        <h2 className="mt-2 text-[22px] font-semibold tracking-[-0.015em]">Proposal for {lead.company}</h2>
        {lead.contact_name && <p className="text-[13px] text-muted">Prepared for {lead.contact_name}</p>}
        {scope && <><h3 className="mt-5 text-[13px] font-semibold">What we&apos;ll deliver first</h3><pre className="mt-1 whitespace-pre-wrap font-[inherit] text-[13.5px] leading-relaxed">{scope}</pre></>}
        {!q ? <p className="mt-6 text-[13px] text-muted">Pick a role to see the price.</p> : (
          <>
            <h3 className="mt-5 text-[13px] font-semibold">Your team</h3>
            <table className="mt-1 w-full text-[13px]"><tbody>{q.lines.map((l) => (
              <tr key={l.role} className="border-b border-line"><td className="py-1.5">{l.seats} × {l.name}</td>
                <td className="py-1.5 text-right text-muted"><s>${l.previous_hourly}</s> ${l.hourly}/h · {l.hours} h/{q.period}</td>
                <td className="num py-1.5 text-right">{money(l.total, 2)}</td></tr>))}</tbody></table>
            <h3 className="mt-5 text-[13px] font-semibold">Price and discounts</h3>
            <table className="mt-1 w-full text-[13px]"><tbody>
              <tr className="border-b border-line"><td className="py-1.5">Previous price</td><td className="num py-1.5 text-right text-muted"><s>{money(q.previous_total, 2)}</s></td></tr>
              <tr className="border-b border-line"><td className="py-1.5">Today&apos;s price <Badge tone="bg-pine-tint text-pine">~30% OFF</Badge></td><td className="num py-1.5 text-right">{money(q.list_total, 2)}</td></tr>
              {q.discounts.map((x) => (
                <tr key={x.label} className="border-b border-line"><td className="py-1.5">{x.label} <span className="text-muted">({x.percent}%, {x.applies})</span></td>
                  <td className="num py-1.5 text-right text-pine">− {money(x.amount, 2)}</td></tr>))}
              <tr><td className="pt-3 text-[15px] font-semibold">First payment</td><td className="num pt-3 text-right text-[18px] font-semibold">{money(q.first_payment, 2)}</td></tr>
            </tbody></table>
            <p className="mt-2 text-[12.5px] text-pine">You save {money(q.total_saving_first_payment, 2)} ({q.discount_percent_vs_previous}% below the previous price)</p>
            <p className="mt-1 text-[12px] text-muted">{q.billing === "monthly" ? `Then ${money(q.per_period_intro, 2)}/month for the rest of the first 12 months, then ${money(q.per_period_after, 2)}/month.` : `Then ${money(q.per_period_after, 2)}/week.`}</p>
          </>
        )}
      </div>
    </section>
  );
}

export default function ProposalEditPage() {
  return <Suspense fallback={<SkeletonRows rows={10} />}><Builder /></Suspense>;
}
