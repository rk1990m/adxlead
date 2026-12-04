"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { CampaignsResponse } from "@/lib/campaigns";
import { CampaignForm } from "@/components/campaign-form";
import { ErrorState, SkeletonRows } from "@/components/ui";

export default function NewCampaignPage() {
  const q = useQuery({ queryKey: ["campaigns"], queryFn: () => api.get<CampaignsResponse>("/campaigns"), staleTime: 30_000 });
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  if (!q.data) return <SkeletonRows rows={10} />;
  return <CampaignForm data={q.data} />;
}
