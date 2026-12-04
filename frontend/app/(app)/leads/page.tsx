"use client";
import { CampaignFilter, CampaignPicker } from "@/components/campaign-select";
import { useCampaignFilter } from "@/lib/hooks";
import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Plus, Users } from "lucide-react";
import { ApiError, api } from "@/lib/api";
import type { Job, Lead } from "@/lib/api";
import { useDebounced, useJob, useMeta } from "@/lib/hooks";
import { SOURCE_LABEL, STATUS_LABEL } from "@/lib/format";
import { Button, Checkbox, Dialog, EmptyState, ErrorState, Field, Input, PageHeader, Pagination, Panel, Select, SkeletonRows } from "@/components/ui";
import { JobBar, LeadTable } from "@/components/shared";
import { useConfirm, useToast } from "@/components/ui/feedback";

type Page = { items: Lead[]; total: number; page: number; page_size: number };

function LeadsView() {
  const params = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const { data: meta } = useMeta();
  const [q, setQ] = useState(params.get("q") || "");
  const [status, setStatus] = useState(params.get("status") || "");
  const [source, setSource] = useState(params.get("source") || "");
  const [minScore, setMinScore] = useState(params.get("min_score") || "");
  const [hasEmail, setHasEmail] = useState(params.get("has_email") === "1");
  const [sort, setSort] = useState(params.get("sort") || "score");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [adding, setAdding] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId, [["leads"]]);
  const dq = useDebounced(q);
  const [campaign] = useCampaignFilter();

  const filters = new URLSearchParams();
  if (dq) filters.set("q", dq);
  if (campaign) filters.set("campaign", campaign);
  if (status) filters.set("status", status);
  if (source) filters.set("source", source);
  if (minScore) filters.set("min_score", minScore);
  if (hasEmail) filters.set("has_email", "1");
  const fstr = filters.toString();

  useEffect(() => { setPage(1); setSelected(new Set()); }, [fstr]);
  useEffect(() => { router.replace(`/leads${fstr ? `?${fstr}` : ""}`, { scroll: false }); }, [fstr, router]);

  const { data, isLoading, error, refetch, isFetching } = useQuery({
    queryKey: ["leads", fstr, sort, page],
    queryFn: () => api.get<Page>(`/leads?${fstr}&sort=${sort}&page=${page}&page_size=25`),
    placeholderData: keepPreviousData,
  });

  const bulk = useMutation({
    mutationFn: (b: { action: string; status?: string }) => api.post<{ job?: Job; done?: number }>("/leads/bulk", { ids: [...selected], ...b }),
    onSuccess: (r, b) => {
      if (r.job) { setJobId(r.job.id); toast.success(`${b.action === "audit" ? "Auditing" : "Qualifying"} ${selected.size} leads in the background.`); }
      else toast.success(`${r.done} leads updated.`);
      setSelected(new Set());
      qc.invalidateQueries({ queryKey: ["leads"] });
    },
    onError: toast.error,
  });

  const filtered = !!(dq || status || source || minScore || hasEmail);

  return (
    <>
      <PageHeader title="Leads" description="Every company the agent found, with its score, qualification and where it is in your sales process."
        actions={<>
          <a href={`/api/v1/leads/export.csv?${fstr}`} download><Button icon={<Download className="size-4" />}>Export CSV</Button></a>
          <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setAdding(true)}>Add lead</Button>
        </>} />
      {job && <div className="mb-4"><JobBar job={job} /></div>}
      <Panel pad={false}>
        <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
          <Input aria-label="Search" placeholder="Search company, email, city…" value={q} onChange={(e) => setQ(e.target.value)} className="w-full sm:w-64" />
          <CampaignFilter />
          <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} className="w-auto">
            <option value="">All statuses</option>
            {(meta?.statuses || []).map((s) => <option key={s} value={s}>{STATUS_LABEL[s] || s}</option>)}
          </Select>
          <Select aria-label="Source" value={source} onChange={(e) => setSource(e.target.value)} className="w-auto">
            <option value="">All sources</option>
            {(meta?.lead_sources || []).map((s) => <option key={s} value={s}>{SOURCE_LABEL[s] || s}</option>)}
          </Select>
          <Select aria-label="Minimum score" value={minScore} onChange={(e) => setMinScore(e.target.value)} className="w-auto">
            <option value="">Any score</option><option value="30">30+</option><option value="50">50+</option><option value="70">70+</option>
          </Select>
          <Checkbox label="Has email" checked={hasEmail} onChange={(e) => setHasEmail(e.target.checked)} />
          <Select aria-label="Sort" value={sort} onChange={(e) => setSort(e.target.value)} className="ml-auto w-auto">
            <option value="score">Best score first</option><option value="newest">Newest first</option>
            <option value="updated">Recently updated</option><option value="company">Company A–Z</option>
          </Select>
        </div>
        {selected.size > 0 && (
          <div className="flex flex-wrap items-center gap-2 border-b border-line bg-pine-tint/50 px-4 py-2 text-[13px]">
            <b className="font-semibold">{selected.size} selected</b>
            <Button size="sm" onClick={() => bulk.mutate({ action: "audit" })}>Run audit</Button>
            <Button size="sm" onClick={() => bulk.mutate({ action: "qualify" })}>Qualify</Button>
            <Select aria-label="Change status" className="h-7 w-auto text-[13px]" value="" onChange={(e) => e.target.value && bulk.mutate({ action: "status", status: e.target.value })}>
              <option value="">Change status…</option>
              {["interested", "meeting_booked", "nurture", "lost", "disqualified"].map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
            </Select>
            <Button size="sm" variant="danger" onClick={async () => {
              if (await confirm({ title: `Delete ${selected.size} leads?`, body: "Their audits, emails and notes are deleted too. This can't be undone.", confirm: "Delete", danger: true })) bulk.mutate({ action: "delete" });
            }}>Delete</Button>
            <button className="ml-auto text-muted hover:text-ink" onClick={() => setSelected(new Set())}>Clear</button>
          </div>
        )}
        {error ? <ErrorState error={error} retry={refetch} /> : isLoading ? <SkeletonRows rows={10} /> : data && data.items.length ? (
          <div className={isFetching ? "opacity-70 transition-opacity" : ""}>
            <LeadTable leads={data.items} selected={selected} onSelect={setSelected} />
            <Pagination page={page} pageSize={25} total={data.total} onPage={setPage} />
          </div>
        ) : (
          <EmptyState icon={<Users className="size-7" />} title={filtered ? "No leads match these filters" : "No leads yet"}
            body={filtered ? "Try removing a filter." : "Use the Lead Hunter to find companies, import a CSV, or add a lead by hand."}
            action={filtered ? <Button onClick={() => { setQ(""); setStatus(""); setSource(""); setMinScore(""); setHasEmail(false); }}>Clear filters</Button>
              : <Link href="/hunter"><Button variant="primary">Open Lead Hunter</Button></Link>} />
        )}
      </Panel>
      <AddLeadDialog open={adding} onClose={() => setAdding(false)} />
    </>
  );
}

function AddLeadDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const router = useRouter();
  const [f, setF] = useState({ company: "", website: "", email: "", contact_name: "", city: "", campaign_id: "" });
  const [filterCampaign] = useCampaignFilter();
  useEffect(() => { if (open) setF((x) => ({ ...x, campaign_id: filterCampaign })); }, [open, filterCampaign]);
  const [err, setErr] = useState<{ msg: string; leadId?: number } | null>(null);
  const m = useMutation({
    mutationFn: () => api.post<{ lead: Lead }>("/leads", f),
    onSuccess: (r) => {
      toast.success(`${r.lead.company} added.`);
      qc.invalidateQueries({ queryKey: ["leads"] });
      onClose();
      setF({ company: "", website: "", email: "", contact_name: "", city: "", campaign_id: "" });
      router.push(`/leads/view?id=${r.lead.id}`);
    },
    onError: (e) => setErr({ msg: e.message, leadId: e instanceof ApiError ? (e.data.lead_id as number | undefined) : undefined }),
  });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => { setErr(null); setF({ ...f, [k]: e.target.value }); };
  return (
    <Dialog open={open} onClose={onClose} title="Add a lead"
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={m.isPending} disabled={!f.company && !f.website} onClick={() => m.mutate()}>Add lead</Button></>}>
      <div className="space-y-3">
        <Field label="Company" htmlFor="c"><Input id="c" value={f.company} onChange={set("company")} /></Field>
        <CampaignPicker id="add-campaign" value={f.campaign_id} onChange={(v) => setF({ ...f, campaign_id: v })} />
        <Field label="Website" htmlFor="w" hint="We'll audit it and look for contact emails."><Input id="w" placeholder="acme.com" value={f.website} onChange={set("website")} /></Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Contact name" htmlFor="n"><Input id="n" value={f.contact_name} onChange={set("contact_name")} /></Field>
          <Field label="Email" htmlFor="e"><Input id="e" type="email" value={f.email} onChange={set("email")} /></Field>
        </div>
        <Field label="City" htmlFor="ci"><Input id="ci" value={f.city} onChange={set("city")} /></Field>
        {err && <p role="alert" className="rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-[13px] text-amber">
          {err.msg} {err.leadId && <Link className="font-medium underline" href={`/leads/view?id=${err.leadId}`} onClick={onClose}>Open it</Link>}
        </p>}
      </div>
    </Dialog>
  );
}

export default function LeadsPage() {
  return <Suspense fallback={<SkeletonRows rows={10} />}><LeadsView /></Suspense>;
}
