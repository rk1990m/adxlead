"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Badge, Button, ErrorState, Field, Input, PasswordInput, Select, SkeletonRows } from "@/components/ui";
import { FoldPanel } from "@/components/ui/fold";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { Choice } from "@/components/campaign-form";

type Provider = "adxlead" | "hubspot" | "pipedrive" | "zoho";
type CrmStatus = { provider: Provider; connected: boolean; stages: Record<string, string>; statuses: string[];
  waiting: number; error: string | null; last_poll: string | null; zoho_dcs: { id: string; label: string }[] };
type Stage = { pipeline: string | number | null; pipeline_label: string; id: string; label: string };

const STATUS_LABEL: Record<string, string> = { interested: "Interested", meeting_booked: "Call booked", meeting_done: "Call happened",
  proposal_sent: "Proposal sent", won: "Won", lost: "Lost" };
const NAME: Record<Provider, string> = { adxlead: "AdxLead", hubspot: "HubSpot", pipedrive: "Pipedrive", zoho: "Zoho CRM" };
const STEPS: Record<Exclude<Provider, "adxlead">, string[]> = {
  hubspot: ["In HubSpot: Settings, Integrations, Private Apps (or Development, Legacy apps), Create a private app.",
    "Scopes: contacts, companies and deals, read and write (add forms to pull HubSpot form leads).",
    "Create it, copy the access token (starts with pat-) and paste it here."],
  pipedrive: ["In Pipedrive: your name (top right), Personal preferences, API.", "Copy your personal API token and paste it here. Use an admin's token so AdxLead can see every stage."],
  zoho: ["Go to api-console.zoho.com (on your data centre, e.g. .in or .eu), Add Client, Self Client.",
    "Generate code with scope ZohoCRM.modules.ALL,ZohoCRM.settings.fields.READ, then swap it for a refresh token (Zoho's guide shows the one request).",
    "Paste the client id, client secret and the refresh token here."] };

