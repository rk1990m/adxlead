"use client";
import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { AfterCall, BookingHours, Interest, InterestMode, InterestOptions } from "@/lib/campaigns";
import { Checkbox, Field, Input, Panel, Select, Textarea, cx } from "@/components/ui";
import { Check } from "lucide-react";
import Link from "next/link";

function Choice({ on, onClick, title, body }: { on: boolean; onClick: () => void; title: string; body: string }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={on}
      className={cx("w-full rounded-[var(--radius-control)] border p-3 text-left transition-colors", on ? "border-pine bg-pine-tint/50" : "border-line hover:border-line-strong")}>
      <span className="flex items-center justify-between gap-2 text-[13.5px] font-medium">{title}{on && <Check className="size-4 text-pine" />}</span>
      <span className="mt-0.5 block text-[12.5px] text-muted">{body}</span>
    </button>
  );
}

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const BODY: Record<InterestMode, string> = {
  booking: "They get their own link, pick a free time and get a calendar invite. You get an email and a Telegram message.",
  link: "Calendly, Cal.com or any booking page you already use.",
  ask_time: "The reply asks which day and time suit them. You set up the call.",
  email_only: "No call. The reply answers their questions by email and moves toward a proposal.",
};

export const DEFAULT_HOURS: BookingHours = { duration: 30, weekdays: [0, 1, 2, 3, 4], start: "10:00", end: "18:00",
  tz: typeof Intl !== "undefined" ? Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata" : "Asia/Kolkata",
  buffer: 10, notice_hours: 4, ahead_days: 14, daily_max: 6, meeting_link: "" };

export const DEFAULT_AFTER_CALL: AfterCall = { prep: true, no_show: true, revive: true };

export function emptyInterest(i?: Partial<Interest>): Interest {
  return { mode: i?.mode || "", instructions: i?.instructions || "", booking: { ...DEFAULT_HOURS, ...(i?.booking || {}) },
    after_call: { ...DEFAULT_AFTER_CALL, ...(i?.after_call || {}) }, calendar: i?.calendar === "calendly" ? "calendly" : "adxlead" };
}

