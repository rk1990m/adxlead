"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy } from "lucide-react";
import { api } from "@/lib/api";
import { Button, Checkbox, ErrorState, Panel, SkeletonRows } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

type InboundInfo = { url: string | null; needs_domain: boolean; stats: Record<string, number>; first_approvals: number;
  mailboxes: { id: number; address: string; on: boolean }[] };

const STAT_LABEL: Record<string, string> = { new: "new leads", attached: "known people", ignored: "sales pitches ignored",
  dropped: "bots stopped", invalid: "incomplete" };

/** People who contact the user first: a capture link for website forms / Zapier / n8n, and inbox mailboxes
 *  whose new senders become leads of this campaign. */
export function InboundPanel({ campaignId }: { campaignId: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const key = ["campaign-inbound", campaignId];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<InboundInfo>(`/campaigns/${campaignId}/inbound`) });
  const renew = useMutation({ mutationFn: () => api.post(`/campaigns/${campaignId}/inbound/renew`, { confirm: true }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: key }); toast.success("New link ready. Update it on your site."); }, onError: toast.error });
  const box = useMutation({ mutationFn: ({ id, on }: { id: number; on: boolean }) => api.post(`/mailboxes/${id}/inbound`, { campaign_id: on ? campaignId : null }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: key }); qc.invalidateQueries({ queryKey: ["mailboxes"] }); }, onError: toast.error });
  const copy = (text: string) => navigator.clipboard?.writeText(text).then(() => toast.success("Copied"), () => toast.error("Couldn't copy"));
  const d = q.data;
  const snippet = d?.url ? `<form action="${d.url}" method="post">
  <input name="name" placeholder="Your name">
  <input name="email" type="email" placeholder="Email" required>
  <input name="company" placeholder="Company">
  <textarea name="message" placeholder="How can we help?" required></textarea>
  <input name="website_url" style="display:none" tabindex="-1" autocomplete="off">
  <button>Send</button>
</form>` : "";
  const stats = Object.entries(d?.stats || {}).filter(([, n]) => n > 0);
  return (
    <Panel title="People who contact you">
      {q.error ? <ErrorState error={q.error} retry={q.refetch} /> : !d ? <SkeletonRows rows={3} /> : (
        <div className="space-y-4 text-[13px]">
          <p className="max-w-[72ch] text-muted">Leads who write to you first get the same treatment as the ones AdxLead finds: scored, answered the way this campaign answers interested people, and moved down the pipeline. Sales pitches and bots are filtered out. The first {d.first_approvals} replies wait for your approval.</p>
          <div>
            <h3 className="font-medium">Your form or Zapier / n8n</h3>
            {d.needs_domain ? <p className="mt-1 text-muted">Set your own link domain first (Settings, Integrations). The link always uses your domain.</p> : d.url && (<>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <code className="break-all rounded bg-sunken px-2 py-1 text-[12.5px]">{d.url}</code>
                <Button size="sm" variant="ghost" icon={<Copy className="size-3.5" />} onClick={() => copy(d.url!)}>Copy link</Button>
                <Button size="sm" variant="ghost" loading={renew.isPending}
                  onClick={async () => { if (await confirm({ title: "Make a new link?", body: "The old link stops working at once. Forms using it will need the new one.", confirm: "New link" })) renew.mutate(); }}>New link</Button>
              </div>
              <p className="mt-2 text-muted">Send fields named name, email, company, website, phone and message (form post or JSON). Add a hidden redirect field with a page on your own site to send people back there.</p>
              <details className="mt-2"><summary className="cursor-pointer text-pine">Copy a ready form</summary>
                <pre className="mt-2 overflow-x-auto rounded bg-sunken p-3 text-[12px]">{snippet}</pre>
                <Button className="mt-2" size="sm" variant="ghost" icon={<Copy className="size-3.5" />} onClick={() => copy(snippet)}>Copy form</Button>
              </details>
            </>)}
          </div>
          <div>
            <h3 className="font-medium">Your inbox</h3>
            <p className="mt-1 text-muted">New people who email these mailboxes become leads of this campaign. Automatic mail (no-reply, receipts, newsletters) is skipped.</p>
            <div className="mt-2 space-y-1.5">
              {d.mailboxes.length ? d.mailboxes.map((m) => <div key={m.id}><Checkbox label={m.address || "Main mailbox"} checked={m.on} disabled={box.isPending}
                onChange={(e) => box.mutate({ id: m.id, on: e.target.checked })} /></div>) : <p className="text-muted">Add a mailbox on the Mailboxes page first.</p>}
            </div>
          </div>
          {stats.length > 0 && <p className="text-muted">Last 30 days: {stats.map(([k, n]) => `${n} ${STAT_LABEL[k] || k}`).join(", ")}.</p>}
        </div>
      )}
    </Panel>
  );
}
