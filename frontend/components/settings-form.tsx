"use client";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button, Input, Panel, Switch, Textarea } from "@/components/ui";
import { useToast } from "@/components/ui/feedback";

export type BizField = { path: string; label: string; help: string; kind: "text" | "int" | "bool" | "csv" | "lines"; value: unknown };

function toText(f: BizField) {
  if (Array.isArray(f.value)) return f.value.join(f.kind === "lines" ? "\n" : ", ");
  return f.value == null ? "" : String(f.value);
}

/** Saved values from Settings (config overrides): one row per field, saved together. */
export function BusinessForm({ fields, intro, sticky = true }: { fields: BizField[]; intro?: React.ReactNode; sticky?: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const initial = useMemo(() => Object.fromEntries(fields.map((f) => [f.path, f.kind === "bool" ? !!f.value : toText(f)])), [fields]);
  const [vals, setVals] = useState<Record<string, string | boolean>>(initial);
  useEffect(() => setVals(initial), [initial]);
  const dirty = fields.some((f) => vals[f.path] !== initial[f.path]);
  const save = useMutation({
    mutationFn: () => api.put("/settings/business", Object.fromEntries(fields.filter((f) => vals[f.path] !== initial[f.path]).map((f) => [f.path, vals[f.path]]))),
    onSuccess: () => { toast.success("Settings saved."); qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["meta"] }); },
    onError: toast.error,
  });
  return (
    <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <Panel>
        {intro && <p className="mb-4 max-w-[72ch] text-[13px] text-muted">{intro}</p>}
        <div className="divide-y divide-line">
          {fields.map((f) => (
            <div key={f.path} className="grid gap-2 py-4 first:pt-0 last:pb-0 md:grid-cols-[260px_1fr] md:gap-6">
              <div><label htmlFor={f.path} className="text-[13px] font-medium">{f.label}</label>{f.help && <p className="mt-0.5 text-[12.5px] text-muted">{f.help}</p>}</div>
              <div className="max-w-xl">
                {f.kind === "bool" ? <Switch label={f.label} checked={!!vals[f.path]} onChange={(v) => setVals({ ...vals, [f.path]: v })} />
                  : f.kind === "lines" ? <Textarea id={f.path} value={String(vals[f.path] ?? "")} onChange={(e) => setVals({ ...vals, [f.path]: e.target.value })} className="min-h-28" />
                  : <Input id={f.path} type={f.kind === "int" ? "number" : "text"} min={f.kind === "int" ? 0 : undefined} value={String(vals[f.path] ?? "")} onChange={(e) => setVals({ ...vals, [f.path]: e.target.value })} />}
              </div>
            </div>
          ))}
        </div>
      </Panel>
      <div className={sticky ? "sticky bottom-0 mt-4 flex items-center justify-end gap-2 bg-canvas/90 py-3 backdrop-blur" : "mt-3 flex items-center justify-end gap-2"}>
        {dirty && <span className="mr-auto text-[12.5px] text-muted">You have unsaved changes.</span>}
        <Button type="button" disabled={!dirty || save.isPending} onClick={() => setVals(initial)}>Discard</Button>
        <Button type="submit" variant="primary" disabled={!dirty} loading={save.isPending}>Save changes</Button>
      </div>
    </form>
  );
}

