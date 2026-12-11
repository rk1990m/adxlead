"use client";
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api } from "@/lib/api";
import { safeHref } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import { Button, EmptyState, ErrorState, Field, Input, Pagination, Panel, Select, SkeletonRows } from "@/components/ui";
import { useWebsiteFetch } from "@/components/master-import-admin";

type Company = {
  id: number; company: string; type: string | null; city: string | null; country: string | null; website: string | null;
  phone: string | null; contact_person: string | null; contact_role: string | null; emails: string[]; keywords: string[];
  sources: string | null; scanned_at: string | null; first_seen: string;
};
type List = { items: Company[]; total: number; page: number; per_page: number };

const FILTERS: { id: string; label: string }[] = [
  { id: "all", label: "All businesses" },
  { id: "imported", label: "From my CSV lists" },
  { id: "website_only", label: "Only a website (no email or phone yet)" },
  { id: "not_scanned", label: "Website not scanned yet" },
  { id: "with_email", label: "With an email" },
  { id: "no_email", label: "No email yet" },
  { id: "no_website", label: "No website" },
];
const PER_PAGE = 50;

/** Admin: the businesses in the shared database, one row each, with search, filters, a CSV download and
 *  "Fetch website data" for one row or the rows ticked. */
export function MasterCompaniesAdmin() {
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [picked, setPicked] = useState<number[]>([]);
  const fetcher = useWebsiteFetch();
  const search = useDebounced(q.trim(), 300);
  const params = new URLSearchParams({ q: search, filter, page: String(page), per_page: String(PER_PAGE) });
  const list = useQuery({
    queryKey: ["admin-master-companies", search, filter, page],
    queryFn: () => api.get<List>(`/admin/master/companies?${params.toString()}`),
    placeholderData: keepPreviousData,
  });
  const csv = `/api/v1/admin/master/companies.csv?${new URLSearchParams({ q: search, filter }).toString()}`;
  const d = list.data;
  const pickable = (d?.items || []).filter((c) => c.website).map((c) => c.id);
  const allPicked = pickable.length > 0 && pickable.every((id) => picked.includes(id));
  const toggle = (id: number) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const fetchPicked = () => { fetcher.start({ ids: picked }); setPicked([]); };

  return (
    <Panel title="Businesses" pad={false}
      action={<a href={csv} className="inline-flex items-center gap-2 rounded-[var(--radius-control)] border border-line px-3 py-1.5 text-[13px] font-medium hover:bg-sunken"><Download className="size-4" /> Download CSV</a>}>
      <div className="grid gap-3 p-4 sm:grid-cols-[minmax(0,1fr)_280px]">
        <Field label="Search" htmlFor="mc-q">
          <Input id="mc-q" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} maxLength={100} placeholder="Name, city, keyword, email..." />
        </Field>
        <Field label="Show" htmlFor="mc-f">
          <Select id="mc-f" value={filter} onChange={(e) => { setFilter(e.target.value); setPage(1); }}>
            {FILTERS.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
          </Select>
        </Field>
      </div>
      <div className="flex flex-wrap items-center gap-3 px-4 pb-3">
        <Button size="sm" variant="primary" disabled={!picked.length || fetcher.running} loading={fetcher.running} onClick={fetchPicked}>
          {picked.length ? `Fetch website data (${picked.length} picked)` : "Fetch website data"}</Button>
        <span className="text-[12.5px] text-muted" role="status">{fetcher.running ? fetcher.progress : picked.length ? "Reads these websites again, even if read before." : "Tick businesses with a website, or use Fetch on one row."}</span>
      </div>
      {list.isLoading ? <div className="px-4 pb-4"><SkeletonRows /></div>
        : list.error ? <div className="px-4 pb-4"><ErrorState error={list.error} retry={list.refetch} /></div>
        : !d?.items.length ? <div className="px-4 pb-4"><EmptyState title="No businesses here" body={search || filter !== "all" ? "Nothing matches this search or filter." : "Add a CSV list above, or run a search, to fill the database."} /></div>
        : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[1100px] text-left text-[13px]">
                <thead className="text-[12px] text-muted">
                  <tr className="border-t border-line">
                    <th className="w-8 py-2 pl-4"><input type="checkbox" aria-label="Pick every business with a website on this page" className="size-4 accent-[var(--color-pine)]"
                      checked={allPicked} disabled={!pickable.length} onChange={() => setPicked((p) => (allPicked ? p.filter((x) => !pickable.includes(x)) : Array.from(new Set([...p, ...pickable]))))} /></th>
                    {["Company", "Type", "City", "Country", "Keywords", "Email", "Phone", "Website", "Contact person", "Scanned"].map((h) => (
                      <th key={h} className="px-3 py-2 font-normal last:pr-4">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>{d.items.map((c) => {
                  const href = safeHref(c.website);
                  return (
                    <tr key={c.id} className="border-t border-line align-top">
                      <td className="py-2 pl-4">{c.website && <input type="checkbox" aria-label={`Pick ${c.company}`} className="size-4 accent-[var(--color-pine)]"
                        checked={picked.includes(c.id)} onChange={() => toggle(c.id)} />}</td>
                      <td className="px-3 py-2 font-medium">{c.company}</td>
                      <td className="px-3 py-2">{c.type || "—"}</td>
                      <td className="px-3 py-2">{c.city || "—"}</td>
                      <td className="px-3 py-2">{c.country || "—"}</td>
                      <td className="max-w-[180px] px-3 py-2 text-muted">{c.keywords.join(", ") || "—"}</td>
                      <td className="px-3 py-2">{c.emails.length ? c.emails.map((e) => <div key={e} className="break-all">{e}</div>) : "—"}</td>
                      <td className="num whitespace-nowrap px-3 py-2">{c.phone || "—"}</td>
                      <td className="max-w-[200px] break-all px-3 py-2">{href ? <a href={href} target="_blank" rel="noopener noreferrer nofollow" className="text-pine hover:underline">{c.website}</a> : "—"}</td>
                      <td className="px-3 py-2">{c.contact_person ? <>{c.contact_person}{c.contact_role && <div className="text-[12px] text-muted">{c.contact_role}</div>}</> : "—"}</td>
                      <td className="whitespace-nowrap px-3 py-2 pr-4 text-muted">{c.scanned_at ? c.scanned_at.slice(0, 10) : c.website ? "Not yet" : "—"}
                        {c.website && <button type="button" disabled={fetcher.running} onClick={() => fetcher.start({ ids: [c.id] })}
                          aria-label={`Fetch website data for ${c.company}`}
                          className="ml-2 rounded-md px-1.5 py-0.5 text-[12.5px] font-medium text-pine hover:bg-sunken disabled:opacity-50">Fetch</button>}</td>
                    </tr>
                  );
                })}</tbody>
              </table>
            </div>
            <Pagination page={d.page} pageSize={d.per_page} total={d.total} onPage={setPage} />
          </>
        )}
    </Panel>
  );
}
