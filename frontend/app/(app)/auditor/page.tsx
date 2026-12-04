"use client";
import Link from "next/link";
import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Eye, ShieldCheck, Upload } from "lucide-react";
import { api } from "@/lib/api";
import type { Issue, Job } from "@/lib/api";
import { useJob } from "@/lib/hooks";
import { dateTime } from "@/lib/format";
import { Button, Dialog, EmptyState, ErrorState, Input, PageHeader, Panel, ScorePill, SkeletonRows, StatusBadge, Tabs, Textarea } from "@/components/ui";
import { JobBar } from "@/components/shared";
import { HealthRing, IssueBreakdown, ReportActions, health } from "@/components/audit";
import { useToast } from "@/components/ui/feedback";

type AuditRow = {
  id: number; company: string; domain: string | null; website: string | null; email: string | null; status: string; score: number | null;
  audit_token: string | null; audit_views: number; issues: Issue[]; facts: Record<string, unknown> & { emails_found?: string[]; load_seconds?: number; platform?: string };
  audited_at: string; report_url: string | null;
};

function parseCsvUrls(text: string) {
  const rows = text.split(/\r?\n/).filter(Boolean);
  if (!rows.length) return [];
  const head = rows[0].toLowerCase().split(",").map((h) => h.trim().replace(/"/g, ""));
  const col = head.findIndex((h) => ["website", "url", "domain", "site"].includes(h));
  const body = col >= 0 ? rows.slice(1) : rows;
  return body.map((r) => r.split(",")[col >= 0 ? col : 0]?.trim().replace(/"/g, "")).filter((u) => u && /\./.test(u));
}

export default function AuditorPage() {
  const toast = useToast();
  const [tab, setTab] = useState("single");
  const [url, setUrl] = useState("");
  const [bulk, setBulk] = useState("");
  const [open, setOpen] = useState<AuditRow | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId, [["audits"], ["leads"]]);
  const fileRef = useRef<HTMLInputElement>(null);
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["audits"], queryFn: () => api.get<{ items: AuditRow[] }>("/audits") });

  const run = useMutation({
    mutationFn: (urls: string[]) => api.post<{ job: Job }>("/auditor/run", { urls }),
    onSuccess: (r) => { setJobId(r.job.id); setUrl(""); },
    onError: toast.error,
  });
  const bulkUrls = bulk.split(/[\n,\s]+/).map((u) => u.trim()).filter((u) => /\./.test(u));

  return (
    <>
      <PageHeader title="Website Auditor" description="Check any website for speed, mobile, security and Google basics, find contact emails, and get a report page you can share with the prospect." />
      <Panel pad={false}>
        <div className="px-4 pt-2"><Tabs value={tab} onChange={setTab} tabs={[{ id: "single", label: "One website" }, { id: "bulk", label: "Many websites" }]} /></div>
        <div className="p-4">
          {tab === "single" ? (
            <form className="flex flex-col gap-2 sm:flex-row" onSubmit={(e) => { e.preventDefault(); if (url.trim()) run.mutate([url.trim()]); }}>
              <Input aria-label="Website address" placeholder="acme.com" value={url} onChange={(e) => setUrl(e.target.value)} className="sm:max-w-md" />
              <Button type="submit" variant="primary" icon={<ShieldCheck className="size-4" />} loading={run.isPending || job?.status === "running"} disabled={!url.trim()}>Audit website</Button>
            </form>
          ) : (
            <div className="space-y-2">
              <Textarea aria-label="Websites, one per line" placeholder={"acme.com\nexample.co.uk\n…"} value={bulk} onChange={(e) => setBulk(e.target.value)} className="min-h-32" />
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="primary" loading={run.isPending || job?.status === "running"} disabled={!bulkUrls.length} onClick={() => run.mutate(bulkUrls.slice(0, 200))}>
                  Audit {bulkUrls.length || ""} website{bulkUrls.length === 1 ? "" : "s"}
                </Button>
                <input ref={fileRef} type="file" accept=".csv,text/csv" className="hidden" onChange={async (e) => {
                  const f = e.target.files?.[0]; e.target.value = "";
                  if (!f) return;
                  const urls = parseCsvUrls(await f.text());
                  if (!urls.length) toast.error("No website column found in that CSV.");
                  else { setBulk(urls.join("\n")); toast.success(`${urls.length} websites loaded from ${f.name}.`); }
                }} />
                <Button icon={<Upload className="size-4" />} onClick={() => fileRef.current?.click()}>Load from CSV</Button>
                <span className="text-[12.5px] text-muted">Up to 200 at a time.</span>
              </div>
            </div>
          )}
          {job && <div className="mt-3"><JobBar job={job} /></div>}
        </div>
      </Panel>

      <Panel title="Audit results" pad={false} className="mt-6">
        {error ? <ErrorState error={error} retry={refetch} /> : isLoading ? <SkeletonRows rows={8} /> : data?.items.length ? (
          <ul className="divide-y divide-line">
            {data.items.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center gap-4 px-4 py-3 hover:bg-canvas/60">
                <HealthRing value={health(a.issues)} />
                <button className="min-w-0 flex-1 text-left" onClick={() => setOpen(a)}>
                  <span className="block truncate text-[13.5px] font-medium hover:text-pine">{a.domain || a.company}</span>
                  <span className="block truncate text-[12.5px] text-muted">{a.issues.length} issue{a.issues.length === 1 ? "" : "s"} · {a.facts.emails_found?.length ? a.facts.emails_found[0] : "no email found"} · {dateTime(a.audited_at)}</span>
                </button>
                <span className="flex items-center gap-1 text-[12.5px] text-muted" title="Times the prospect opened the report"><Eye className="size-3.5" />{a.audit_views}</span>
                <ScorePill score={a.score} />
                <StatusBadge status={a.status} />
                <ReportActions url={a.report_url} compact />
              </li>
            ))}
          </ul>
        ) : <EmptyState icon={<ShieldCheck className="size-7" />} title="No audits yet" body="Enter a website above. Leads found by the Lead Hunter are audited automatically." />}
      </Panel>

      <Dialog open={!!open} onClose={() => setOpen(null)} title={open ? `Audit: ${open.domain || open.company}` : ""} wide
        footer={open && <><Link href={`/leads/view?id=${open.id}`}><Button>Open lead</Button></Link><Button variant="primary" onClick={() => setOpen(null)}>Done</Button></>}>
        {open && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-4">
              <HealthRing value={health(open.issues)} size={64} />
              <div className="text-[13px] text-muted">
                <div>Lead score <b className="text-ink">{open.score ?? "–"}</b> · {open.issues.length} issues</div>
                {open.facts.load_seconds != null && <div>Homepage loaded in {String(open.facts.load_seconds)}s{open.facts.platform ? ` · built on ${open.facts.platform}` : ""}</div>}
                <div>Report opened {open.audit_views} time{open.audit_views === 1 ? "" : "s"} by the prospect</div>
              </div>
            </div>
            <ReportActions url={open.report_url} />
            <IssueBreakdown issues={open.issues} />
            <div>
              <h3 className="mb-1 text-[12.5px] font-semibold text-muted">Contact information found</h3>
              <p className="text-[13.5px]">{open.facts.emails_found?.length ? open.facts.emails_found.join(", ") : "No email address found on the website."}</p>
            </div>
          </div>
        )}
      </Dialog>
    </>
  );
}
