"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy } from "lucide-react";
import { api } from "@/lib/api";
import { useState } from "react";
import { Badge, Button, Checkbox, ErrorState, Field, Input, Panel, PasswordInput, Select, SkeletonRows } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

type InboundInfo = { url: string | null; needs_domain: boolean; stats: Record<string, number>; first_approvals: number;
  mailboxes: { id: number; address: string; on: boolean }[]; google_url: string | null; google_key_set: boolean;
  sheet: { id: string | null; tab: string | null; mapping: Record<string, string>; rows_read: number | null };
  sheets_ready: boolean; share_with: string; hubspot: { connected: boolean; form_id: string | null } };
type SheetPreview = { sheet_id: string; headers: string[]; rows: number; mapping: Record<string, string>; fields: string[] };

const STAT_LABEL: Record<string, string> = { new: "new leads", attached: "known people", ignored: "sales pitches ignored",
  dropped: "bots stopped", invalid: "incomplete", held: "held as suspicious", duplicate: "duplicates skipped", test: "test leads" };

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
  const snippet = d?.url ? `<form action="${d.url}" method="post" data-adxlead>
  <input name="name" placeholder="Your name">
  <input name="email" type="email" placeholder="Email" required>
  <input name="company" placeholder="Company">
  <textarea name="message" placeholder="How can we help?" required></textarea>
  <input name="website_url" style="display:none" tabindex="-1" autocomplete="off">
  <button>Send</button>
</form>
<script>
/* Adds the ad / page the visitor came from and the time on the page. */
document.querySelectorAll("form[data-adxlead]").forEach(function (f) {
  var t0 = Date.now(), q = new URLSearchParams(location.search);
  function add(n, v) { if (!v) return; var i = document.createElement("input"); i.type = "hidden"; i.name = n; i.value = v; f.appendChild(i); }
  ["utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"].forEach(function (k) { add(k, q.get(k)); });
  add("_page", location.href.split("?")[0]); add("_ref", document.referrer);
  f.addEventListener("submit", function () { add("_t", String(Math.round((Date.now() - t0) / 1000))); });
});
</script>` : "";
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
                <code data-private="" className="break-all rounded bg-sunken px-2 py-1 text-[12.5px]">{d.url}</code>
                <Button size="sm" variant="ghost" icon={<Copy className="size-3.5" />} onClick={() => copy(d.url!)}>Copy link</Button>
                <Button size="sm" variant="ghost" loading={renew.isPending}
                  onClick={async () => { if (await confirm({ title: "Make a new link?", body: "The old link stops working at once. Forms using it will need the new one.", confirm: "New link" })) renew.mutate(); }}>New link</Button>
              </div>
              <p className="mt-2 text-muted">Send fields named name, email, company, website, phone and message (form post or JSON); other fields are kept as form answers. Add a hidden redirect field with a page on your own site to send people back there. A form on your own website shows as Verified.</p>
              <details className="mt-2"><summary className="cursor-pointer text-pine">Copy a ready form</summary>
                <pre data-private="" className="mt-2 overflow-x-auto rounded bg-sunken p-3 text-[12px]">{snippet}</pre>
                <Button className="mt-2" size="sm" variant="ghost" icon={<Copy className="size-3.5" />} onClick={() => copy(snippet)}>Copy form</Button>
              </details>
            </>)}
          </div>
          <GoogleAds campaignId={campaignId} info={d} />
          <SheetSource campaignId={campaignId} info={d} />
          <HubSpotForms campaignId={campaignId} info={d} />
          <div>
            <h3 className="font-medium">Facebook, Instagram, LinkedIn ads</h3>
            <p className="mt-1 max-w-[72ch] text-muted">Use Zapier or Make: trigger &quot;New lead&quot; in Facebook Lead Ads (or LinkedIn Lead Gen Forms), action &quot;Webhook POST&quot; to the link above as JSON. Map name, email, phone and message, add <code>platform</code> (facebook, instagram, linkedin), <code>ad_name</code> and <code>lead_id</code>; every other field is kept as a form answer. These leads show as Received: AdxLead can&apos;t check where Zapier got them.</p>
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

function useInv(campaignId: number) {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ["campaign-inbound", campaignId] });
}

/** Google Ads lead form webhook: the URL and the key typed into the form's Webhook integration. */
function GoogleAds({ campaignId, info }: { campaignId: number; info: InboundInfo }) {
  const toast = useToast();
  const inv = useInv(campaignId);
  const [key, setKey] = useState("");
  const save = useMutation({ mutationFn: (k: string) => api.post(`/campaigns/${campaignId}/inbound/google`, { key: k }),
    onSuccess: () => { setKey(""); inv(); toast.success("Key saved."); }, onError: toast.error });
  if (!info.google_url) return null;
  return (
    <div>
      <h3 className="flex items-center gap-2 font-medium">Google Ads lead forms {info.google_key_set && <Badge tone="bg-pine-tint text-pine">Key saved</Badge>}</h3>
      <p className="mt-1 max-w-[72ch] text-muted">In Google Ads: your lead form, Lead delivery, Webhook integration. Paste this URL, type a key of your own (8+ characters) there and the same key here, then press Send test data. Leads with the right key show as Verified.</p>
      <code data-private="" className="mt-1 block break-all rounded bg-sunken px-2 py-1 text-[12.5px]">{info.google_url}</code>
      <div className="mt-2 flex max-w-xl items-end gap-2">
        <Field label="Key" htmlFor={`gk-${campaignId}`}><PasswordInput id={`gk-${campaignId}`} value={key} onChange={(e) => setKey(e.target.value)} /></Field>
        <Button size="sm" variant="primary" disabled={key.trim().length < 8} loading={save.isPending} onClick={() => save.mutate(key.trim())}>Save key</Button>
        {info.google_key_set && <Button size="sm" variant="ghost" onClick={() => save.mutate("")}>Remove</Button>}
      </div>
    </div>
  );
}

