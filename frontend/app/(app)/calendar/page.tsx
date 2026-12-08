"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Copy } from "lucide-react";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { Badge, Button, Dialog, ErrorState, Field, Input, PageHeader, Panel, SkeletonRows, Tabs, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";

type Ev = { id: number; kind: "booking" | "call" | "off" | "busy"; start: string; end: string; title: string;
  lead_id?: number; who?: string | null; campaign?: string | null; note?: string | null };
type Status = { feed_url: string | null; busy: { connected: boolean; checked_at: string | null; error: string | null; count: number } };
type CalData = Status & { events: Ev[] };

const DAY = 86_400_000;
const HOURS = { from: 7, to: 21 };          // the week grid shows 07:00 to 21:00 local time; earlier/later events stick to the edge
const ROW = 44;                              // px per hour
const KIND: Record<Ev["kind"], { label: string; cls: string }> = {
  booking: { label: "Booked call", cls: "border-pine bg-pine-tint text-pine-deep" },
  call: { label: "Call you added", cls: "border-sky bg-sky-tint text-sky" },
  off: { label: "Time off", cls: "border-line-strong bg-sunken text-muted" },
  busy: { label: "Busy in your calendar", cls: "border-line bg-surface text-faint border-dashed" },
};

const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const startOfWeek = (d: Date) => addDays(startOfDay(d), -((d.getDay() + 6) % 7));        // Monday
const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString();
const fmt = (d: Date, o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat(undefined, o).format(d);
const hm = (d: Date) => fmt(d, { hour: "2-digit", minute: "2-digit" });
const ymd = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export default function CalendarPage() {
  const [view, setView] = useState<"week" | "month">("week");
  const [anchor, setAnchor] = useState(() => startOfDay(new Date()));
  const [open, setOpen] = useState<Ev | null>(null);
  const [adding, setAdding] = useState<"call" | "off" | null>(null);

  const range = useMemo(() => {
    if (view === "week") { const a = startOfWeek(anchor); return { from: a, to: addDays(a, 7) }; }
    const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1);
    const a = startOfWeek(first);
    return { from: a, to: addDays(a, 42) };
  }, [view, anchor]);

  const q = useQuery({
    queryKey: ["calendar", range.from.toISOString(), range.to.toISOString()],
    queryFn: () => api.get<CalData>(`/calendar?from=${encodeURIComponent(range.from.toISOString())}&to=${encodeURIComponent(range.to.toISOString())}`),
    refetchInterval: 60_000,
  });

  const step = (n: number) => setAnchor((a) => view === "week" ? addDays(a, 7 * n) : new Date(a.getFullYear(), a.getMonth() + n, 1));
  const title = view === "week"
    ? `${fmt(range.from, { day: "numeric", month: "short" })} to ${fmt(addDays(range.to, -1), { day: "numeric", month: "short", year: "numeric" })}`
    : fmt(anchor, { month: "long", year: "numeric" });

  return (
    <>
      <PageHeader title="Calendar" description="Calls leads booked, calls you added and time off. The booking page only offers times that are free here."
        actions={<div className="flex gap-2">
          <Button variant="ghost" onClick={() => setAdding("off")}>Block time</Button>
          <Button variant="primary" onClick={() => setAdding("call")}>Add a call</Button>
        </div>} />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-1">
              <Button size="sm" variant="ghost" aria-label="Previous" icon={<ChevronLeft className="size-4" />} onClick={() => step(-1)} />
              <Button size="sm" variant="ghost" onClick={() => setAnchor(startOfDay(new Date()))}>Today</Button>
              <Button size="sm" variant="ghost" aria-label="Next" icon={<ChevronRight className="size-4" />} onClick={() => step(1)} />
              <h2 className="ml-2 text-[15px] font-semibold">{title}</h2>
            </div>
            <Tabs tabs={[{ id: "week", label: "Week" }, { id: "month", label: "Month" }]} value={view} onChange={(v) => setView(v as "week" | "month")} />
          </div>
          {q.error ? <ErrorState error={q.error} retry={() => q.refetch()} /> : q.isLoading ? <SkeletonRows rows={8} /> : (
            view === "week" ? <Week from={range.from} events={q.data!.events} onOpen={setOpen} />
              : <Month from={range.from} month={anchor.getMonth()} events={q.data!.events} onOpen={setOpen}
                  onDay={(d) => { setAnchor(d); setView("week"); }} />
          )}
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[12.5px] text-muted">
            {(Object.keys(KIND) as Ev["kind"][]).map((k) => <li key={k} className="flex items-center gap-1.5"><span className={cx("inline-block size-3 rounded-sm border", KIND[k].cls)} />{KIND[k].label}</li>)}
          </ul>
        </div>
        <div className="space-y-6">{q.data && <Connect status={q.data} />}</div>
      </div>
      {open && <EventDialog ev={open} onClose={() => setOpen(null)} />}
      {adding && <AddDialog kind={adding} day={anchor} onClose={() => setAdding(null)} />}
    </>
  );
}

