"use client";
import { CampaignPicker } from "@/components/campaign-select";
import { useCampaignFilter } from "@/lib/hooks";
import type { Campaign } from "@/lib/campaigns";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Briefcase, Building2, MapPin, Newspaper, Search, Star, Upload } from "lucide-react";
import { api } from "@/lib/api";
import type { Job, Lead } from "@/lib/api";
import { useJob, useMeta } from "@/lib/hooks";
import { ago, fileProblem } from "@/lib/format";
import { Button, Checkbox, EmptyState, Field, PageHeader, Panel, SkeletonRows, StatusBadge, Textarea, cx } from "@/components/ui";
import { JobBar, LeadTable } from "@/components/shared";
import { useToast } from "@/components/ui/feedback";

const SOURCES = [
  { id: "maps", label: "Google Maps", body: "Businesses in the cities and categories you choose", icon: MapPin },
  { id: "job_boards", label: "Job boards", body: "Companies hiring developers on LinkedIn, Indeed, Glassdoor, ZipRecruiter", icon: Briefcase },
  { id: "hiring", label: "Developer job sites", body: "Hacker News “Who is hiring”, Remotive, RemoteOK", icon: Building2 },
  { id: "funding", label: "Funding news", body: "Startups that just raised money (TechCrunch, Crunchbase News)", icon: Newspaper },
  { id: "agency_reviews", label: "Agency reviews", body: "Clients unhappy with their agency (from CSV files on the server)", icon: Star },
];

const lines = (s: string) => s.split(/[\n,]/).map((x) => x.trim()).filter(Boolean);

