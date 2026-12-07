"use client";
import { CampaignFilter } from "@/components/campaign-select";
import { useCampaignFilter } from "@/lib/hooks";
import Link from "next/link";
import { useState } from "react";
import { LostReasonDialog } from "@/components/lost-reason";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DndContext, DragOverlay, KeyboardSensor, PointerSensor, useDraggable, useDroppable, useSensor, useSensors } from "@dnd-kit/core";
import type { DragEndEvent } from "@dnd-kit/core";
import { CalendarClock, Eye, GripVertical } from "lucide-react";
import { api, BILLING_STATE } from "@/lib/api";
import { useDebounced } from "@/lib/hooks";
import { ago, dateTime, money, SOURCE_LABEL } from "@/lib/format";
import { Badge, ErrorState, Input, PageHeader, ScorePill, Select, SkeletonRows, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

type Card = { id: number; company: string; contact_name: string | null; email: string | null; status: string; score: number | null; source: string;
  updated_at: string; audit_views: number; stage: string; deal_value: number | null; next_followup: string | null; billing_state?: string | null };
type Column = { id: string; label: string; droppable: boolean; items: Card[] };

export default function PipelinePage() {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [q, setQ] = useState("");
  const [source, setSource] = useState("");
  const [active, setActive] = useState<Card | null>(null);
  const [losing, setLosing] = useState<Card | null>(null);
  const [mobileStage, setMobileStage] = useState("interested");
  const dq = useDebounced(q);
  const [campaign] = useCampaignFilter();
  const key = ["pipeline", dq, campaign];
  const { data, isLoading, error, refetch } = useQuery({ queryKey: key, queryFn: () => api.get<{ columns: Column[] }>(`/pipeline?q=${encodeURIComponent(dq)}&campaign=${campaign}`), refetchInterval: 60_000 });
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }), useSensor(KeyboardSensor));

  const move = useMutation({
    mutationFn: (v: { lead_id: number; stage: string; lost_reason?: string }) => api.post("/pipeline/move", v),
    onMutate: async (v) => {
      await qc.cancelQueries({ queryKey: key });
      const prev = qc.getQueryData<{ columns: Column[] }>(key);
      if (prev) {
        const card = prev.columns.flatMap((c) => c.items).find((c) => c.id === v.lead_id);
        qc.setQueryData(key, { columns: prev.columns.map((c) => ({
          ...c, items: c.id === v.stage && card ? [{ ...card, stage: v.stage }, ...c.items.filter((x) => x.id !== v.lead_id)] : c.items.filter((x) => x.id !== v.lead_id),
        })) });
      }
      return { prev };
    },
    onError: (e, _v, ctx) => { if (ctx?.prev) qc.setQueryData(key, ctx.prev); toast.error(e); },
    onSuccess: () => { toast.success("Moved."); qc.invalidateQueries({ queryKey: ["leads"] }); qc.invalidateQueries({ queryKey: ["overview"] }); },
    onSettled: () => qc.invalidateQueries({ queryKey: ["pipeline"] }),
  });

  async function drop(card: Card, stage: string, cols: Column[]) {
    if (card.stage === stage) return;
    const col = cols.find((c) => c.id === stage);
    if (!col?.droppable) {
      toast.error(stage === "proposal_pending" || stage === "proposal_sent" ? "Create the proposal from the lead page to move it here." : `Leads move to “${col?.label}” automatically.`);
      return;
    }
    if (stage === "qualified" && !(await confirm({ title: `Mark ${card.company} as qualified?`, body: "Email 1 will be scheduled on the next run.", confirm: "Mark qualified" }))) return;
    if (stage === "won" && !(await confirm({ title: `Mark ${card.company} as won?`, body: "Scheduled emails to this lead stop.", confirm: "Mark won" }))) return;
    if (stage === "lost") { setLosing(card); return; }
    move.mutate({ lead_id: card.id, stage });
  }

  const onDragEnd = (e: DragEndEvent) => {
    setActive(null);
    const card = e.active.data.current as Card | undefined;
    if (card && e.over && data) drop(card, String(e.over.id), data.columns);
  };

  const cols = (data?.columns || []).map((c) => ({ ...c, items: source ? c.items.filter((i) => i.source === source) : c.items }));
  const mobileCol = cols.find((c) => c.id === mobileStage);

  return (
    <>
      <LostReasonDialog company={losing?.company || ""} open={!!losing} onClose={() => setLosing(null)} busy={move.isPending}
        onPick={(r) => { if (losing) move.mutate({ lead_id: losing.id, stage: "lost", lost_reason: r }, { onSuccess: () => setLosing(null) }); }} />
      <PageHeader title="Sales Pipeline" description="Drag a lead to another stage to update it. Stages the agent manages itself (like Contacted) can't be dropped into."
        actions={<div className="flex w-full flex-wrap gap-2 sm:w-auto">
          <CampaignFilter />
          <div className="min-w-0 flex-1 sm:w-48 sm:flex-none"><Input aria-label="Search pipeline" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <div className="shrink-0"><Select aria-label="Source" value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="">All sources</option>{Object.entries(SOURCE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select></div>
        </div>} />
      {error ? <ErrorState error={error} retry={refetch} /> : isLoading ? <SkeletonRows rows={10} /> : (
        <>
          {/* mobile: one stage at a time */}
          <div className="space-y-3 md:hidden">
            <Select aria-label="Stage" value={mobileStage} onChange={(e) => setMobileStage(e.target.value)}>
              {cols.map((c) => <option key={c.id} value={c.id}>{c.label} ({c.items.length})</option>)}
            </Select>
            {mobileCol?.items.length ? mobileCol.items.map((card) => (
              <div key={card.id} className="rounded-[var(--radius-panel)] border border-line bg-surface p-3">
                <CardBody card={card} />
                <Select aria-label={`Move ${card.company}`} className="mt-2 h-8 text-[13px]" value="" onChange={(e) => e.target.value && drop(card, e.target.value, cols)}>
                  <option value="">Move to…</option>{cols.filter((c) => c.droppable && c.id !== card.stage).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
                </Select>
              </div>
            )) : <p className="py-8 text-center text-[13px] text-muted">No leads in this stage.</p>}
          </div>
          {/* desktop board */}
          <DndContext sensors={sensors} onDragStart={(e) => setActive(e.active.data.current as Card)} onDragEnd={onDragEnd} onDragCancel={() => setActive(null)}>
            <div className="hidden gap-3 overflow-x-auto pb-4 md:flex" style={{ minHeight: 520 }}>
              {cols.map((c) => <BoardColumn key={c.id} col={c} dragging={!!active} />)}
            </div>
            <DragOverlay>{active ? <div className="w-[248px] rotate-1 rounded-[var(--radius-control)] border border-pine bg-surface p-3 shadow-[0_12px_32px_-12px_rgba(20,23,28,.35)]"><CardBody card={active} /></div> : null}</DragOverlay>
          </DndContext>
        </>
      )}
    </>
  );
}

function BoardColumn({ col, dragging }: { col: Column; dragging: boolean }) {
  const { setNodeRef, isOver } = useDroppable({ id: col.id });
  const total = col.items.reduce((s, i) => s + (i.deal_value || 0), 0);
  return (
    <section ref={setNodeRef} aria-label={col.label}
      className={cx("flex w-[264px] shrink-0 flex-col rounded-[var(--radius-panel)] border transition-colors",
        isOver && col.droppable ? "border-pine bg-pine-tint/50" : dragging && !col.droppable ? "border-line bg-sunken/70 opacity-60" : "border-line bg-sunken/50")}>
      <header className="flex items-center justify-between px-3 py-2.5">
        <h2 className="text-[12.5px] font-semibold">{col.label} <span className="num font-normal text-muted">{col.items.length}</span></h2>
        {total > 0 && <span className="num text-[12px] text-muted">{money(total)}</span>}
      </header>
      <div className="flex-1 space-y-2 overflow-y-auto px-2 pb-2" style={{ maxHeight: 640 }}>
        {col.items.map((card) => <DraggableCard key={card.id} card={card} />)}
        {!col.items.length && <p className="px-2 py-6 text-center text-[12px] text-faint">{col.droppable ? "Drop leads here" : "Empty"}</p>}
      </div>
    </section>
  );
}

function DraggableCard({ card }: { card: Card }) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: card.id, data: card });
  return (
    <div ref={setNodeRef} {...attributes} {...listeners} aria-roledescription="Draggable lead"
      className={cx("group cursor-grab rounded-[var(--radius-control)] border border-line bg-surface p-3 hover:border-line-strong active:cursor-grabbing", isDragging && "opacity-30")}>
      <CardBody card={card} />
    </div>
  );
}