function Week({ from, events, onOpen }: { from: Date; events: Ev[]; onOpen: (e: Ev) => void }) {
  const days = Array.from({ length: 7 }, (_, i) => addDays(from, i));
  const hours = Array.from({ length: HOURS.to - HOURS.from }, (_, i) => HOURS.from + i);
  const height = hours.length * ROW;
  const today = new Date();
  return (
    <Panel pad={false}>
      <div className="overflow-x-auto">
        <div className="grid min-w-[760px] grid-cols-[52px_repeat(7,minmax(0,1fr))]">
          <div className="border-b border-line" />
          {days.map((d) => (
            <div key={d.toISOString()} className={cx("border-b border-l border-line px-2 py-2 text-[12.5px]", sameDay(d, today) && "text-pine")}>
              <span className="font-medium">{fmt(d, { weekday: "short" })}</span> {fmt(d, { day: "numeric" })}
            </div>
          ))}
          <div className="relative" style={{ height }}>
            {hours.map((h, i) => <div key={h} className="absolute right-2 text-[11.5px] text-faint" style={{ top: i * ROW - 7 }}>{i ? `${String(h).padStart(2, "0")}:00` : ""}</div>)}
          </div>
          {days.map((d) => {
            const dayStart = d.getTime() + HOURS.from * 3_600_000, dayEnd = d.getTime() + HOURS.to * 3_600_000;
            const mine = events.filter((e) => new Date(e.end).getTime() > d.getTime() && new Date(e.start).getTime() < d.getTime() + DAY);
            return (
              <div key={d.toISOString()} className="relative border-l border-line" style={{ height }}>
                {hours.map((h, i) => <div key={h} className="absolute inset-x-0 border-t border-line/70" style={{ top: i * ROW }} />)}
                {mine.map((e) => {
                  const s = Math.max(new Date(e.start).getTime(), dayStart), en = Math.min(new Date(e.end).getTime(), dayEnd);
                  const top = Math.max(0, ((s - dayStart) / 3_600_000) * ROW);
                  const h = Math.max(18, ((en - s) / 3_600_000) * ROW);
                  if (en <= dayStart || s >= dayEnd) return null;
                  return (
                    <button key={`${e.kind}-${e.id}`} type="button" onClick={() => onOpen(e)}
                      className={cx("absolute inset-x-1 overflow-hidden rounded-[6px] border px-1.5 py-0.5 text-left text-[11.5px] leading-tight hover:brightness-95", KIND[e.kind].cls)}
                      style={{ top, height: Math.min(h, height - top) }}>
                      <span className="block truncate font-medium">{e.title}</span>
                      <span className="block truncate">{hm(new Date(e.start))}</span>
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>
      </div>
    </Panel>
  );
}

function Month({ from, month, events, onOpen, onDay }: { from: Date; month: number; events: Ev[]; onOpen: (e: Ev) => void; onDay: (d: Date) => void }) {
  const days = Array.from({ length: 42 }, (_, i) => addDays(from, i));
  const today = new Date();
  return (
    <Panel pad={false}>
      <div className="grid grid-cols-7 border-b border-line text-[12px] text-muted">
        {days.slice(0, 7).map((d) => <div key={d.toISOString()} className="px-2 py-1.5">{fmt(d, { weekday: "short" })}</div>)}
      </div>
      <div className="grid grid-cols-7">
        {days.map((d) => {
          const mine = events.filter((e) => e.kind !== "busy" && new Date(e.end).getTime() > d.getTime() && new Date(e.start).getTime() < d.getTime() + DAY);
          const busy = events.some((e) => e.kind === "busy" && new Date(e.end).getTime() > d.getTime() && new Date(e.start).getTime() < d.getTime() + DAY);
          return (
            <div key={d.toISOString()} className={cx("min-h-24 border-b border-l border-line p-1.5 text-[12px]", d.getMonth() !== month && "bg-canvas text-faint")}>
              <button type="button" onClick={() => onDay(d)} className={cx("mb-1 rounded px-1 font-medium hover:bg-sunken", sameDay(d, today) && "text-pine")}
                aria-label={`Show the week of ${fmt(d, { day: "numeric", month: "long" })}`}>{d.getDate()}</button>
              <div className="space-y-0.5">
                {mine.slice(0, 3).map((e) => (
                  <button key={`${e.kind}-${e.id}`} type="button" onClick={() => onOpen(e)}
                    className={cx("block w-full truncate rounded-[4px] border px-1 text-left text-[11.5px]", KIND[e.kind].cls)}>
                    {hm(new Date(e.start))} {e.title}
                  </button>
                ))}
                {mine.length > 3 && <span className="block text-[11.5px] text-muted">{mine.length - 3} more</span>}
                {busy && <span className="block text-[11.5px] text-faint">Busy in your calendar</span>}
              </div>
            </div>
          );
        })}
      </div>
    </Panel>
  );
}

function EventDialog({ ev, onClose }: { ev: Ev; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const done = (msg: string) => { toast.success(msg); qc.invalidateQueries({ queryKey: ["calendar"] }); qc.invalidateQueries({ queryKey: ["bookings"] }); onClose(); };
  const cancel = useMutation({ mutationFn: () => api.post(`/bookings/${ev.id}/cancel`, { confirm: true }), onSuccess: () => done("Call cancelled. The lead got an email with a link to pick another time."), onError: toast.error });
  const remove = useMutation({ mutationFn: () => api.del(`/calendar/blocks/${ev.id}`), onSuccess: () => done(ev.kind === "off" ? "Time off removed." : "Call removed."), onError: toast.error });
  const s = new Date(ev.start), e = new Date(ev.end);
  return (
    <Dialog open onClose={onClose} title={ev.kind === "busy" ? "Busy in your calendar" : ev.title}
      footer={<>
        <Button variant="ghost" onClick={onClose}>Close</Button>
        {ev.kind === "booking" && <Button variant="danger" loading={cancel.isPending}
          onClick={async () => { if (await confirm({ title: `Cancel the call with ${ev.title}?`, body: "They get an email saying the call is cancelled, with a link to pick another time.", confirm: "Cancel call", danger: true })) cancel.mutate(); }}>Cancel call</Button>}
        {(ev.kind === "call" || ev.kind === "off") && <Button variant="danger" loading={remove.isPending} onClick={() => remove.mutate()}>{ev.kind === "off" ? "Remove time off" : "Remove call"}</Button>}
      </>}>
      <div className="space-y-2 text-[13.5px]">
        <p>{fmt(s, { weekday: "long", day: "numeric", month: "long" })}, {hm(s)} to {sameDay(s, e) ? hm(e) : `${fmt(e, { day: "numeric", month: "short" })} ${hm(e)}`}</p>
        <Badge>{KIND[ev.kind].label}</Badge>
        {ev.kind === "booking" && <>
          {ev.who && <p>With {ev.who}{ev.campaign ? `, from ${ev.campaign}` : ""}</p>}
          {ev.note && <p className="whitespace-pre-line text-muted">{ev.note}</p>}
          {ev.lead_id && <Link href={`/leads/view?id=${ev.lead_id}`} className="font-medium text-pine underline underline-offset-2">Open the lead</Link>}
        </>}
        {ev.kind === "busy" && <p className="text-muted">From your own calendar. Only the time is read, never what the event is. Leads can&apos;t book this time.</p>}
      </div>
    </Dialog>
  );
}

function AddDialog({ kind, day, onClose }: { kind: "call" | "off"; day: Date; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const first = sameDay(day, new Date()) || day < new Date() ? new Date() : day;
  const [f, setF] = useState({ date: ymd(first), to_date: ymd(first), from: kind === "off" ? "09:00" : "11:00", to: kind === "off" ? "18:00" : "11:30", title: "" });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF((x) => ({ ...x, [k]: e.target.value }));
  const add = useMutation({
    mutationFn: () => api.post("/calendar/blocks", { kind, title: f.title,
      start: new Date(`${f.date}T${f.from}`).toISOString(), end: new Date(`${kind === "off" ? f.to_date : f.date}T${f.to}`).toISOString() }),
    onSuccess: () => { toast.success(kind === "off" ? "Time off added. Leads can't book it." : "Call added."); qc.invalidateQueries({ queryKey: ["calendar"] }); onClose(); },
    onError: toast.error,
  });
  return (
    <Dialog open onClose={onClose} title={kind === "off" ? "Block time" : "Add a call"}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={add.isPending} onClick={() => add.mutate()}>{kind === "off" ? "Block time" : "Add call"}</Button></>}>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
        <div className="sm:col-span-2"><Field label={kind === "off" ? "What it is (only you see this)" : "Who the call is with"} htmlFor="b-title">
          <Input id="b-title" value={f.title} onChange={set("title")} maxLength={120} placeholder={kind === "off" ? "e.g. Holiday" : "e.g. Priya, Acme Dental"} />
        </Field></div>
        <Field label={kind === "off" ? "From date" : "Date"} htmlFor="b-date"><Input id="b-date" type="date" value={f.date} onChange={set("date")} /></Field>
        <Field label="From" htmlFor="b-from"><Input id="b-from" type="time" value={f.from} onChange={set("from")} /></Field>
        {kind === "off" && <Field label="Until date" htmlFor="b-to-date"><Input id="b-to-date" type="date" value={f.to_date} onChange={set("to_date")} /></Field>}
        <Field label="Until" htmlFor="b-to"><Input id="b-to" type="time" value={f.to} onChange={set("to")} /></Field>
        <p className="text-[12.5px] text-muted sm:col-span-2">Times are in this device&apos;s time zone. Leads can&apos;t book anything in this time.</p>
      </form>
    </Dialog>
  );
}

function Connect({ status }: { status: Status }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [url, setUrl] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["calendar"] });
  const feed = useMutation({ mutationFn: () => api.post<Status>("/calendar/feed"), onSuccess: () => { toast.success("Calendar address ready. Copy it into Google Calendar."); refresh(); }, onError: toast.error });
  const stop = useMutation({ mutationFn: () => api.del<Status>("/calendar/feed"), onSuccess: () => { toast.success("That address no longer works."); refresh(); }, onError: toast.error });
  const busy = useMutation({ mutationFn: () => api.post<Status & { found: number }>("/calendar/busy", { url }),
    onSuccess: (r) => { toast.success(`Connected. ${r.found} busy time${r.found === 1 ? "" : "s"} found in the next 90 days.`); setUrl(""); refresh(); }, onError: toast.error });
  const check = useMutation({ mutationFn: () => api.post<Status>("/calendar/busy/check"), onSuccess: refresh, onError: toast.error });
  const drop = useMutation({ mutationFn: () => api.del<Status>("/calendar/busy"), onSuccess: () => { toast.success("Disconnected."); refresh(); }, onError: toast.error });
  const copy = async (text: string) => { try { await navigator.clipboard.writeText(text); toast.success("Copied."); } catch { toast.error(new Error("Couldn't copy. Select the address and copy it.")); } };

  return (
    <>
      <Panel title="Show these calls in Google Calendar">
        <div className="space-y-3 text-[13px]">
          <p className="text-muted">A private address you add once in Google Calendar (Other calendars, plus, From URL). Booked calls, calls you add and time off then show there. Google checks it every few hours.</p>
          {status.feed_url ? <>
            <div className="flex gap-2">
              <Input data-private="" readOnly value={status.feed_url} aria-label="Private calendar address" onFocus={(e) => e.currentTarget.select()} className="text-[12.5px]" />
              <Button size="sm" variant="ghost" aria-label="Copy address" icon={<Copy className="size-4" />} onClick={() => copy(status.feed_url!)} />
            </div>
            <p className="text-[12.5px] text-muted">Anyone with this address can see your calls. Keep it private.</p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="ghost" loading={feed.isPending}
                onClick={async () => { if (await confirm({ title: "Make a new address?", body: "The current address stops working. You will need to add the new one in Google Calendar.", confirm: "Make new address" })) feed.mutate(); }}>New address</Button>
              <Button size="sm" variant="ghost" className="text-danger" loading={stop.isPending}
                onClick={async () => { if (await confirm({ title: "Stop this address?", body: "Google Calendar stops showing your calls.", confirm: "Stop address", danger: true })) stop.mutate(); }}>Stop</Button>
            </div>
          </> : <Button size="sm" variant="primary" loading={feed.isPending} onClick={() => feed.mutate()}>Get my calendar address</Button>}
        </div>
      </Panel>

      <Panel title="Don't offer times I'm busy">
        <div className="space-y-3 text-[13px]">
          <p className="text-muted">Paste your calendar&apos;s secret address and the booking page skips every busy time in it. In Google Calendar: Settings, your calendar, Integrate calendar, &quot;Secret address in iCal format&quot;. Outlook and Apple calendars have one too. Only the times are read, never what the events are.</p>
          {status.busy.connected ? <>
            <p>Connected. {status.busy.count} busy time{status.busy.count === 1 ? "" : "s"} in the next 90 days{status.busy.checked_at ? `, checked ${ago(status.busy.checked_at)}` : ""}. Checked again every 15 minutes.</p>
            {status.busy.error && <p role="alert" className="rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-amber">{status.busy.error}</p>}
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="ghost" loading={check.isPending} onClick={() => check.mutate()}>Check now</Button>
              <Button size="sm" variant="ghost" className="text-danger" loading={drop.isPending} onClick={() => drop.mutate()}>Disconnect</Button>
            </div>
          </> : (
            <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); busy.mutate(); }}>
              <Field label="Secret calendar address" htmlFor="busy-url">
                <Input data-private="" id="busy-url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://calendar.google.com/calendar/ical/.../basic.ics" autoComplete="off" />
              </Field>
              <Button size="sm" variant="primary" type="submit" loading={busy.isPending} disabled={!url.trim()}>Connect calendar</Button>
            </form>
          )}
        </div>
      </Panel>
    </>
  );
}
