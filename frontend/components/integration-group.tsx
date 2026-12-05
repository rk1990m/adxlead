"use client";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button, Field, Input, Panel, PasswordInput, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

export type KeyField = { name: string; label: string; help: string; secret: boolean; group: string; value: string | null; is_set: boolean; masked: string | null; unreadable: boolean };

const GROUP_TEST: Record<string, { id: string; label: string }[]> = {
  AI: [{ id: "ai", label: "Test AI keys" }],
  Email: [{ id: "email", label: "Send test email" }, { id: "inbox", label: "Test inbox" }],
  Payments: [{ id: "razorpay", label: "Test Razorpay" }],
};
const GROUP_INFO: Record<string, string> = {
  AI: "Writes emails, qualifies leads and reads replies.",
  Email: "The main mailbox: its server and login. Sends what its role says and reads replies.",
  Alerts: "Where escalations and the daily report go.",
  Payments: "Creates payment links on proposals.",
  Website: "The address used in audit and proposal links.",
  Optional: "Extra data sources. Leave empty if you don't use them.",
};

/** One group of keys from Settings (AI, Email, Payments...): shows what is set, edit, test, disconnect. */
export function IntegrationGroup({ group, fields }: { group: string; fields: KeyField[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [editing, setEditing] = useState(false);
  const [vals, setVals] = useState<Record<string, string>>({});
  const connected = fields.filter((f) => !f.help.toLowerCase().includes("optional") || f.is_set).every((f) => f.is_set) && fields.some((f) => f.is_set);
  const anySet = fields.some((f) => f.is_set);
  const broken = fields.some((f) => f.unreadable);

  function startEdit() {
    setVals(Object.fromEntries(fields.map((f) => [f.name, f.secret ? "" : f.value || ""])));
    setEditing(true);
  }
  const save = useMutation({
    mutationFn: () => api.put<{ changed: number }>("/settings/keys", vals),
    onSuccess: () => { toast.success(`${group} settings saved.`); setEditing(false); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: toast.error,
  });
  const clear = useMutation({
    mutationFn: () => api.put("/settings/keys", { clear: fields.map((f) => f.name) }),
    onSuccess: () => { toast.success(`${group} disconnected.`); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: toast.error,
  });
  const test = useMutation({
    mutationFn: (what: string) => api.post<{ ok: boolean; message: string }>(`/settings/test/${what}`),
    onSuccess: (r) => toast.success(r.message),
    onError: toast.error,
  });

  return (
    <Panel title={<span className="flex items-center gap-2">{group}
      {broken ? <Badge tone="bg-danger-tint text-danger"><TriangleAlert className="size-3" /> Re-enter</Badge>
        : connected ? <Badge tone="bg-pine-tint text-pine"><CheckCircle2 className="size-3" /> Connected</Badge>
        : anySet ? <Badge tone="bg-amber-tint text-amber">Partly set up</Badge>
        : <Badge tone="bg-sunken text-muted"><CircleDashed className="size-3" /> Not set up</Badge>}</span>}
      action={!editing && <div className="flex flex-wrap justify-end gap-1.5">
        {anySet && (GROUP_TEST[group] || []).map((t) => <Button key={t.id} size="sm" loading={test.isPending && test.variables === t.id} onClick={() => test.mutate(t.id)}>{t.label}</Button>)}
        <Button size="sm" variant={anySet ? "secondary" : "primary"} onClick={startEdit}>{anySet ? "Edit" : "Set up"}</Button>
      </div>}>
      <p className="mb-3 text-[13px] text-muted">{GROUP_INFO[group]}</p>
      {editing ? (
        <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }} className="space-y-3">
          {fields.map((f) => (
            <Field key={f.name} label={f.label} htmlFor={f.name} hint={f.secret && f.is_set ? `Saved (${f.masked}). Leave empty to keep it.` : f.help}>
              {f.secret ? <PasswordInput id={f.name} autoComplete="off" value={vals[f.name] || ""} onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })} />
                : <Input id={f.name} value={vals[f.name] || ""} onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })} />}
            </Field>
          ))}
          <div className="flex flex-wrap gap-2 pt-1">
            <Button type="submit" variant="primary" loading={save.isPending}>Save</Button>
            <Button type="button" onClick={() => setEditing(false)}>Cancel</Button>
            {anySet && <Button type="button" variant="ghost" className="ml-auto text-danger" loading={clear.isPending}
              onClick={async () => { if (await confirm({ title: `Disconnect ${group}?`, body: "Every saved value in this group is deleted. The agents stop using it until you set it up again.", confirm: "Disconnect", danger: true })) { setEditing(false); clear.mutate(); } }}>Disconnect</Button>}
          </div>
        </form>
      ) : (
        <dl className="grid gap-x-6 gap-y-1.5 text-[13px] sm:grid-cols-2">
          {fields.map((f) => (
            <div key={f.name} className="flex min-w-0 justify-between gap-3 border-b border-line/70 py-1">
              <dt className="truncate text-muted">{f.label}</dt>
              <dd className={cx("num truncate", !f.is_set && "text-faint")}>{f.unreadable ? <span className="text-danger">can&apos;t be read</span> : f.secret ? (f.is_set ? f.masked : "Not set") : f.value || "Not set"}</dd>
            </div>
          ))}
        </dl>
      )}
    </Panel>
  );
}