function CardBody({ card }: { card: Card }) {
  return (
    <>
      <div className="flex items-start justify-between gap-2">
        <Link href={`/leads/view?id=${card.id}`} onPointerDown={(e) => e.stopPropagation()} className="min-w-0 truncate text-[13.5px] font-medium hover:text-pine">{card.company}</Link>
        <GripVertical className="size-3.5 shrink-0 text-faint opacity-0 group-hover:opacity-100" aria-hidden />
      </div>
      <div className="truncate text-[12px] text-muted">{card.contact_name || card.email || "–"}</div>
      {card.billing_state && card.billing_state !== "active" && BILLING_STATE[card.billing_state] &&
        <div className="mt-1.5"><Badge tone={BILLING_STATE[card.billing_state].tone}>{BILLING_STATE[card.billing_state].label}</Badge></div>}
      <div className="mt-2 flex items-center justify-between gap-2">
        <ScorePill score={card.score} />
        {card.deal_value != null && <span className="num text-[12.5px] font-medium">{money(card.deal_value)}</span>}
      </div>
      <div className="mt-1.5 flex items-center gap-3 text-[11.5px] text-muted">
        <span>{ago(card.updated_at)}</span>
        {card.audit_views > 0 && <span className="flex items-center gap-0.5" title="Opened the audit report"><Eye className="size-3" />{card.audit_views}</span>}
        {card.next_followup && <span className="flex items-center gap-0.5" title="Next email"><CalendarClock className="size-3" />{dateTime(card.next_followup)}</span>}
      </div>
    </>
  );
}
