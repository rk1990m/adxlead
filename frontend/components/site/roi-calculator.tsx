"use client";
import { useId, useState } from "react";

/** Sales ROI calculator: runs in the browser only, nothing is sent or saved.
 *  Every input is the visitor's own number; the defaults are example figures, labelled as such. */
type Field = { key: string; label: string; hint?: string; min: number; max: number; step: number; prefix?: string; suffix?: string };

const INBOUND: Field[] = [
  { key: "inLeads", label: "Inbound leads a month", hint: "Form fills and email inquiries", min: 0, max: 100000, step: 1 },
  { key: "fastClose", label: "Close rate when you answer quickly", suffix: "%", min: 0, max: 100, step: 0.5 },
  { key: "slowClose", label: "Close rate when you answer late", suffix: "%", min: 0, max: 100, step: 0.5 },
  { key: "lateShare", label: "Share of leads you answer late today", suffix: "%", min: 0, max: 100, step: 1 },
];
const OUTBOUND: Field[] = [
  { key: "outLeads", label: "New outbound leads emailed a month", min: 0, max: 100000, step: 10 },
  { key: "replyRate", label: "Reply rate", suffix: "%", min: 0, max: 100, step: 0.5 },
  { key: "replyClose", label: "Replies that become clients", suffix: "%", min: 0, max: 100, step: 0.5 },
];
const SHARED: Field[] = [
  { key: "deal", label: "Average first-year value of a client", prefix: "$", min: 0, max: 10000000, step: 50 },
  { key: "cost", label: "Monthly cost of your sales tools", prefix: "$", min: 0, max: 1000000, step: 1 },
];

const EXAMPLE: Record<string, number> = { inLeads: 20, fastClose: 15, slowClose: 10, lateShare: 30, outLeads: 300, replyRate: 2, replyClose: 10, deal: 2000, cost: 149 };

const money = (n: number) => `$${Math.round(n).toLocaleString("en-US")}`;

function Input({ f, value, onChange }: { f: Field; value: number; onChange: (v: number) => void }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="block text-[15px] font-medium">{f.label}</label>
      {f.hint && <p className="text-[13px] text-muted">{f.hint}</p>}
      <div className="mt-1.5 flex min-h-12 items-center rounded-lg border border-line-strong bg-white px-3 focus-within:border-ink">
        {f.prefix && <span className="text-muted">{f.prefix}</span>}
        <input id={id} type="number" inputMode="decimal" min={f.min} max={f.max} step={f.step} value={Number.isFinite(value) ? value : ""}
          onChange={(e) => onChange(Math.min(f.max, Math.max(f.min, Number(e.target.value) || 0)))}
          className="w-full bg-transparent px-1 py-2.5 text-[16px] outline-none" />
        {f.suffix && <span className="text-muted">{f.suffix}</span>}
      </div>
    </div>
  );
}

export function RoiCalculator() {
  const [v, setV] = useState<Record<string, number>>(EXAMPLE);
  const set = (k: string) => (n: number) => setV((o) => ({ ...o, [k]: n }));
  const lost = v.inLeads * 12 * (v.lateShare / 100) * Math.max(0, v.fastClose - v.slowClose) / 100 * v.deal;
  const outClients = v.outLeads * 12 * (v.replyRate / 100) * (v.replyClose / 100);
  const outValue = outClients * v.deal;
  const yearCost = v.cost * 12;
  const roi = yearCost > 0 ? (lost + outValue - yearCost) / yearCost : null;

  return (
    <div className="grid gap-8 lg:grid-cols-[1.3fr_1fr]">
      <form className="space-y-8" onSubmit={(e) => e.preventDefault()} aria-label="Sales ROI calculator">
        <fieldset className="space-y-4">
          <legend className="mb-2 text-[18px] font-semibold">Inbound leads</legend>
          {INBOUND.map((f) => <Input key={f.key} f={f} value={v[f.key]} onChange={set(f.key)} />)}
        </fieldset>
        <fieldset className="space-y-4">
          <legend className="mb-2 text-[18px] font-semibold">Outbound pipeline</legend>
          {OUTBOUND.map((f) => <Input key={f.key} f={f} value={v[f.key]} onChange={set(f.key)} />)}
        </fieldset>
        <fieldset className="space-y-4">
          <legend className="mb-2 text-[18px] font-semibold">Your numbers</legend>
          {SHARED.map((f) => <Input key={f.key} f={f} value={v[f.key]} onChange={set(f.key)} />)}
        </fieldset>
        <button type="button" onClick={() => setV(EXAMPLE)} className="min-h-12 rounded-lg border border-line-strong bg-white px-4 text-[15px] font-medium hover:border-ink">Reset to example numbers</button>
      </form>
      <div className="lg:sticky lg:top-24 lg:self-start">
        <div className="rounded-lg border border-line bg-white p-6" aria-live="polite">
          <h2 className="text-[1.3rem]">Your estimate for a year</h2>
          <dl className="mt-5 space-y-4">
            <div className="border-t border-line pt-3">
              <dt className="text-[14px] text-muted">Inbound revenue lost to slow replies</dt>
              <dd className="text-[2rem] font-semibold leading-tight">{money(lost)}</dd>
            </div>
            <div className="border-t border-line pt-3">
              <dt className="text-[14px] text-muted">Outbound pipeline value ({outClients.toFixed(1)} clients)</dt>
              <dd className="text-[2rem] font-semibold leading-tight">{money(outValue)}</dd>
            </div>
            <div className="border-t border-line pt-3">
              <dt className="text-[14px] text-muted">Tool cost for a year</dt>
              <dd className="text-[1.4rem] font-semibold">{money(yearCost)}</dd>
            </div>
            <div className="border-t border-line pt-3">
              <dt className="text-[14px] text-muted">Return on the tool cost</dt>
              <dd className="text-[1.4rem] font-semibold text-paid">{roi == null ? "–" : `${roi.toFixed(1)}x`}</dd>
            </div>
          </dl>
          <p className="mt-5 text-[13px] text-muted">The starting numbers are an example, not a promise of results. Put in your own figures; nothing you type leaves this page.</p>
        </div>
      </div>
    </div>
  );
}
