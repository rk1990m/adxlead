"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button, EmptyState, ErrorState, SkeletonRows } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

type Suggestion = { id: string; text: string; change: Record<string, unknown> };

/** Ideas for the campaign's Sales Plan from its own results (insights.plan_suggestions). Applying one changes the
 *  saved plan and sends it back for approval; nothing changes on its own. */
export function SalesPlanSuggestions({ campaignId }: { campaignId: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const q = useQuery({
    queryKey: ["sales-plan-suggestions", campaignId],
    queryFn: () => api.get<{ items: Suggestion[] }>(`/campaigns/${campaignId}/sales-plan/suggestions`),
  });
  const apply = useMutation({
    mutationFn: (id: string) => api.post<{ plan: unknown }>(`/campaigns/${campaignId}/sales-plan/suggestions/${encodeURIComponent(id)}/apply`, { confirm: true }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sales-plan", campaignId] });
      qc.invalidateQueries({ queryKey: ["sales-plan-suggestions", campaignId] });
      toast.success("Plan changed. Read it and approve it again so the agents use it.");
    },
    onError: toast.error,
  });

  const ask = async (s: Suggestion) => {
    const ok = await confirm({
      title: "Change the Sales Plan?",
      body: <><p>{s.text}</p><p className="mt-2 text-muted">The plan will need your approval again before the agents use it.</p></>,
      confirm: "Apply change",
    });
    if (ok) apply.mutate(s.id);
  };

  return (
    <section aria-labelledby={`plan-suggestions-${campaignId}`} className="rounded-[var(--radius-control)] border border-line bg-surface">
      <div className="border-b border-line px-4 py-3">
        <h3 id={`plan-suggestions-${campaignId}`} className="text-sm font-medium text-ink">What your results suggest</h3>
        <p className="mt-0.5 text-[13px] text-muted">Based on who replied to this campaign. Nothing changes until you apply a suggestion.</p>
      </div>
      {q.isLoading ? (
        <div className="p-4"><SkeletonRows rows={3} /></div>
      ) : q.isError ? (
        <ErrorState error={q.error} retry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title="Not enough results yet to suggest changes"
          body="Suggestions appear once at least two buyer types or markets have each had 20 or more leads emailed, or when people from a place outside your plan answer with interest." />
      ) : (
        <ul className="divide-y divide-line">
          {q.data.items.map((s) => (
            <li key={s.id} className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-start sm:justify-between">
              <p className="max-w-[72ch] text-[13px] text-ink">{s.text}</p>
              <Button size="sm" variant="secondary" className="shrink-0" loading={apply.isPending && apply.variables === s.id}
                disabled={apply.isPending && apply.variables !== s.id} onClick={() => ask(s)}>Apply</Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
