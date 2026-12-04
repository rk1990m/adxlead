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
