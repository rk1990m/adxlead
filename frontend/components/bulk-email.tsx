"use client";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed } from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button, ErrorState, Field, Panel, PasswordInput, Select, SkeletonRows, Switch, cx } from "@/components/ui";
import { FoldPanel } from "@/components/ui/fold";
import { useConfirm, useToast } from "@/components/ui/feedback";
import type { KeyField } from "@/components/integration-group";

type Provider = "mailchimp" | "brevo";
type BulkStatus = {
  provider: Provider | ""; ready: boolean; sync_clients: boolean; list_id: string;
  added: number; removed: number; failed: number; waiting_clients: number;
  recent: { email: string; reason: string; status: string; error: string | null; updated_at: string }[];
};
type BulkList = { id: string; name: string; count: number };

const INFO: Record<Provider, { name: string; key: string; list: string; keyField: string; listField: string; steps: string[]; listSteps: string[] }> = {
  mailchimp: {
    name: "Mailchimp", key: "MAILCHIMP_API_KEY", list: "MAILCHIMP_LIST_ID", keyField: "Mailchimp API key", listField: "Audience",
    steps: ["Sign in to Mailchimp.", "Click your profile picture (bottom left), then Profile.", "Open Extras, then API keys.", "Click Create A Key, give it a name like AdxLead, and copy the key. It ends with something like -us21.", "Paste it here and save."],
    listSteps: ["An audience is your list of contacts in Mailchimp.", "Press Load my audiences and pick the one these people should join, e.g. Clients.", "No audience yet? In Mailchimp open Audience, then Create Audience."],
  },
  brevo: {
    name: "Brevo", key: "BREVO_API_KEY", list: "BREVO_LIST_ID", keyField: "Brevo API key", listField: "List",
    steps: ["Sign in to Brevo.", "Click your name (top right), then SMTP & API.", "Open the API keys tab and click Generate a new API key.", "Name it AdxLead and copy the key (it starts with xkeysib-). Brevo shows it only once.", "Paste it here and save."],
    listSteps: ["A list is a group of contacts in Brevo.", "Press Load my lists and pick the one these people should join, e.g. Clients.", "No list yet? In Brevo open Contacts, then Lists, then Add a new list."],
  },
};

