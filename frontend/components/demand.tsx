"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { ErrorState, Panel, SkeletonRows } from "@/components/ui";

export type DemandGroup = { offer: string; business_type: string; reached: number; reply_rate: number; no_rate: number };
type DemandAnswer = { groups: DemandGroup[]; min_reached: number; min_accounts: number; offer?: string; days?: number };

const OFFER: Record<string, string> = { developers: "Developers", web_agency: "Web agency", ai_automation: "AI automation", marketing: "Marketing", custom: "Custom", other: "Other" };

/** Which business types answer which kind of offer, combined across every user. Never a company or one user's results. */
export function DemandTable({ path, campaign = false }: { path: string; campaign?: boolean }) {
  const q = useQuery({ queryKey: ["demand", path], queryFn: () => api.get<DemandAnswer>(path) });
  if (q.isLoading) return <SkeletonRows rows={3} />;
  if (q.isError) return <ErrorState error={q.error} retry={() => q.refetch()} />;
  const d = q.data!;
  const note = `A row shows only when at least ${d.min_reached} businesses of that type were emailed by at least ${d.min_accounts} different users. Rates are rounded to 5%.`;
  if (!d.groups.length) return <p className="text-[13px] text-muted">{campaign ? "Not enough combined results for this kind of offer yet." : "Not enough combined results yet."} {note}</p>;
  return (
    <div className="space-y-2">
      <Panel pad={false}>
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="text-left text-muted"><tr className="border-b border-line">
              {[...(campaign ? [] : ["Offer"]), "Business type", "Emailed", "Replied", "Said no"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-line">
              {d.groups.map((g) => (
                <tr key={g.offer + g.business_type}>
                  {!campaign && <td className="px-4 py-2.5">{OFFER[g.offer] || g.offer}</td>}
                  <td className="px-4 py-2.5 capitalize">{g.business_type}</td>
                  <td className="num px-4 py-2.5">{g.reached.toLocaleString()}+</td>
                  <td className="num px-4 py-2.5 text-pine">{g.reply_rate}%</td>
                  <td className="num px-4 py-2.5 text-muted">{g.no_rate}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <p className="text-[12.5px] text-muted">{note}</p>
    </div>
  );
}

/** Business types that replied best to this kind of offer across all users, as one-click additions. Hidden until there is enough data. */
export function DemandHints({ campaignId, have, onAdd }: { campaignId: number; have: string[]; onAdd: (businessType: string) => void }) {
  const q = useQuery({ queryKey: ["demand", `/campaigns/${campaignId}/demand`], queryFn: () => api.get<DemandAnswer>(`/campaigns/${campaignId}/demand`) });
  const lower = have.map((h) => h.toLowerCase());
  const groups = (q.data?.groups || []).filter((g) => g.reply_rate > 0).slice(0, 5);
  if (!groups.length) return null;
  return (
    <div className="px-1 py-3">
      <p className="mb-2 text-[12.5px] text-muted">Replied most to this kind of offer, all users combined:</p>
      <div className="flex flex-wrap gap-2">
        {groups.map((g) => {
          const added = lower.includes(g.business_type);
          return (
            <button key={g.business_type} type="button" disabled={added} onClick={() => onAdd(g.business_type)}
              className="rounded-[var(--radius-control)] border border-line px-2.5 py-1 text-[12.5px] capitalize hover:border-pine disabled:opacity-50">
              {g.business_type} <span className="num text-pine">{g.reply_rate}%</span>{added ? " (added)" : ""}
            </button>
          );
        })}
      </div>
    </div>
  );
}
