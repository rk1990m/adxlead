"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { ErrorState, SkeletonRows } from "@/components/ui";
import { FoldPanel } from "@/components/ui/fold";

type Row = { own: number; platform: number; server: number; failed: number; today: number };
type Usage = { days: number; services: Record<string, Row>; own_keys: Record<string, boolean>; platform_keys: boolean };

const ROWS: { id: string; label: string }[] = [
  { id: "places", label: "Google Places searches" },
  { id: "firecrawl", label: "Websites read through Firecrawl" },
  { id: "direct", label: "Websites our server read itself" },
  { id: "reoon", label: "Reoon address checks" },
  { id: "zerobounce", label: "ZeroBounce address checks" },
];

/** Settings > Integrations, under Lead data keys: how many calls this account made with each key in the last 30 days,
 *  and whose key paid for them. Counts only; never keys or addresses. */
export function KeyUsagePanel({ platformWord = "Included in your plan" }: { platformWord?: string }) {
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["key-usage"], queryFn: () => api.get<Usage>("/settings/key-usage") });
  return (
    <FoldPanel id="settings:key-usage" title="Lead data use, last 30 days"
      guide={{
        what: "How many searches, website reads and address checks your account made, and whose key each one used.",
        steps: ["Your key: counted on your own account with that service.", `${platformWord}: no key of yours was saved, so the one included with AdxLead was used.`, "Our server: the website was read by our server itself, slowly and only where the site allows it."],
        note: "Failed calls are counted too, for example when a key ran out of credit. A Firecrawl key that is refused is left alone for an hour, and websites are read by our server meanwhile.",
      }}>
      {error ? <ErrorState error={error} retry={refetch} /> : isLoading || !data ? <SkeletonRows rows={4} /> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[520px] text-[13px]">
            <thead className="text-left text-muted">
              <tr><th className="py-1.5 pr-3 font-medium">What</th><th className="px-3 font-medium">Your key</th><th className="px-3 font-medium">{platformWord}</th>
                <th className="px-3 font-medium">Our server</th><th className="px-3 font-medium">Failed</th><th className="px-3 font-medium">Today</th></tr>
            </thead>
            <tbody>
              {ROWS.map((r) => {
                const v = data.services[r.id] || { own: 0, platform: 0, server: 0, failed: 0, today: 0 };
                return (
                  <tr key={r.id} className="border-t border-line">
                    <td className="py-1.5 pr-3 text-ink">{r.label}</td>
                    <td className="px-3 tabular-nums">{v.own}</td><td className="px-3 tabular-nums">{v.platform}</td>
                    <td className="px-3 tabular-nums">{v.server}</td><td className="px-3 tabular-nums">{v.failed}</td><td className="px-3 tabular-nums">{v.today}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!data.platform_keys && <p className="mt-3 text-[12.5px] text-muted">Without your own key, Google Places searches and address checks are skipped; leads are found with the free sources and websites are read by our server.</p>}
        </div>
      )}
    </FoldPanel>
  );
}
