"use client";
import { useCampaignFilter } from "@/lib/hooks";
import { Select } from "@/components/ui";

/** "All campaigns / <name>" filter. Hidden while there is only one campaign. */
export function CampaignFilter() {
  const [value, set, list] = useCampaignFilter();
  if (list.length < 2) return null;
  return (
    <Select aria-label="Campaign" value={value} onChange={(e) => set(e.target.value)} className="w-auto">
      <option value="">All campaigns</option>
      {list.map((c) => <option key={c.id} value={c.id}>{c.name}{c.status === "paused" ? " (paused)" : ""}</option>)}
    </Select>
  );
}

/** Picks the campaign a new lead, import or search belongs to. Hidden while there is only one. */
export function CampaignPicker({ value, onChange, id = "campaign" }: { value: string; onChange: (v: string) => void; id?: string }) {
  const [, , list] = useCampaignFilter();
  if (list.length < 2) return null;
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-[13px] font-medium">Campaign</label>
      <Select id={id} value={value || String(list.find((c) => c.is_default)?.id ?? "")} onChange={(e) => onChange(e.target.value)}>
        {list.map((c) => <option key={c.id} value={c.id}>{c.name}{c.status === "paused" ? " (paused)" : ""}</option>)}
      </Select>
    </div>
  );
}
