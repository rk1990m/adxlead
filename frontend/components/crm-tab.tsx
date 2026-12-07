"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Badge, Button, ErrorState, Field, Panel, PasswordInput, Select, SkeletonRows } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { Choice } from "@/components/campaign-form";

type CrmStatus = { provider: "adxlead" | "hubspot"; connected: boolean; stages: Record<string, string>; statuses: string[];
  waiting: number; error: string | null; last_poll: string | null };
type Stage = { pipeline: string; pipeline_label: string; id: string; label: string };

const STATUS_LABEL: Record<string, string> = { interested: "Interested", meeting_booked: "Call booked", meeting_done: "Call happened",
  proposal_sent: "Proposal sent", won: "Won", lost: "Lost" };

/** Where the user works: AdxLead's own CRM (default) or their HubSpot, kept in sync. */
export function CrmTab({ canManage }: { canManage: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [picked, setPicked] = useState<"adxlead" | "hubspot" | null>(null);
  const [token, setToken] = useState("");
  const q = useQuery({ queryKey: ["crm"], queryFn: () => api.get<CrmStatus>("/crm") });
  const st = useQuery({ queryKey: ["crm-stages"], queryFn: () => api.get<{ stages: Stage[]; mapping: Record<string, string> }>("/crm/stages"),
    enabled: !!q.data?.connected });
  const inv = () => { qc.invalidateQueries({ queryKey: ["crm"] }); qc.invalidateQueries({ queryKey: ["crm-stages"] }); };
  const connect = useMutation({ mutationFn: () => api.post("/crm/connect", { token }), onSuccess: () => { setToken(""); inv(); toast.success("HubSpot connected."); }, onError: toast.error });
  const disconnect = useMutation({ mutationFn: () => api.post("/crm/disconnect", { confirm: true }), onSuccess: () => { setPicked("adxlead"); inv(); toast.success("Back to AdxLead's own CRM."); }, onError: toast.error });
  const save = useMutation({ mutationFn: (mapping: Record<string, string>) => api.put("/crm/stages", { mapping }), onSuccess: () => { inv(); toast.success("Stages saved."); }, onError: toast.error });
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  if (!q.data) return <SkeletonRows rows={4} />;
  const d = q.data;
  const mode = picked || (d.connected ? "hubspot" : "adxlead");
  return (
    <div className="space-y-4">
      <Panel title="Where you work">
        <div className="grid gap-2 sm:grid-cols-2">
          <Choice on={mode === "adxlead"} onClick={() => setPicked("adxlead")} title="AdxLead's own CRM"
            body="Leads, Pipeline, Inbox, Proposals and Calendar right here. Nothing to connect." />
          <Choice on={mode === "hubspot"} onClick={() => setPicked("hubspot")} title="My HubSpot"
            body="AdxLead keeps finding and emailing; contacts, deals and notes go to your HubSpot." />
        </div>
        {mode === "adxlead" && d.connected && canManage && (
          <Button className="mt-3" loading={disconnect.isPending}
            onClick={async () => { if (await confirm({ title: "Disconnect HubSpot?", body: "AdxLead stops sending changes. What is already in HubSpot stays there.", confirm: "Disconnect" })) disconnect.mutate(); }}>Disconnect HubSpot</Button>
        )}
      </Panel>
      {mode === "hubspot" && !d.connected && (
        <Panel title="Connect HubSpot">
          <ol className="mb-3 list-decimal space-y-1 pl-5 text-[13px] text-muted">
            <li>In HubSpot: Settings, Integrations, Private Apps (or Development, Legacy apps), Create a private app.</li>
            <li>Scopes: contacts, companies and deals, read and write.</li>
            <li>Create it, copy the access token (starts with pat-) and paste it here.</li>
          </ol>
          <Field label="Private app access token" htmlFor="hs-token">
            <PasswordInput id="hs-token" value={token} onChange={(e) => setToken(e.target.value)} placeholder="pat-na1-..." disabled={!canManage} />
          </Field>
          <Button className="mt-3" variant="primary" disabled={!token.trim() || !canManage} loading={connect.isPending} onClick={() => connect.mutate()}>Connect</Button>
          {!canManage && <p className="mt-2 text-[12.5px] text-muted">Only the account owner can connect a CRM.</p>}
        </Panel>
      )}
      {d.connected && mode === "hubspot" && (
        <Panel title="HubSpot" action={<Badge tone="bg-pine-tint text-pine">Connected</Badge>}>
          <p className="text-[13px] text-muted">A lead appears in HubSpot when the conversation starts (they reply or write to you). Deals move with the stages below. If you close a deal as won or lost in HubSpot, AdxLead stops emailing that lead.</p>
          {(d.waiting > 0 || d.error) && <p className="mt-2 text-[13px]">{d.waiting} change{d.waiting === 1 ? "" : "s"} waiting to send.{d.error && <span className="text-danger"> Last error: {d.error}</span>}</p>}
          <h3 className="mt-4 text-[13px] font-medium">AdxLead status → HubSpot deal stage</h3>
          {st.error ? <ErrorState error={st.error} retry={st.refetch} /> : !st.data ? <SkeletonRows rows={3} /> : (
            <StageMap statuses={d.statuses} stages={st.data.stages} mapping={st.data.mapping} disabled={!canManage || save.isPending} onSave={(m) => save.mutate(m)} />
          )}
        </Panel>
      )}
    </div>
  );
}

function StageMap({ statuses, stages, mapping, disabled, onSave }: { statuses: string[]; stages: Stage[]; mapping: Record<string, string>; disabled: boolean;
  onSave: (m: Record<string, string>) => void }) {
  const [m, setM] = useState(mapping);
  return (
    <div className="mt-2 space-y-2">
      {statuses.map((s) => (
        <div key={s} className="grid grid-cols-[150px_1fr] items-center gap-2 text-[13px]">
          <span>{STATUS_LABEL[s] || s}</span>
          <Select aria-label={`HubSpot stage for ${STATUS_LABEL[s] || s}`} value={m[s] || ""} disabled={disabled} onChange={(e) => setM({ ...m, [s]: e.target.value })}>
            {stages.map((x) => <option key={`${x.pipeline}-${x.id}`} value={x.id}>{x.pipeline_label}: {x.label}</option>)}
          </Select>
        </div>
      ))}
      <Button size="sm" variant="primary" disabled={disabled} onClick={() => onSave(m)}>Save stages</Button>
    </div>
  );
}