/** What the campaign does when someone replies that they're interested. */
export function InterestPanel({ value, onChange, bookingLink, onBookingLink, effective }: {
  value: Interest; onChange: (v: Interest) => void; bookingLink: string; onBookingLink: (v: string) => void; effective?: InterestMode;
}) {
  const opts = useQuery({ queryKey: ["interest-options"], queryFn: () => api.get<InterestOptions>("/interest/options") });
  const zones = useMemo(() => {
    try { return (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.("timeZone") || []; } catch { return []; }
  }, []);
  const mode: InterestMode = value.mode || effective || (bookingLink.startsWith("https://") ? "link" : "ask_time");
  const b = value.booking;
  const setB = (patch: Partial<BookingHours>) => onChange({ ...value, booking: { ...b, ...patch } });
  const allowed = (m: InterestMode) => opts.data?.modes.find((x) => x.id === m)?.allowed !== false;
  const num = (k: keyof BookingHours, lo: number, hi: number) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setB({ [k]: Math.max(lo, Math.min(hi, Number(e.target.value) || lo)) } as Partial<BookingHours>);

  return (
    <Panel title="When someone is interested">
      <div className="grid gap-2 sm:grid-cols-2">
        {(opts.data?.modes || []).map((m) => (
          <div key={m.id} className={cx(!m.allowed && "opacity-60")}>
            <Choice on={mode === m.id} onClick={() => m.allowed && onChange({ ...value, mode: m.id })} title={m.label}
              body={m.allowed ? BODY[m.id] : "Not in the free trial. Choose a plan to use your own booking page."} />
          </div>
        ))}
      </div>

      {mode === "link" && (
        <div className="mt-4"><Field label="Your booking link" htmlFor="c-book" hint="Must start with https://">
          <Input id="c-book" inputMode="url" value={bookingLink} onChange={(e) => onBookingLink(e.target.value)} placeholder="https://cal.com/you/15min" />
        </Field></div>
      )}

      {mode === "booking" && allowed("booking") && (
        <div className="mt-4 space-y-4">
          {opts.data && !opts.data.link_domain && <p className="rounded-[var(--radius-control)] bg-amber-tint px-3 py-2 text-[13px] text-amber">
            The booking page needs your own link address (Settings, Integrations, Website), for example link.yourbusiness.com. Until it is set, interested people are asked for a time by email instead.</p>}
          <div>
            <p className="mb-1.5 text-[13px] font-medium">Days people can book</p>
            <div className="flex flex-wrap gap-3">{DAYS.map((d, i) => (
              <Checkbox key={d} label={d} checked={b.weekdays.includes(i)}
                onChange={(e) => setB({ weekdays: e.target.checked ? [...b.weekdays, i].sort() : b.weekdays.filter((x) => x !== i) })} />
            ))}</div>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="From" htmlFor="bk-start"><Input id="bk-start" type="time" value={b.start} onChange={(e) => setB({ start: e.target.value })} /></Field>
            <Field label="To" htmlFor="bk-end"><Input id="bk-end" type="time" value={b.end} onChange={(e) => setB({ end: e.target.value })} /></Field>
            <Field label="Your time zone" htmlFor="bk-tz">
              {zones.length ? <Select id="bk-tz" value={b.tz} onChange={(e) => setB({ tz: e.target.value })}>
                {zones.map((z) => <option key={z} value={z}>{z}</option>)}</Select>
                : <Input id="bk-tz" value={b.tz} onChange={(e) => setB({ tz: e.target.value })} />}
            </Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Call length" htmlFor="bk-dur"><Select id="bk-dur" value={b.duration} onChange={(e) => setB({ duration: Number(e.target.value) })}>
              {(opts.data?.durations || [15, 30, 45, 60]).map((d) => <option key={d} value={d}>{d} minutes</option>)}</Select></Field>
            <Field label="Gap between calls (min)" htmlFor="bk-buf"><Input id="bk-buf" type="number" min={0} max={60} value={b.buffer} onChange={num("buffer", 0, 60)} /></Field>
            <Field label="Most calls a day" htmlFor="bk-max"><Input id="bk-max" type="number" min={1} max={20} value={b.daily_max} onChange={num("daily_max", 1, 20)} /></Field>
            <Field label="Earliest booking (hours ahead)" htmlFor="bk-not"><Input id="bk-not" type="number" min={0} max={72} value={b.notice_hours} onChange={num("notice_hours", 0, 72)} /></Field>
            <Field label="Bookable days ahead" htmlFor="bk-ahead"><Input id="bk-ahead" type="number" min={1} max={60} value={b.ahead_days} onChange={num("ahead_days", 1, 60)} /></Field>
          </div>
          <Field label="Your call link" htmlFor="bk-link" hint="Your Zoom, Google Meet or Teams room. It goes in the confirmation and the calendar invite.">
            <Input id="bk-link" inputMode="url" value={b.meeting_link} onChange={(e) => setB({ meeting_link: e.target.value })} placeholder="https://meet.google.com/abc-defg-hij" />
          </Field>
          <p className="text-[12.5px] text-muted">The lead gets a reminder 24 hours before the call. You get one 1 hour before, on Telegram if you connect it in Settings, Integrations.</p>
        </div>
      )}

      <div className="mt-4">
        <Field label="How should interested people be answered? (optional)" htmlFor="c-interest"
          hint="In your own words. The AI follows this; replies still pass the safety and quality checks.">
          <Textarea id="c-interest" maxLength={1000} value={value.instructions} onChange={(e) => onChange({ ...value, instructions: e.target.value })}
            placeholder="e.g. Ask about their team size before suggesting a call. Don't mention prices in the first reply." />
        </Field>
      </div>

      <fieldset className="mt-4 space-y-2">
        <legend className="text-[13px] font-medium">After a call or a proposal</legend>
        {([["prep", "Call brief with my 1-hour reminder (who they are, what they said, questions to ask)"],
          ["no_show", "After a booked call, ask me if it happened; if they didn't show, email them a link to pick a new time"],
          ["revive", "Proposal with no reply: one new-angle email on day 14, a closing note on day 30"]] as [keyof AfterCall, string][]).map(([k, label]) => (
          <div key={k}><Checkbox label={label} checked={(value.after_call || DEFAULT_AFTER_CALL)[k]}
            onChange={(e) => onChange({ ...value, after_call: { ...DEFAULT_AFTER_CALL, ...(value.after_call || {}), [k]: e.target.checked } })} /></div>
        ))}
        <p className="text-[12.5px] text-muted">These emails use only your lead&apos;s real data and pass the same safety and quality checks. Off autopilot they wait for your approval.</p>
      </fieldset>

      <CalendarChoice value={value} onChange={onChange} />
    </Panel>
  );
}

type CalendlyState = { connected: boolean; name: string; error: string | null };

/** Where this campaign's calls are booked: the brief, the 1-hour reminder and the no-show follow-up follow it. */
function CalendarChoice({ value, onChange }: { value: Interest; onChange: (v: Interest) => void }) {
  const q = useQuery({ queryKey: ["calendly"], queryFn: () => api.get<CalendlyState>("/calendly") });
  const cal = value.calendar === "calendly" ? "calendly" : "adxlead";
  return (
    <fieldset className="mt-4">
      <legend className="text-[13px] font-medium">Calls are booked on</legend>
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        <Choice on={cal === "adxlead"} onClick={() => onChange({ ...value, calendar: "adxlead" })} title="AdxLead calendar"
          body="The booking page and calls on your Calendar page." />
        <Choice on={cal === "calendly"} onClick={() => onChange({ ...value, calendar: "calendly" })} title="Calendly"
          body="Meetings booked on your Calendly come in every 15 minutes and get the same call brief and no-show follow-up." />
      </div>
      {cal === "calendly" && q.data && !q.data.connected && (
        <p className="mt-2 text-[12.5px] text-muted">Connect Calendly in <Link href="/settings?tab=integrations" className="text-pine underline underline-offset-2">Settings, Integrations</Link> first.</p>)}
      {cal === "calendly" && q.data?.error && <p className="mt-2 text-[12.5px] text-danger">{q.data.error}</p>}
    </fieldset>
  );
}
