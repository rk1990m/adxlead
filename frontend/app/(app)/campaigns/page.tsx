"use client";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Megaphone, Plus } from "lucide-react";
import { api } from "@/lib/api";
import type { Campaign } from "@/lib/campaigns";
import { SOURCE_LABEL, money, number } from "@/lib/format";
import { Badge, Button, EmptyState, ErrorState, PageHeader, SkeletonRows, Switch } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

export default function CampaignsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["campaigns"], queryFn: () => api.get<{ items: Campaign[] }>("/campaigns") });
  const toggle = useMutation({
    mutationFn: (c: Campaign) => api.patch(`/campaigns/${c.id}`, { status: c.status === "active" ? "paused" : "active" }),
    onSuccess: (_r, c) => {
      toast.success(c.status === "active" ? `${c.name} paused. Replies and proposals still go out.` : `${c.name} is running again.`);
      qc.invalidateQueries({ queryKey: ["campaigns"] });
      qc.invalidateQueries({ queryKey: ["meta"] });
    },
    onError: toast.error,
  });

  return (
    <>
      <PageHeader title="Campaigns" description="One campaign for each website or offer you sell. Every lead belongs to one campaign, and its emails, replies and proposals speak for that business."
        actions={<Link href="/campaigns/edit"><Button variant="primary" icon={<Plus className="size-4" />}>New campaign</Button></Link>} />
      {error ? <ErrorState error={error} retry={refetch} /> : isLoading || !data ? <SkeletonRows rows={6} /> : !data.items.length ? (
        <EmptyState icon={<Megaphone className="size-7" />} title="No campaigns yet" body="Your first campaign is created from your Settings the first time the app opens." />
      ) : (
        <div className="space-y-3">
          {data.items.map((c) => {
            const s = c.stats!;
            const offer = c.settings.offer || {};
            return (
              <section key={c.id} className="rounded-[var(--radius-panel)] border border-line bg-surface">
                <div className="flex flex-col gap-3 border-b border-line px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link href={`/campaigns/edit?id=${c.id}`} className="text-[15px] font-semibold hover:text-pine">{c.name}</Link>
                      {c.is_default && <Badge tone="bg-sunken text-muted">Default</Badge>}
                      {c.pricing === "cloudesk" && <Badge tone="bg-pine-tint text-pine">Price list + proposals</Badge>}
                      {c.status === "paused" && <Badge tone="bg-amber-tint text-amber">Paused</Badge>}
                    </div>
                    <p className="mt-0.5 truncate text-[13px] text-muted">
                      {c.is_default && !offer.one_liner ? "Uses your main Settings" : offer.one_liner || "No offer written yet. Add one before emails go out."}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-3">
                    <span className="flex items-center gap-2 text-[13px] text-muted">
                      <Switch label={`${c.name} running`} checked={c.status === "active"} disabled={toggle.isPending}
                        onChange={async () => {
                          if (c.status === "active" && !(await confirm({ title: `Pause ${c.name}?`, body: "No new leads are searched and no new cold emails go out for this campaign. Replies and proposals still go.", confirm: "Pause" }))) return;
                          toggle.mutate(c);
                        }} />
                      {c.status === "active" ? "Running" : "Paused"}
                    </span>
                    <Link href={`/campaigns/edit?id=${c.id}`}><Button size="sm">Edit</Button></Link>
                  </div>
                </div>
                <dl className="grid grid-cols-3 gap-px bg-line sm:grid-cols-6">
                  {[["Leads", number(s.leads)], ["In sequence", number(s.in_sequence)], ["Emails sent", number(s.sent)],
                    ["Replied", number(s.replies)], ["Interested", number(s.interested)],
                    ["Won", number(s.won), s.revenue ? money(s.revenue) : ""]].map(([l, v, sub]) => (
                    <div key={l} className="bg-surface px-4 py-2.5">
                      <dt className="text-[12px] text-muted">{l}</dt>
                      <dd className="num text-[16px] font-semibold">{v}{sub && <span className="ml-1.5 text-[12px] font-normal text-faint">{sub}</span>}</dd>
                    </div>
                  ))}
                </dl>
                <div className="flex flex-wrap gap-x-5 gap-y-1 px-4 py-2.5 text-[12.5px] text-muted">
                  <span>Finds leads on: {c.sources_on?.length ? c.sources_on.map((x) => SOURCE_LABEL[x] || x).join(", ") : <span className="text-amber">nothing yet, set up who to find</span>}</span>
                  <span>Sends from: {s.mailbox === "main" ? (c.mailbox.from_name ? `main mailbox as ${c.mailbox.from_name}` : "main mailbox") : c.mailbox.smtp_user}</span>
                  <span className="num">Today: {s.sent_today} of {s.cap_today}{s.mailbox === "main" ? " (shared)" : ""}</span>
                </div>
              </section>
            );
          })}
        </div>
      )}
    </>
  );
}
