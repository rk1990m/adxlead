"use client";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Job } from "@/lib/api";
import { useJob } from "@/lib/hooks";
import { Button, EmptyState, ErrorState, Field, Input, Panel, SkeletonRows } from "@/components/ui";
import { useToast } from "@/components/ui/feedback";

type Import = { id: number; fname: string; keyword: string; location: string; rows: number; added: number; known: number; skipped: number; created_at: string; with_website: number };
type Stats = { companies: number; with_website: number; scanned: number; waiting: number; with_email: number; imports: Import[]; scan_max: number; max_rows: number };
type Result = { rows: number; added: number; known: number; skipped: number; with_website: number; import_id: number };
export type FetchWhat = { import_id: number } | { ids: number[] };

const DONE_KEYS = [["admin-master"], ["admin-master-companies"]];

/** Fetch website data for one uploaded list or for businesses picked in the list. One fetch runs at a time;
 *  the numbers and the list refresh when it ends. */
export function useWebsiteFetch() {
  const toast = useToast();
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId, DONE_KEYS);
  const start = useMutation({
    mutationFn: (what: FetchWhat) => api.post<{ job: Job }>("/admin/master/scan", what),
    onSuccess: (r) => { setJobId(r.job.id); toast.success("Fetching website data. The list updates when it's done."); },
    onError: (e: Error) => toast.error(e),
  });
  const running = start.isPending || (!!jobId && (!job || job.status === "running"));
  useEffect(() => {
    if (job?.status === "done") {
      const r = job.result as { scanned?: number; emails?: number; failed?: number } | null;
      toast.success(`Website data fetched: ${r?.scanned ?? 0} websites read, ${r?.emails ?? 0} new emails${r?.failed ? `, ${r.failed} didn't open` : ""}.`);
    } else if (job?.status === "failed") toast.error(new Error(job.error || "The fetch stopped."));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.status]);
  return { start: start.mutate, running, progress: running ? job?.progress || "Starting..." : "" };
}