/** Settings, Bulk email: connect the user's own Mailchimp or Brevo and choose who is added to its list. */
export function BulkEmailTab({ keys }: { keys: KeyField[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const val = (n: string) => keys.find((k) => k.name === n);
  const status = useQuery({ queryKey: ["bulk"], queryFn: () => api.get<BulkStatus>("/bulk") });
  const [provider, setProvider] = useState<Provider | "">("");
  const [apiKey, setApiKey] = useState("");
  const [lists, setLists] = useState<BulkList[] | null>(null);
  useEffect(() => { setProvider((val("BULK_PROVIDER")?.value as Provider) || ""); setLists(null); setApiKey(""); }, [keys]); // eslint-disable-line react-hooks/exhaustive-deps
  const info = provider ? INFO[provider] : null;
  const keySet = info ? !!val(info.key)?.is_set : false;
  const listId = info ? val(info.list)?.value || "" : "";
  const inv = () => { qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["bulk"] }); };

  const save = useMutation({
    mutationFn: (v: Record<string, string>) => api.put("/settings/keys", v),
    onSuccess: () => { toast.success("Saved."); inv(); },
    onError: toast.error,
  });
  const load = useMutation({
    mutationFn: () => api.post<{ items: BulkList[] }>("/bulk/lists", { provider }),
    onSuccess: (r) => { setLists(r.items); if (!r.items.length) toast.error(new Error(`No ${info?.listField.toLowerCase()} found. Create one in ${info?.name} first.`)); },
    onError: toast.error,
  });
  const sync = useMutation({
    mutationFn: () => api.post<{ added: number }>("/bulk/sync", {}),
    onSuccess: (r) => { toast.success(r.added ? `${r.added} client${r.added === 1 ? "" : "s"} added.` : "Every client is already on the list."); inv(); },
    onError: toast.error,
  });
  const disconnect = useMutation({
    mutationFn: () => api.put("/settings/keys", { clear: ["BULK_PROVIDER", "MAILCHIMP_API_KEY", "MAILCHIMP_LIST_ID", "BREVO_API_KEY", "BREVO_LIST_ID", "BULK_SYNC_CLIENTS"] }),
    onSuccess: () => { toast.success("Bulk email disconnected. Nobody new is added."); inv(); },
    onError: toast.error,
  });

  if (status.error) return <ErrorState error={status.error} retry={status.refetch} />;
  if (!status.data) return <SkeletonRows rows={5} />;
  const s = status.data;

  return (
    <div className="space-y-5">
      <Panel>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="max-w-[72ch] space-y-2 text-[13.5px]">
            <h2 className="flex items-center gap-2 text-[15px] font-semibold">Bulk email
              {s.ready ? <Badge tone="bg-pine-tint text-pine"><CheckCircle2 className="size-3" /> Connected to {INFO[s.provider as Provider].name}</Badge>
                : <Badge tone="bg-sunken text-muted"><CircleDashed className="size-3" /> Not set up</Badge>}</h2>
            <p className="text-muted">Newsletters and offers to people who already know you, sent all at once from your own Mailchimp or Brevo account. This app adds the right people to your list there; you write and send the newsletter in Mailchimp or Brevo.</p>
            <p className="text-muted">This is separate from cold emails. Cold emails to new leads go one by one from your Mailboxes and are never sent through Bulk email.</p>
          </div>
          {s.provider && <Button size="sm" variant="ghost" className="text-danger" loading={disconnect.isPending} onClick={async () => {
            if (await confirm({ title: "Disconnect bulk email?", body: "Your keys and choices here are deleted. People already on your Mailchimp or Brevo list stay there.", confirm: "Disconnect", danger: true })) disconnect.mutate();
          }}>Disconnect</Button>}
        </div>
      </Panel>

      <Step n={1} title="Choose your bulk email service" done={!!provider}
        help="Use the one you already have. Both have a free plan to start. Your contacts and newsletters stay in your own account.">
        <div className="grid max-w-xl gap-2 sm:grid-cols-2">
          {(Object.keys(INFO) as Provider[]).map((p) => (
            <label key={p} className={cx("cursor-pointer rounded-lg border p-3 text-[13px] focus-within:ring-2 focus-within:ring-pine/20", provider === p ? "border-pine bg-pine-tint" : "border-line")}>
              <input type="radio" name="bulk-provider" className="sr-only" checked={provider === p}
                onChange={() => { setProvider(p); setLists(null); save.mutate({ BULK_PROVIDER: p }); }} />
              <span className="block font-medium">{INFO[p].name}</span>
              <span className="text-muted">{p === "mailchimp" ? "Popular newsletter tool. Lists are called audiences." : "Newsletters and email marketing. Often cheaper for bigger lists."}</span>
            </label>
          ))}
        </div>
      </Step>

      {info && <Step n={2} title={`Connect your ${info.name} account`} done={keySet}
        help={`An API key lets this app add contacts to your ${info.name} list. It can't read your password. It is saved encrypted and never shown again.`}>
        <ol className="mb-3 list-decimal space-y-0.5 pl-5 text-[13px] text-muted">{info.steps.map((t) => <li key={t}>{t}</li>)}</ol>
        <form className="flex max-w-xl flex-col gap-2 sm:flex-row sm:items-end" onSubmit={(e) => { e.preventDefault(); if (apiKey.trim()) save.mutate({ [info.key]: apiKey.trim() }, { onSuccess: () => setApiKey("") }); }}>
          <div className="flex-1"><Field label={info.keyField} htmlFor="bulk-key" hint={keySet ? `Saved (${val(info.key)?.masked}). Paste a new one to replace it.` : undefined}>
            <PasswordInput id="bulk-key" autoComplete="off" value={apiKey} onChange={(e) => setApiKey(e.target.value)} />
          </Field></div>
          <Button type="submit" variant="primary" loading={save.isPending} disabled={!apiKey.trim()}>Save key</Button>
        </form>
      </Step>}

      {info && keySet && <Step n={3} title={`Pick the ${info.listField.toLowerCase()} people join`} done={!!listId && s.ready}
        help="Everyone this app adds goes into this one list, tagged AdxLead, so you can find them in your service.">
        <ul className="mb-3 list-disc space-y-0.5 pl-5 text-[13px] text-muted">{info.listSteps.map((t) => <li key={t}>{t}</li>)}</ul>
        <div className="flex max-w-xl flex-col gap-2 sm:flex-row sm:items-end">
          {lists ? (
            <div className="flex-1"><Field label={info.listField} htmlFor="bulk-list">
              <Select id="bulk-list" value={listId} onChange={(e) => save.mutate({ [info.list]: e.target.value })}>
                <option value="">Choose...</option>
                {lists.map((l) => <option key={l.id} value={l.id}>{l.name} ({l.count} contacts)</option>)}
              </Select>
            </Field></div>
          ) : listId ? <p className="flex-1 text-[13px]">Chosen: <span className="num font-medium">{listId}</span></p> : null}
          <Button loading={load.isPending} onClick={() => load.mutate()}>{lists ? "Reload" : provider === "mailchimp" ? "Load my audiences" : "Load my lists"}</Button>
        </div>
      </Step>}

      {s.ready && <Step n={4} title="Choose who is added" done
        help="Only leads who replied to you can be added. Leads this app found, and that haven't written back, can never join: sending them newsletters is spam, and Mailchimp and Brevo close accounts for it.">
        <div className="max-w-2xl space-y-4 text-[13px]">
          <div className="flex items-start gap-3">
            <Switch label="Add new clients automatically" checked={s.sync_clients} onChange={(v) => save.mutate({ BULK_SYNC_CLIENTS: v ? "on" : "" })} />
            <div>
              <p className="font-medium">Add new clients automatically</p>
              <p className="text-muted">When a deal is won with a client who replied to you, they join your list within 15 minutes.</p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button loading={sync.isPending} onClick={() => sync.mutate()}>Add clients now</Button>
            <span className="text-muted">{s.waiting_clients ? `${s.waiting_clients} client${s.waiting_clients === 1 ? "" : "s"} not on the list yet.` : "Every client is on the list."}</span>
          </div>
          <div>
            <p className="font-medium">A lead who replied and agreed</p>
            <p className="text-muted">Open the lead and press Add to bulk email list. The button shows only on leads who replied. You confirm that they agreed to get your emails, for example they asked for your newsletter or said yes.</p>
          </div>
          <div>
            <p className="font-medium">Your own subscribers</p>
            <p className="text-muted">People who signed up on your website: import them straight into {INFO[s.provider as Provider].name}. They don&apos;t need to pass through this app.</p>
          </div>
        </div>
      </Step>}

      {s.provider && <FoldPanel id="settings:bulk-what-happens" title="What happens"
        guide={{ what: "Nothing to fill here. It shows who is on your list and what is kept in step with your bulk email service." }}>
        <dl className="mb-4 flex flex-wrap gap-x-8 gap-y-2 text-[13px]">
          <div><dt className="text-muted">On your list</dt><dd className="num text-[18px] font-semibold">{s.added}</dd></div>
          <div><dt className="text-muted">Unsubscribed here, removed there</dt><dd className="num text-[18px] font-semibold">{s.removed}</dd></div>
          <div><dt className="text-muted">Couldn&apos;t add</dt><dd className={cx("num text-[18px] font-semibold", s.failed > 0 && "text-danger")}>{s.failed}</dd></div>
        </dl>
        <ul className="mb-4 list-disc space-y-0.5 pl-5 text-[13px] text-muted">
          <li>Anyone who unsubscribes from your emails here is unsubscribed in {INFO[s.provider as Provider].name} too.</li>
          <li>Anyone who unsubscribed in {INFO[s.provider as Provider].name} keeps that choice: this app never subscribes them again.</li>
          <li>A data request (erase) deletes the person from your list there as well.</li>
          <li>Leads who never replied, and unsubscribed or bounced addresses, are never added.</li>
        </ul>
        {s.recent.length > 0 && (
          <ul className="divide-y divide-line rounded-[var(--radius-control)] border border-line text-[13px]">
            {s.recent.map((r) => (
              <li key={r.email + r.updated_at} className="flex flex-wrap items-center gap-2 px-3 py-2">
                <span className="num min-w-0 flex-1 truncate">{r.email}</span>
                <span className="text-muted">{r.reason === "client" ? "Client" : "Agreed"}</span>
                <Badge tone={r.status === "added" ? "bg-pine-tint text-pine" : r.status === "failed" ? "bg-danger-tint text-danger" : "bg-sunken text-muted"}>
                  {r.status === "added" ? "Added" : r.status === "failed" ? "Failed" : "Removed"}</Badge>
                {r.error && <span className="w-full text-[12.5px] text-danger">{r.error}</span>}
              </li>
            ))}
          </ul>
        )}
      </FoldPanel>}
    </div>
  );
}

function Step({ n, title, help, done, children }: { n: number; title: string; help: string; done: boolean; children: React.ReactNode }) {
  return (
    <FoldPanel id={`settings:bulk-step-${n}`} defaultOpen={!done}
      title={<span className="inline-flex items-center gap-2.5"><span className={cx("num flex size-6 shrink-0 items-center justify-center rounded-full text-[12px] font-semibold", done ? "bg-pine text-white" : "bg-sunken text-muted")}>{n}</span>{title}</span>}
      badge={done ? <Badge tone="bg-pine-tint text-pine"><CheckCircle2 className="size-3" /> Done</Badge> : undefined}
      guide={{ what: help }}>
      {children}
    </FoldPanel>
  );
}
