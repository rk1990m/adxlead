"use client";
import { useMemo } from "react";
import { Copy, ExternalLink, Printer, Share2 } from "lucide-react";
import type { Issue } from "@/lib/api";
import { ISSUE_GROUP } from "@/lib/format";
import { Button, cx } from "@/components/ui";
import { useToast } from "@/components/ui/feedback";

export function health(issues: Issue[]) {
  return Math.max(100 - issues.length * 9, 15);
}

export function HealthRing({ value, size = 44 }: { value: number; size?: number }) {
  const color = value >= 75 ? "var(--color-pine)" : value >= 50 ? "var(--color-amber)" : "var(--color-danger)";
  return (
    <div className="relative grid shrink-0 place-items-center rounded-full" style={{ width: size, height: size, background: `conic-gradient(${color} ${value}%, var(--color-sunken) 0)` }}
      role="img" aria-label={`Website health ${value} out of 100`}>
      <div className="absolute rounded-full bg-surface" style={{ inset: Math.max(4, size / 10) }} />
      <span className="num relative text-[13px] font-semibold" style={{ fontSize: size / 3.4 }}>{value}</span>
    </div>
  );
}

export function ReportActions({ url, compact }: { url: string | null; compact?: boolean }) {
  const toast = useToast();
  if (!url) return null;
  const copy = async () => { try { await navigator.clipboard.writeText(url); toast.success("Report link copied."); } catch { toast.error("Couldn't copy. Select the link and copy it manually."); } };
  const share = async () => {
    if (navigator.share) { try { await navigator.share({ title: "Website audit", url }); } catch { /* cancelled */ } } else copy();
  };
  return (
    <div className="flex flex-wrap gap-1.5">
      <a href={url} target="_blank" rel="noopener noreferrer"><Button size="sm" icon={<ExternalLink className="size-3.5" />}>{compact ? "" : "Open report"}</Button></a>
      <Button size="sm" icon={<Copy className="size-3.5" />} onClick={copy}>{compact ? "" : "Copy link"}</Button>
      {!compact && <Button size="sm" icon={<Share2 className="size-3.5" />} onClick={share}>Share</Button>}
      {!compact && <a href={url} target="_blank" rel="noopener noreferrer" title="Open the report, then use Print > Save as PDF"><Button size="sm" icon={<Printer className="size-3.5" />}>PDF</Button></a>}
    </div>
  );
}

export function IssueBreakdown({ issues }: { issues: Issue[] }) {
  const groups = useMemo(() => {
    const g: Record<string, Issue[]> = {};
    issues.forEach((i) => { (g[ISSUE_GROUP[i.code] || "Other"] ||= []).push(i); });
    return Object.entries(g);
  }, [issues]);
  if (!issues.length) return <p className="text-[13px] text-pine">No problems found. This website is in good shape.</p>;
  return (
    <div className="space-y-4">
      {groups.map(([group, list]) => (
        <div key={group}>
          <h3 className="mb-1.5 text-[12.5px] font-semibold text-muted">{group} <span className="num font-normal">({list.length})</span></h3>
          <ul className="space-y-1.5">{list.map((i) => (
            <li key={i.code} className="flex gap-2 text-[13.5px]">
              <span className={cx("mt-[7px] size-1.5 shrink-0 rounded-full", ["Security", "Mobile", "Availability", "Speed"].includes(group) ? "bg-danger" : "bg-amber")} />
              {i.text}
            </li>))}</ul>
        </div>
      ))}
    </div>
  );
}