/** A Google Sheet shared with the platform's service account: new rows become leads. */
function SheetSource({ campaignId, info }: { campaignId: number; info: InboundInfo }) {
  const toast = useToast();
  const inv = useInv(campaignId);
  const [link, setLink] = useState("");
  const [tab, setTab] = useState("");
  const [prev, setPrev] = useState<SheetPreview | null>(null);
  const [map, setMap] = useState<Record<string, string>>({});
  const [old, setOld] = useState(false);
  const preview = useMutation({ mutationFn: () => api.post<SheetPreview>(`/campaigns/${campaignId}/inbound/sheet/preview`, { sheet: link, tab }),
    onSuccess: (p) => { setPrev(p); setMap(p.mapping); }, onError: toast.error });
  const save = useMutation({ mutationFn: (off?: boolean) => api.put(`/campaigns/${campaignId}/inbound/sheet`, off ? { sheet: "" } : { sheet: link, tab, mapping: map, import_existing: old }),
    onSuccess: () => { setPrev(null); setLink(""); inv(); toast.success("Saved."); }, onError: toast.error });
  if (!info.sheets_ready) return (
    <div><h3 className="font-medium">Google Sheet</h3><p className="mt-1 text-muted">Not switched on for this server yet.</p></div>);
  return (
    <div>
      <h3 className="flex items-center gap-2 font-medium">Google Sheet {info.sheet.id && <Badge tone="bg-pine-tint text-pine">Reading new rows</Badge>}</h3>
      {info.sheet.id ? (
        <div className="mt-1 flex flex-wrap items-center gap-2 text-muted">
          <span>Every 3 minutes, new rows become leads (read up to row {info.sheet.rows_read}).</span>
          <Button size="sm" variant="ghost" loading={save.isPending} onClick={() => save.mutate(true)}>Stop reading</Button>
        </div>
      ) : (<>
        <p className="mt-1 max-w-[72ch] text-muted">Share your lead sheet with <code className="break-all">{info.share_with}</code> (Viewer), paste its link and check the columns. No Google sign-in needed. Rows show as Received.</p>
        <div className="mt-2 grid max-w-xl gap-2 sm:grid-cols-[1fr_140px]">
          <Field label="Sheet link" htmlFor={`sh-${campaignId}`}><Input id={`sh-${campaignId}`} value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://docs.google.com/spreadsheets/d/..." /></Field>
          <Field label="Tab (optional)" htmlFor={`st-${campaignId}`}><Input id={`st-${campaignId}`} value={tab} onChange={(e) => setTab(e.target.value)} /></Field>
        </div>
        <Button className="mt-2" size="sm" disabled={!link.trim()} loading={preview.isPending} onClick={() => preview.mutate()}>Check columns</Button>
        {prev && (
          <div className="mt-3 max-w-xl space-y-2">
            {prev.headers.map((h) => (
              <div key={h} className="grid grid-cols-[1fr_160px] items-center gap-2">
                <span className="truncate">{h || "(no header)"}</span>
                <Select aria-label={`Field for ${h}`} value={map[h] || ""} onChange={(e) => setMap({ ...map, [h]: e.target.value })}>
                  <option value="">Keep as an answer</option>
                  {prev.fields.map((f) => <option key={f} value={f}>{f}</option>)}
                </Select>
              </div>))}
            <Checkbox label={`Also import the ${prev.rows} row${prev.rows === 1 ? "" : "s"} already in the sheet`} checked={old} onChange={(e) => setOld(e.target.checked)} />
            <Button size="sm" variant="primary" loading={save.isPending} onClick={() => save.mutate(false)}>Start reading</Button>
          </div>)}
      </>)}
    </div>
  );
}

/** HubSpot forms (when HubSpot is the connected CRM): submissions become Verified leads. */
function HubSpotForms({ campaignId, info }: { campaignId: number; info: InboundInfo }) {
  const toast = useToast();
  const inv = useInv(campaignId);
  const forms = useQuery({ queryKey: ["hubspot-forms"], queryFn: () => api.get<{ forms: { id: string; name: string }[] }>("/crm/hubspot/forms"),
    enabled: info.hubspot.connected });
  const save = useMutation({ mutationFn: (form_id: string) => api.put(`/campaigns/${campaignId}/inbound/hubspot`, { form_id }),
    onSuccess: () => { inv(); toast.success("Saved."); }, onError: toast.error });
  if (!info.hubspot.connected) return null;
  return (
    <div>
      <h3 className="font-medium">HubSpot form</h3>
      <p className="mt-1 text-muted">New submissions of this form become leads of this campaign (from now on).</p>
      {forms.error ? <ErrorState error={forms.error} retry={forms.refetch} /> : (
        <div className="mt-2 max-w-xl">
          <Select aria-label="HubSpot form" value={info.hubspot.form_id || ""} disabled={save.isPending || !forms.data} onChange={(e) => save.mutate(e.target.value)}>
            <option value="">None</option>
            {(forms.data?.forms || []).map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          </Select>
        </div>)}
    </div>
  );
}
