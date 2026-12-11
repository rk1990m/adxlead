"use client";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import type { Job, Meta } from "./api";

export function useMeta() {
  return useQuery({ queryKey: ["meta"], queryFn: () => api.get<Meta>("/meta"), staleTime: 5 * 60_000 });
}

/** Polls a background job until it finishes, then refreshes the given query keys. */
export function useJob(jobId: string | null, refresh: string[][] = []) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api.get<Job>(`/jobs/${jobId}`),
    enabled: !!jobId,
    refetchInterval: (query) => (query.state.data?.status === "running" || !query.state.data ? 1500 : false),
  });
  const status = q.data?.status;
  useEffect(() => {
    if (status && status !== "running") refresh.forEach((k) => qc.invalidateQueries({ queryKey: k }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status]);
  return q.data;
}

export function useDebounced<T>(value: T, ms = 250) {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}


const CAMPAIGN_KEY = "adx:campaign";

/** The campaign filter shared by Leads, Pipeline, Inbox, Emails and Reports ("" = all campaigns). */
export function useCampaignFilter(): [string, (v: string) => void, Meta["campaigns"]] {
  const { data } = useMeta();
  const [v, setV] = useState("");
  useEffect(() => {
    try { setV(localStorage.getItem(CAMPAIGN_KEY) || ""); } catch { /* storage blocked */ }
    const on = (e: Event) => setV((e as CustomEvent).detail);
    window.addEventListener(CAMPAIGN_KEY, on);
    return () => window.removeEventListener(CAMPAIGN_KEY, on);
  }, []);
  const list = data?.campaigns || [];
  const valid = !v || list.some((c) => String(c.id) === v) ? v : "";
  const set = (n: string) => {
    try { localStorage.setItem(CAMPAIGN_KEY, n); } catch { /* storage blocked */ }
    window.dispatchEvent(new CustomEvent(CAMPAIGN_KEY, { detail: n }));
  };
  return [list.length > 1 ? valid : "", set, list];
}

/** Open/closed state of a section that this browser remembers (localStorage "adx:open:<key>").
 *  Starts at `fallback` until the browser's saved choice is read, so the static page renders the same on the server. */
export function useRememberedOpen(key: string, fallback: boolean): [boolean, (open: boolean) => void] {
  const [open, setOpen] = useState(fallback);
  useEffect(() => {
    try {
      const v = localStorage.getItem(`adx:open:${key}`);
      if (v === "1" || v === "0") setOpen(v === "1");
    } catch { /* storage blocked: the default stays */ }
  }, [key]);
  const set = (v: boolean) => {
    setOpen(v);
    try { localStorage.setItem(`adx:open:${key}`, v ? "1" : "0"); } catch { /* storage blocked: lasts this page only */ }
  };
  return [open, set];
}
