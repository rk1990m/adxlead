"use client";
import { Suspense, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { CampaignsResponse } from "@/lib/campaigns";
import { CampaignForm } from "@/components/campaign-form";
import { ErrorState, SkeletonRows } from "@/components/ui";

function Edit() {
  const id = useSearchParams().get("id");
  const router = useRouter();
  const q = useQuery({ queryKey: ["campaigns"], queryFn: () => api.get<CampaignsResponse>("/campaigns") });
  useEffect(() => { if (!id) router.replace("/campaigns/new"); }, [id, router]);
  if (q.error) return <ErrorState error={q.error} retry={q.refetch} />;
  if (!q.data || !id) return <SkeletonRows rows={10} />;
  const camp = q.data.items.find((c) => String(c.id) === id);
  if (!camp) return <ErrorState error={new Error("This campaign doesn't exist any more.")} />;
  return <CampaignForm key={camp.id} data={q.data} campaign={camp} />;
}

export default function CampaignEditPage() {
  return <Suspense fallback={<SkeletonRows rows={10} />}><Edit /></Suspense>;
}