/** Where the user works: AdxLead's own CRM (default) or their HubSpot / Pipedrive / Zoho CRM, kept in sync. */
export function CrmTab({ canManage }: { canManage: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [picked, setPicked] = useState<Provider | null>(null);
  const [f, setF] = useState({ token: "", client_id: "", client_secret: "", refresh_token: "", dc: "com" });
  const q = useQuery({ queryKey: ["crm"], queryFn: () => api.get<CrmStatus>("/crm") });
  const st = useQuery({ queryKey: ["crm-stages"], queryFn: () => api.get<{ stages: Stage[]; mapping: Record<string, string> }>("/crm/stages"),
    enabled: !!q.data?.connected });
  const inv = () => { qc.invalidateQueries({ queryKey: ["crm"] }); qc.invalidateQueries({ queryKey: ["crm-stages"] }); };
  const connect = useMutation({ mutationFn: (provider: Provider) => api.post("/crm/connect", { provider, ...f }),
    onSuccess: (_r, p) => { setF({ token: "", client_id: "", client_secret: "", refresh_token: "", dc: "com" }); setPicked(null); inv(); toast.success(`${NAME[p]} connected.`); },
    onError: toast.error });
  const disconnect = useMutation({ mutationFn: () => api.post("/crm/disconnect", { confirm: true }), onSuccess: () => { setPicked("adxlead"); inv(); toast.success("Back to AdxLead's own CRM."); }, onError: toast.error });
  const save = useMutation({ mutationFn: (mapping: Record<string, string>) => api.put("/crm/stages", { mapping }), onSuccess: () => { inv(); toast.success("Stages saved."); }, onError: toast.error });
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  if (!q.data) return <SkeletonRows rows={4} />;
  const d = q.data;
  const current: Provider = d.connected ? d.provider : "adxlead";
  const mode = picked || current;
  const ready = mode === "zoho" ? !!(f.client_id.trim() && f.client_secret.trim() && f.refresh_token.trim()) : !!f.token.trim();
  return (
    <div className="space-y-4">
      <FoldPanel id="settings:crm-where" title="Where you work" defaultOpen
        guide={{ what: "Choose where your contacts and deals live. AdxLead keeps finding leads and sending emails either way.",
          steps: ["Keep AdxLead's own CRM if you don't use another one. Nothing to connect.", "Already use HubSpot, Pipedrive or Zoho CRM? Pick it, then follow the steps in Connect below."],
          note: "Only the account owner can connect or disconnect a CRM." }}>
        <div className="grid gap-2 sm:grid-cols-2">
          <Choice on={mode === "adxlead"} onClick={() => setPicked("adxlead")} title="AdxLead's own CRM"
            body="Leads, Pipeline, Inbox, Proposals and Calendar right here. Nothing to connect." />
          {(["hubspot", "pipedrive", "zoho"] as const).map((p) => (
            <Choice key={p} on={mode === p} onClick={() => setPicked(p)} title={`My ${NAME[p]}`}
              body={`AdxLead keeps finding and emailing; contacts, deals and notes go to your ${NAME[p]}.`} />))}
        </div>
        {mode !== current && current !== "adxlead" && canManage && (
          <Button className="mt-3" loading={disconnect.isPending}
            onClick={async () => { if (await confirm({ title: `Disconnect ${NAME[current]}?`, body: `AdxLead stops sending changes. What is already in ${NAME[current]} stays there.`, confirm: "Disconnect" })) disconnect.mutate(); }}>Disconnect {NAME[current]}</Button>
        )}
      </FoldPanel>
      {mode !== "adxlead" && mode !== current && (
        <FoldPanel id={`settings:crm-connect-${mode}`} title={`Connect ${NAME[mode]}`} forceOpen
          guide={{ what: `Lets AdxLead add your leads, deals and notes to ${NAME[mode]}.`, note: "The key is saved encrypted and never shown again." }}>
          <ol className="mb-3 list-decimal space-y-1 pl-5 text-[13px] text-muted">{STEPS[mode].map((t) => <li key={t}>{t}</li>)}</ol>
          {current !== "adxlead" && <p className="mb-3 text-[13px] text-muted">Connecting {NAME[mode]} replaces {NAME[current]}.</p>}
          <div className="grid max-w-xl gap-3">
            {mode === "zoho" ? (<>
              <Field label="Data centre" htmlFor="z-dc"><Select id="z-dc" value={f.dc} onChange={(e) => setF({ ...f, dc: e.target.value })} disabled={!canManage}>
                {d.zoho_dcs.map((x) => <option key={x.id} value={x.id}>{x.label} (zoho.{x.id})</option>)}</Select></Field>
              <Field label="Client id" htmlFor="z-id"><Input id="z-id" value={f.client_id} onChange={(e) => setF({ ...f, client_id: e.target.value })} disabled={!canManage} /></Field>
              <Field label="Client secret" htmlFor="z-sec"><PasswordInput id="z-sec" value={f.client_secret} onChange={(e) => setF({ ...f, client_secret: e.target.value })} disabled={!canManage} /></Field>
              <Field label="Refresh token" htmlFor="z-ref"><PasswordInput id="z-ref" value={f.refresh_token} onChange={(e) => setF({ ...f, refresh_token: e.target.value })} disabled={!canManage} /></Field>
            </>) : (
              <Field label={mode === "hubspot" ? "Private app access token" : "Personal API token"} htmlFor="crm-token">
                <PasswordInput id="crm-token" value={f.token} onChange={(e) => setF({ ...f, token: e.target.value })} placeholder={mode === "hubspot" ? "pat-na1-..." : ""} disabled={!canManage} />
              </Field>)}
          </div>
          <Button className="mt-3" variant="primary" disabled={!ready || !canManage} loading={connect.isPending} onClick={() => connect.mutate(mode)}>Connect</Button>
          {!canManage && <p className="mt-2 text-[12.5px] text-muted">Only the account owner can connect a CRM.</p>}
        </FoldPanel>
      )}
      {d.connected && mode === current && current !== "adxlead" && (
        <FoldPanel id="settings:crm-connected" title={NAME[current]} badge={<Badge tone="bg-pine-tint text-pine">Connected</Badge>} defaultOpen
          guide={{ what: `Choose which ${NAME[current]} deal stage matches each AdxLead status.`, steps: ["For each status on the left, pick the stage on the right.", "Press Save."] }}>
          <p className="text-[13px] text-muted">A lead appears in {NAME[current]} when the conversation starts (they reply or write to you). Deals move with the stages below. If you close a deal as won or lost in {NAME[current]}, AdxLead stops emailing that lead.</p>
          {(d.waiting > 0 || d.error) && <p className="mt-2 text-[13px]">{d.waiting} change{d.waiting === 1 ? "" : "s"} waiting to send.{d.error && <span className="text-danger"> Last error: {d.error}</span>}</p>}
          <h3 className="mt-4 text-[13px] font-medium">AdxLead status → {NAME[current]} deal stage</h3>
          {current === "pipedrive" && <p className="mt-1 text-[12.5px] text-muted">Leave a status empty to keep the deal where it is. Won and lost are Pipedrive&apos;s deal status.</p>}
          {st.error ? <ErrorState error={st.error} retry={st.refetch} /> : !st.data ? <SkeletonRows rows={3} /> : (
            <StageMap name={NAME[current]} statuses={d.statuses} stages={st.data.stages} mapping={st.data.mapping} disabled={!canManage || save.isPending} onSave={(m) => save.mutate(m)} />
          )}
        </FoldPanel>
      )}
    </div>
  );
}

function StageMap({ name, statuses, stages, mapping, disabled, onSave }: { name: string; statuses: string[]; stages: Stage[]; mapping: Record<string, string>; disabled: boolean;
  onSave: (m: Record<string, string>) => void }) {
  const [m, setM] = useState(mapping);
  return (
    <div className="mt-2 space-y-2">
      {statuses.map((s) => (
        <div key={s} className="grid grid-cols-[150px_1fr] items-center gap-2 text-[13px]">
          <span>{STATUS_LABEL[s] || s}</span>
          <Select aria-label={`${name} stage for ${STATUS_LABEL[s] || s}`} value={m[s] || ""} disabled={disabled} onChange={(e) => setM({ ...m, [s]: e.target.value })}>
            <option value="">Don&apos;t move</option>
            {stages.map((x) => <option key={`${x.pipeline}-${x.id}`} value={x.id}>{x.pipeline_label}: {x.label}</option>)}
          </Select>
        </div>
      ))}
      <Button size="sm" variant="primary" disabled={disabled} onClick={() => onSave(m)}>Save stages</Button>
    </div>
  );
}
