"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Badge, Button, Field, PasswordInput } from "@/components/ui";
import { FoldPanel } from "@/components/ui/fold";
import { useConfirm, useToast } from "@/components/ui/feedback";

type CalendlyState = { connected: boolean; name: string; email: string; scheduling_url: string; last_sync: string | null;
  error: string | null; campaigns: string[] };

/** Calendly as a campaign's calendar: connect once with a personal access token; campaigns pick it in their
 *  Interested leads panel. */
export function CalendlyCard({ canManage }: { canManage: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [token, setToken] = useState("");
  const q = useQuery({ queryKey: ["calendly"], queryFn: () => api.get<CalendlyState>("/calendly") });
  const set = (s: CalendlyState) => qc.setQueryData(["calendly"], s);
  const connect = useMutation({ mutationFn: () => api.post<CalendlyState>("/calendly/connect", { token }),
    onSuccess: (s) => { set(s); setToken(""); toast.success("Calendly connected."); }, onError: toast.error });
  const sync = useMutation({ mutationFn: () => api.post<CalendlyState & { result: Record<string, number> }>("/calendly/sync"),
    onSuccess: (s) => { set(s); toast.success(s.result?.new ? `${s.result.new} new meeting${s.result.new === 1 ? "" : "s"} found.` : "Checked. Nothing new."); },
    onError: toast.error });
  const off = useMutation({ mutationFn: () => api.post<CalendlyState>("/calendly/disconnect", { confirm: true }),
    onSuccess: (s) => { set(s); toast.success("Calendly disconnected."); }, onError: toast.error });
  const s = q.data;
  return (
    <FoldPanel id="settings:calendly" title="Calendly" badge={s?.connected ? <Badge tone="bg-pine-tint text-pine">Connected</Badge> : undefined}
      guide={{ what: "If your calls are booked on Calendly, each meeting with one of your leads gets the call brief in your 1-hour reminder and, afterwards, the \"did it happen?\" question and no-show follow-up.",
        steps: ["Connect Calendly below with a personal access token.", "Open a campaign, go to Interested leads and pick Calendly."],
        note: "Optional. Skip it if you use AdxLead's booking page or your own booking link." }}>
      {!s ? null : s.connected ? (
        <div className="space-y-2 text-[13px]">
          <div className="flex flex-wrap items-center gap-3">
            <Badge tone="bg-pine-tint text-pine">Connected{s.name ? `: ${s.name}` : ""}</Badge>
            <Button size="sm" loading={sync.isPending} onClick={() => sync.mutate()}>Check now</Button>
            {canManage && <Button size="sm" variant="ghost" loading={off.isPending}
              onClick={async () => { if (await confirm({ title: "Disconnect Calendly?", body: "New Calendly meetings stop coming in. Calls already here stay.", confirm: "Disconnect" })) off.mutate(); }}>Disconnect</Button>}
          </div>
          <p className="text-muted">{s.campaigns.length ? `Used by: ${s.campaigns.join(", ")}.` : "No campaign uses Calendly yet."}</p>
          {s.error && <p className="text-danger">{s.error}</p>}
        </div>
      ) : (
        <div className="max-w-xl">
          <ol className="mb-3 list-decimal space-y-1 pl-5 text-[13px] text-muted">
            <li>In Calendly: Integrations, API and Webhooks, Personal access tokens, Generate new token.</li>
            <li>Copy the token and paste it here.</li>
          </ol>
          <Field label="Personal access token" htmlFor="cal-token">
            <PasswordInput id="cal-token" value={token} onChange={(e) => setToken(e.target.value)} disabled={!canManage} />
          </Field>
          <Button className="mt-3" variant="primary" disabled={!token.trim() || !canManage} loading={connect.isPending} onClick={() => connect.mutate()}>Connect Calendly</Button>
          {!canManage && <p className="mt-2 text-[12.5px] text-muted">Only the account owner can connect Calendly.</p>}
        </div>
      )}
    </FoldPanel>
  );
}