export default function HunterPage() {
  const { data: meta } = useMeta();
  const qc = useQueryClient();
  const toast = useToast();
  const [sources, setSources] = useState<string[]>(["maps", "job_boards"]);
  const [niches, setNiches] = useState<string | null>(null);
  const [cities, setCities] = useState<string | null>(null);
  const [terms, setTerms] = useState<string | null>(null);
  const [audit, setAudit] = useState(true);
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId, [["leads"], ["hunter-recent"], ["jobs"]]);
  const fileRef = useRef<HTMLInputElement>(null);
  const [filterCampaign] = useCampaignFilter();
  const [campaignId, setCampaignId] = useState("");
  const camps = useQuery({ queryKey: ["campaigns"], queryFn: () => api.get<{ items: Campaign[] }>("/campaigns") });
  const chosen = camps.data?.items.find((c) => String(c.id) === campaignId) || camps.data?.items.find((c) => (filterCampaign ? String(c.id) === filterCampaign : c.is_default));
  useEffect(() => { setNiches(null); setCities(null); setTerms(null); }, [chosen?.id]);
  const hs = chosen?.settings.hunter || {};
  const useMain = !chosen || chosen.is_default;
  const pick = (own: string[] | undefined, main: string[] | undefined) => (own?.length ? own : useMain ? main || [] : []);

  const nichesV = niches ?? pick(hs.maps?.niches, meta?.defaults.niches).join(", ");
  const citiesV = cities ?? pick(hs.maps?.cities, meta?.defaults.cities).join("\n");
  const termsV = terms ?? pick(hs.job_boards?.search_terms, meta?.defaults.search_terms).join(", ");

  const recent = useQuery({ queryKey: ["hunter-recent"], queryFn: () => api.get<{ items: Lead[]; total: number }>("/leads?sort=newest&page_size=15") });
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: () => api.get<{ items: Job[] }>("/jobs"), refetchInterval: job?.status === "running" ? 3000 : false });

  const run = useMutation({
    mutationFn: () => api.post<{ job: Job }>("/hunter/run", {
      sources, niches: lines(nichesV), cities: lines(citiesV), search_terms: lines(termsV), audit, campaign_id: chosen?.id,
    }),
    onSuccess: (r) => { setJobId(r.job.id); toast.success("Searching. You can leave this page; it keeps running."); },
    onError: toast.error,
  });
  const upload = useMutation({
    mutationFn: (file: File) => { const f = new FormData(); f.append("file", file); if (chosen) f.append("campaign_id", String(chosen.id)); return api.upload<{ added: number; duplicates: number; skipped: number }>("/hunter/import", f); },
    onSuccess: (r) => {
      toast.success(`Imported ${r.added} leads${r.duplicates ? `, ${r.duplicates} already existed` : ""}${r.skipped ? `, ${r.skipped} rows skipped` : ""}.`);
      qc.invalidateQueries({ queryKey: ["hunter-recent"] });
      qc.invalidateQueries({ queryKey: ["leads"] });
    },
    onError: toast.error,
  });
  const toggle = (id: string) => setSources((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  return (
    <>
      <PageHeader title="Lead Hunter" description="Choose where to look. The agent finds companies, removes duplicates and recruiters, then audits and qualifies them." />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="space-y-6">
          <Panel title="Where to look">
            {(camps.data?.items.length || 0) > 1 && (
              <div className="mb-4 max-w-sm"><CampaignPicker id="hunt-campaign" value={chosen ? String(chosen.id) : ""} onChange={setCampaignId} />
                <p className="mt-1 text-[12.5px] text-muted">New leads join this campaign. The fields below start from its targets.</p></div>
            )}
            <div className="grid gap-2 sm:grid-cols-2">
              {SOURCES.map((s) => {
                const on = sources.includes(s.id);
                return (
                  <button key={s.id} type="button" onClick={() => toggle(s.id)} aria-pressed={on}
                    className={cx("flex gap-3 rounded-[var(--radius-control)] border p-3 text-left transition-colors",
                      on ? "border-pine bg-pine-tint/50" : "border-line hover:border-line-strong")}>
                    <s.icon className={cx("mt-0.5 size-4 shrink-0", on ? "text-pine" : "text-muted")} />
                    <span><span className="block text-[13.5px] font-medium">{s.label}</span><span className="block text-[12.5px] text-muted">{s.body}</span></span>
                  </button>
                );
              })}
            </div>
            {(sources.includes("maps") || sources.includes("job_boards")) && (
              <div className="mt-4 grid gap-4 border-t border-line pt-4 sm:grid-cols-2">
                {sources.includes("maps") && <>
                  <Field label="Business types" hint="Comma separated, e.g. marketing agency, ecommerce store" htmlFor="niches">
                    <Textarea id="niches" className="min-h-20" value={nichesV} onChange={(e) => setNiches(e.target.value)} />
                  </Field>
                  <Field label="Cities" hint="One per line" htmlFor="cities"><Textarea id="cities" className="min-h-20" value={citiesV} onChange={(e) => setCities(e.target.value)} /></Field>
                </>}
                {sources.includes("job_boards") && (
                  <Field label="Job titles to search" hint="Companies posting these jobs" htmlFor="terms">
                    <Textarea id="terms" className="min-h-20" value={termsV} onChange={(e) => setTerms(e.target.value)} />
                  </Field>
                )}
              </div>
            )}
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
              <Checkbox label="Audit and qualify new leads right away" checked={audit} onChange={(e) => setAudit(e.target.checked)} />
              <Button variant="primary" icon={<Search className="size-4" />} disabled={!sources.length} loading={run.isPending || job?.status === "running"} onClick={() => run.mutate()}>
                Find leads
              </Button>
            </div>
            {job && <div className="mt-4"><JobBar job={job} /></div>}
          </Panel>

          <Panel title="Recently found" pad={false} action={<Link href="/leads?sort=newest" className="text-[12.5px] font-medium text-pine hover:underline">All leads</Link>}>
            {recent.isLoading ? <SkeletonRows /> : recent.data?.items.length ? <LeadTable leads={recent.data.items} compact />
              : <EmptyState title="No leads yet" body="Pick a source above and press Find leads." />}
          </Panel>
        </div>

        <div className="space-y-6">
          <Panel title="Import a CSV">
            <p className="text-[13px] text-muted">Columns we understand: company, website, email, phone, contact name, city, country. Duplicates are skipped. CSV only, up to 5 MB; every file is checked for viruses before it's read.{(camps.data?.items.length || 0) > 1 && chosen ? ` Rows join ${chosen.name}.` : ""}</p>
            <input ref={fileRef} type="file" accept=".csv,text/csv" className="hidden"
              onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (!f) return; const bad = fileProblem(f, [".csv"], 5); if (bad) toast.error(bad); else upload.mutate(f); }} />
            <Button className="mt-3 w-full" icon={<Upload className="size-4" />} loading={upload.isPending} onClick={() => fileRef.current?.click()}>Choose CSV file</Button>
          </Panel>
          <Panel title="Search history" pad={false}>
            {jobs.data?.items.length ? (
              <ul className="divide-y divide-line">{jobs.data.items.map((j) => (
                <li key={j.id} className="px-4 py-2.5">
                  <div className="flex items-center justify-between gap-2"><span className="truncate text-[13px] font-medium">{j.label}</span><StatusBadge status={j.status} label={j.status === "done" ? "Done" : j.status === "failed" ? "Failed" : "Running"} /></div>
                  <div className="text-[12px] text-muted">{ago(j.started_at)}{j.result && "new_leads" in j.result ? ` · ${j.result.new_leads} new leads` : ""}{j.error ? ` · ${j.error}` : ""}</div>
                </li>))}</ul>
            ) : <EmptyState title="No searches since the server started" body="Daily automatic searches are listed in the Today activity." />}
          </Panel>
        </div>
      </div>
    </>
  );
}
