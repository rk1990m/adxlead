"use client";
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api } from "@/lib/api";
import { safeHref } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import { EmptyState, ErrorState, Field, Input, Pagination, Panel, Select, SkeletonRows } from "@/components/ui";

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

/** Admin: the businesses in the shared database, one row each, with search, filters and a CSV download. */
export function MasterCompaniesAdmin() {
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState(1);
  const search = useDebounced(q.trim(), 300);
  const params = new URLSearchParams({ q: search, filter, page: String(page), per_page: String(PER_PAGE) });
  const list = useQuery({
    queryKey: ["admin-master-companies", search, filter, page],
    queryFn: () => api.get<List>(`/admin/master/companies?${params.toString()}`),
    placeholderData: keepPreviousData,
  });
  const csv = `/api/v1/admin/master/companies.csv?${new URLSearchParams({ q: search, filter }).toString()}`;
  const d = list.data;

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
      {list.isLoading ? <div className="px-4 pb-4"><SkeletonRows /></div>
        : list.error ? <div className="px-4 pb-4"><ErrorState error={list.error} retry={list.refetch} /></div>
        : !d?.items.length ? <div className="px-4 pb-4"><EmptyState title="No businesses here" body={search || filter !== "all" ? "Nothing matches this search or filter." : "Add a CSV list above, or run a search, to fill the database."} /></div>
        : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[1100px] text-left text-[13px]">
                <thead className="text-[12px] text-muted">
                  <tr className="border-t border-line">
                    {["Company", "Type", "City", "Country", "Keywords", "Email", "Phone", "Website", "Contact person", "Scanned"].map((h) => (
                      <th key={h} className="px-3 py-2 font-normal first:pl-4 last:pr-4">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>{d.items.map((c) => {
                  const href = safeHref(c.website);
                  return (
                    <tr key={c.id} className="border-t border-line align-top">
                      <td className="px-3 py-2 pl-4 font-medium">{c.company}</td>
                      <td className="px-3 py-2">{c.type || "—"}</td>
                      <td className="px-3 py-2">{c.city || "—"}</td>
                      <td className="px-3 py-2">{c.country || "—"}</td>
                      <td className="max-w-[180px] px-3 py-2 text-muted">{c.keywords.join(", ") || "—"}</td>
                      <td className="px-3 py-2">{c.emails.length ? c.emails.map((e) => <div key={e} className="break-all">{e}</div>) : "—"}</td>
                      <td className="num whitespace-nowrap px-3 py-2">{c.phone || "—"}</td>
                      <td className="max-w-[200px] break-all px-3 py-2">{href ? <a href={href} target="_blank" rel="noopener noreferrer nofollow" className="text-pine hover:underline">{c.website}</a> : "—"}</td>
                      <td className="px-3 py-2">{c.contact_person ? <>{c.contact_person}{c.contact_role && <div className="text-[12px] text-muted">{c.contact_role}</div>}</> : "—"}</td>
                      <td className="whitespace-nowrap px-3 py-2 pr-4 text-muted">{c.scanned_at ? c.scanned_at.slice(0, 10) : c.website ? "Not yet" : "—"}</td>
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
