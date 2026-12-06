"use client";
import { useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ImagePlus, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { fileProblem } from "@/lib/format";
import { Button, ErrorState, Panel, SkeletonRows } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { Choice } from "@/components/campaign-form";

type LogoInfo = { has_logo: boolean; show_in: "replies" | "all" | "off"; width?: number; height?: number; version?: string };

/** The campaign's logo in its emails: uploaded through the server's upload vault, redrawn as a small PNG,
 *  and sent inside the email (not loaded from a link). */
export function CampaignLogo({ campaignId, company }: { campaignId: number; company: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const fileRef = useRef<HTMLInputElement>(null);
  const key = ["campaign-logo", campaignId];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<LogoInfo>(`/campaigns/${campaignId}/logo`) });
  const done = (msg: string) => (d: LogoInfo) => { qc.setQueryData(key, d); toast.success(msg); };
  const upload = useMutation({
    mutationFn: (file: File) => { const fd = new FormData(); fd.append("file", file); return api.upload<LogoInfo>(`/campaigns/${campaignId}/logo`, fd); },
    onSuccess: done("Logo saved"), onError: (e: Error) => toast.error(e),
  });
  const where = useMutation({
    mutationFn: (show_in: LogoInfo["show_in"]) => api.post<LogoInfo>(`/campaigns/${campaignId}/logo/show-in`, { show_in }),
    onSuccess: done("Saved"), onError: (e: Error) => toast.error(e),
  });
  const remove = useMutation({
    mutationFn: () => api.del<LogoInfo>(`/campaigns/${campaignId}/logo`),
    onSuccess: done("Logo removed"), onError: (e: Error) => toast.error(e),
  });

  return (
    <Panel title="Logo in emails">
      {q.error ? <ErrorState error={q.error} retry={q.refetch} /> : !q.data ? <SkeletonRows rows={2} /> : (
        <div className="space-y-4">
          <p className="max-w-[72ch] text-[13px] text-muted">Your logo goes under the email text, inside the email itself, so it shows without &quot;load images&quot; in most mail apps. PNG, JPG or WebP, up to 1 MB. Every file is checked for viruses and redrawn as a small, clean image.</p>
          <div className="flex flex-wrap items-center gap-4">
            {q.data.has_logo
              ? <div className="rounded-[var(--radius-control)] border border-line bg-white p-3">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={`/api/v1/campaigns/${campaignId}/logo.png?v=${q.data.version}`} alt={`${company || "Your"} logo`}
                    width={Math.round((q.data.width || 200) / 2)} height={Math.round((q.data.height || 60) / 2)} className="block h-auto max-w-[200px]" />
                </div>
              : <p className="text-[13px] text-muted">No logo yet.</p>}
            <input ref={fileRef} type="file" accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" className="hidden"
              onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (!f) return; const bad = fileProblem(f, [".png", ".jpg", ".jpeg", ".webp"], 1); if (bad) toast.error(bad); else upload.mutate(f); }} />
            <Button type="button" size="sm" icon={<ImagePlus className="size-3.5" />} loading={upload.isPending} onClick={() => fileRef.current?.click()}>
              {q.data.has_logo ? "Replace logo" : "Upload logo"}
            </Button>
            {q.data.has_logo && <Button type="button" size="sm" variant="ghost" disabled={remove.isPending}
              onClick={async () => { if (await confirm({ title: "Remove the logo?", body: "Emails go out without a logo until you upload one again.", confirm: "Remove logo", danger: true })) remove.mutate(); }}>Remove</Button>}
          </div>
          {q.data.has_logo && (
            <div>
              <h3 className="mb-2 text-[13.5px] font-semibold">Which emails show it</h3>
              <div className="grid gap-2 sm:grid-cols-3">
                <Choice on={q.data.show_in === "replies"} onClick={() => where.mutate("replies")} title="Replies and proposals" body="Replies, proposals and payment emails: people already talking to you. Recommended." />
                <Choice on={q.data.show_in === "all"} onClick={() => where.mutate("all")} title="Every email" body="Cold emails too." />
                <Choice on={q.data.show_in === "off"} onClick={() => where.mutate("off")} title="Don't show it" body="Keep the logo but send plain emails." />
              </div>
              {q.data.show_in === "all" && <p className="mt-2 flex items-start gap-2 text-[12.5px] text-amber"><TriangleAlert className="mt-0.5 size-4 shrink-0" />Images in a first email to a stranger make spam filters more suspicious. Plain cold emails usually reach more inboxes.</p>}
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}
