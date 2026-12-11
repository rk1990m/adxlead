"use client";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Send } from "lucide-react";
import { api } from "@/lib/api";
import type { Booking } from "@/lib/campaigns";
import { Badge, Button, EmptyState, Panel } from "@/components/ui";
import { FoldPanel } from "@/components/ui/fold";
import { useConfirm, useToast } from "@/components/ui/feedback";

function when(iso: string) {
  return new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

/** Calls booked on the booking page, soonest first. The owner can cancel one (the lead gets an email). */
export function UpcomingCalls() {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const q = useQuery({ queryKey: ["bookings"], queryFn: () => api.get<{ items: Booking[] }>("/bookings"), refetchInterval: 60_000 });
  const cancel = useMutation({
    mutationFn: (id: number) => api.post(`/bookings/${id}/cancel`, { confirm: true }),
    onSuccess: () => { toast.success("Call cancelled. The lead got an email with a link to pick another time."); qc.invalidateQueries({ queryKey: ["bookings"] }); },
    onError: toast.error,
  });
  const items = q.data?.items || [];
  if (q.isLoading || (!items.length && !q.error)) return null;       // nothing booked: keep Today quiet
  return (
    <Panel title={`Upcoming calls (${items.length})`} pad={false} className="self-start">
      {q.error ? <EmptyState title="Couldn't load calls" /> : <ul className="divide-y divide-line">{items.map((b) => (
        <li key={b.id} className="flex items-start justify-between gap-3 px-4 py-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-[13px] font-medium"><CalendarClock className="size-4 shrink-0 text-pine" aria-hidden />{when(b.start_at)}</div>
            <Link href={`/leads/view?id=${b.lead_id}`} className="block truncate text-[13px] hover:text-pine">{b.contact_name ? `${b.contact_name}, ` : ""}{b.company}</Link>
            {b.campaign && <Badge>{b.campaign}</Badge>}
            {b.note && <p className="mt-1 whitespace-pre-line text-[12.5px] text-muted">{b.note}</p>}
          </div>
          <Button size="sm" variant="ghost" className="text-danger" loading={cancel.isPending && cancel.variables === b.id}
            onClick={async () => { if (await confirm({ title: `Cancel the call with ${b.company}?`, body: "They get an email saying the call is cancelled, with a link to pick another time.", confirm: "Cancel call", danger: true })) cancel.mutate(b.id); }}>Cancel</Button>
        </li>))}</ul>}
    </Panel>
  );
}

type TelegramState = { available: boolean; connected: boolean; name: string; since: string | null };

/** Connect the account's Telegram to the AdxLead bot for booking notifications. */
export function TelegramCard() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["telegram"], queryFn: () => api.get<TelegramState>("/telegram") });
  const set = (s: TelegramState) => qc.setQueryData(["telegram"], s);
  const link = useMutation({
    mutationFn: () => api.post<{ url: string }>("/telegram/link"),
    onSuccess: (r) => { window.open(r.url, "_blank", "noopener,noreferrer"); toast.success("Press Start in Telegram, then come back and press Check."); },
    onError: toast.error,
  });
  const check = useMutation({
    mutationFn: () => api.post<TelegramState>("/telegram/check"),
    onSuccess: (s) => { set(s); if (s.connected) toast.success("Telegram connected."); else toast.error(new Error("Not connected yet. Press Start in the bot, then Check again.")); },
    onError: toast.error,
  });
  const off = useMutation({ mutationFn: () => api.del<TelegramState>("/telegram"), onSuccess: (s) => { set(s); toast.success("Telegram disconnected."); }, onError: toast.error });
  const s = q.data;
  return (
    <FoldPanel id="settings:telegram" title="Telegram notifications" badge={s?.connected ? <Badge tone="bg-pine-tint text-pine">Connected</Badge> : undefined}
      guide={{ what: "Get booking news on your phone: a new call, a reminder 1 hour before, and changes. Nothing else is sent.",
        steps: ["Press Connect Telegram. It opens our bot in Telegram.", "Press Start in the bot.", "Come back here and press Check."],
        note: "Optional. The connect link works for 30 minutes. Without Telegram, the same news comes by email." }}>
      {!s ? null : !s.available ? <p className="text-[13px] text-muted">Not available yet.</p>
        : s.connected ? (
          <div className="flex flex-wrap items-center gap-3">
            <Badge tone="bg-pine-tint text-pine">Connected{ s.name ? `: ${s.name}` : ""}</Badge>
            <Button size="sm" variant="ghost" loading={off.isPending} onClick={() => off.mutate()}>Disconnect</Button>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="primary" icon={<Send className="size-4" />} loading={link.isPending} onClick={() => link.mutate()}>Connect Telegram</Button>
            <Button size="sm" loading={check.isPending} onClick={() => check.mutate()}>Check</Button>
            <span className="text-[12.5px] text-muted">Opens our bot; press Start there. The link works for 30 minutes.</span>
          </div>
        )}
    </FoldPanel>
  );
}