/** Admin: put a list of businesses straight into the shared business database (no campaign, no leads), then scan their websites. */
export function MasterImportAdmin() {
  const qc = useQueryClient();
  const toast = useToast();
  const fileRef = useRef<HTMLInputElement>(null);
  const [keyword, setKeyword] = useState("");
  const [location, setLocation] = useState("");
  const [last, setLast] = useState<Result | null>(null);
  const [scanning, setScanning] = useState(false);
  const fetcher = useWebsiteFetch();
  const q = useQuery({ queryKey: ["admin-master"], queryFn: () => api.get<Stats>("/admin/master"), refetchInterval: scanning ? 5000 : false });
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin-master"] });
  const upload = useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData();
      fd.append("file", file); fd.append("keyword", keyword); fd.append("location", location);
      return api.upload<Result>("/admin/master/import", fd);
    },
    onSuccess: (r) => { setLast(r); if (fileRef.current) fileRef.current.value = ""; refresh(); },
    onError: (e: Error) => toast.error(e),
  });
  const scan = useMutation({
    mutationFn: () => api.post("/admin/master/scan", {}),
    onSuccess: () => { setScanning(true); toast.success("Scan started. The numbers below update as it goes."); refresh(); },
    onError: (e: Error) => toast.error(e),
  });
  const waiting = q.data?.waiting;
  useEffect(() => { if (scanning && waiting === 0) setScanning(false); }, [scanning, waiting]);
  if (q.isLoading) return <SkeletonRows />;
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  const d = q.data!;

  return (
    <div className="space-y-3">
      <Panel title="In the database now">
        <dl className="grid gap-3 text-[13.5px] sm:grid-cols-5">
          <div><dt className="text-muted">Businesses</dt><dd className="num text-[18px] font-semibold">{d.companies}</dd></div>
          <div><dt className="text-muted">With a website</dt><dd className="num text-[18px] font-semibold">{d.with_website}</dd></div>
          <div><dt className="text-muted">Websites scanned (30 days)</dt><dd className="num text-[18px] font-semibold">{d.scanned}</dd></div>
          <div><dt className="text-muted">Waiting for a scan</dt><dd className="num text-[18px] font-semibold">{d.waiting}</dd></div>
          <div><dt className="text-muted">With an email</dt><dd className="num text-[18px] font-semibold">{d.with_email}</dd></div>
        </dl>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button loading={scan.isPending} disabled={!d.waiting || scanning} onClick={() => scan.mutate()}>
            {scanning ? "Scanning..." : `Scan websites (up to ${Math.min(d.waiting, d.scan_max)})`}
          </Button>
          <span className="text-[13px] text-muted">Opens each business&apos;s own website and saves the email, phone and social pages it shows, plus the city, country, type and contact person when the site publishes them for search engines. Only empty fields are filled. One website a second; a website that fails is tried again after a week.</span>
        </div>
      </Panel>

      <Panel title="Add a list">
        <p className="mb-3 max-w-[72ch] text-[13px] text-muted">A CSV file with a first line naming the columns. Read: name or title, website, phone, address, city, country, category, email, contact person, designation. Up to {d.max_rows.toLocaleString()} rows and 5 MB a file. The businesses go into the database only: no campaign, no leads, and nobody is emailed.</p>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="What you searched (optional)"><Input value={keyword} onChange={(e) => setKeyword(e.target.value)} maxLength={80} placeholder="dentist" /></Field>
          <Field label="Where (optional)"><Input value={location} onChange={(e) => setLocation(e.target.value)} maxLength={80} placeholder="Dubai" /></Field>
          <Field label="CSV file">
            <input ref={fileRef} type="file" accept=".csv,text/csv" className="block w-full text-[13.5px]"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); }} disabled={upload.isPending} />
          </Field>
        </div>
        <p className="mt-2 text-[12px] text-muted">Fill in both boxes when the file is one search: for 30 days, a user who searches the same thing in the same place gets these businesses at once instead of a new search.</p>
        {upload.isPending && <p className="mt-3 text-[13px] text-muted">Checking and reading the file...</p>}
        {last && (
          <div className="mt-3 flex flex-wrap items-center gap-3 rounded-[var(--radius-control)] border border-line bg-sunken p-3 text-[13.5px]">
            <p className="min-w-0 flex-1">{last.rows} rows read: {last.added} new businesses, {last.known} already known, {last.skipped} skipped (no name). {last.with_website} have a website.</p>
            {last.with_website > 0 && <Button size="sm" variant="primary" loading={fetcher.running} disabled={fetcher.running}
              onClick={() => fetcher.start({ import_id: last.import_id })}>Fetch website data for these {Math.min(last.with_website, d.scan_max)}</Button>}
          </div>
        )}
      </Panel>

      <Panel title="Lists added">
        {d.imports.length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-[13.5px]">
              <thead className="text-[12px] text-muted"><tr><th className="py-1.5 pr-3 font-normal">File</th><th className="py-1.5 pr-3 font-normal">Search</th>
                <th className="py-1.5 pr-3 font-normal">Rows</th><th className="py-1.5 pr-3 font-normal">New</th><th className="py-1.5 pr-3 font-normal">Known</th><th className="py-1.5 pr-3 font-normal">Added on</th><th className="py-1.5 font-normal"><span className="sr-only">Website data</span></th></tr></thead>
              <tbody>{d.imports.map((i) => (
                <tr key={i.id} className="border-t border-line">
                  <td className="py-1.5 pr-3">{i.fname || "—"}</td>
                  <td className="py-1.5 pr-3">{i.keyword && i.location ? `${i.keyword} | ${i.location}` : i.keyword || i.location || "—"}</td>
                  <td className="num py-1.5 pr-3">{i.rows}</td><td className="num py-1.5 pr-3">{i.added}</td><td className="num py-1.5 pr-3">{i.known}</td>
                  <td className="py-1.5 pr-3">{i.created_at.slice(0, 10)}</td>
                  <td className="py-1.5 text-right">{i.with_website > 0 && <Button size="sm" disabled={fetcher.running}
                    aria-label={`Fetch website data for ${i.fname || "this list"}`} onClick={() => fetcher.start({ import_id: i.id })}>Fetch website data ({i.with_website})</Button>}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ) : <EmptyState title="No list added yet" body="Choose a CSV file above to add your first list of businesses." />}
        {fetcher.running && <p className="mt-2 text-[13px] text-muted" role="status">{fetcher.progress}</p>}
        <p className="mt-2 text-[12px] text-muted">Fetch website data reads the websites of that list, up to {d.scan_max} at a time, and skips the ones read in the last 30 days.</p>
      </Panel>
    </div>
  );
}
