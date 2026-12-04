"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2 } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/components/providers";
import { Button, Field, Input, Select, Skeleton, Textarea, cx } from "@/components/ui";

type Plan = { id: string; name: string; price_usd: number; for: string; features: string[]; featured: boolean };

export function NavActions() {
  const { me } = useAuth();
  if (me?.authenticated) {
    return <Link href="/overview" className="inline-flex h-9 items-center rounded-[var(--radius-control)] bg-ink px-3.5 text-[14px] font-medium text-white hover:bg-ink/85">Open the app</Link>;
  }
  return (
    <div className="flex items-center gap-1 sm:gap-2">
      <Link href="/login" className="inline-flex h-9 items-center rounded-[var(--radius-control)] px-3 text-[14px] font-medium text-ink hover:bg-sunken">Log in</Link>
      <a href="#early-access" className="inline-flex h-9 items-center rounded-[var(--radius-control)] bg-pine px-3.5 text-[14px] font-medium text-white hover:bg-pine-deep">
        <span className="sm:hidden">Get access</span><span className="hidden sm:inline">Request early access</span>
      </a>
    </div>
  );
}

function choosePlan(id: string) {
  window.dispatchEvent(new CustomEvent("adx:plan", { detail: id }));
  document.getElementById("early-access")?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}

export function Pricing() {
  const { data, isLoading, error } = useQuery({ queryKey: ["public-plans"], queryFn: () => api.get<{ plans: Plan[] }>("/public/plans"), staleTime: 300_000 });
  if (error) return <p className="text-[15px] text-muted">Prices couldn&apos;t load. Reload the page, or request early access below and we&apos;ll send them.</p>;
  if (isLoading || !data) return <div className="grid gap-px overflow-hidden rounded-[14px] border border-line bg-line md:grid-cols-3">{[0, 1, 2].map((n) => <div key={n} className="bg-surface p-6"><Skeleton className="h-40" /></div>)}</div>;
  return (
    <div className="grid gap-px overflow-hidden rounded-[14px] border border-line bg-line md:grid-cols-3">
      {data.plans.map((p) => (
        <div key={p.id} className={cx("flex flex-col p-6 sm:p-7", p.featured ? "bg-pine-tint/50" : "bg-surface")}>
          <div className="flex items-baseline justify-between gap-2">
            <h3 className="text-[17px] font-semibold">{p.name}</h3>
            {p.featured && <span className="text-[12.5px] font-medium text-pine">Most teams start here</span>}
          </div>
          <p className="mt-4 flex items-baseline gap-1"><span className="num text-[40px] font-semibold leading-none tracking-[-0.03em]">${p.price_usd.toLocaleString("en-US")}</span><span className="text-[14px] text-muted">/month</span></p>
          <p className="mt-3 text-[14.5px] text-muted">{p.for}</p>
          {p.features.length > 0 && <ul className="mt-4 space-y-1.5 text-[14px]">{p.features.map((f) => <li key={f} className="flex gap-2"><CheckCircle2 className="mt-0.5 size-4 shrink-0 text-pine" />{f}</li>)}</ul>}
          <div className="mt-auto pt-6">
            <Button variant={p.featured ? "primary" : "secondary"} className="w-full" onClick={() => choosePlan(p.id)}>Request {p.name}</Button>
          </div>
        </div>
      ))}
    </div>
  );
}

export function EarlyAccessForm() {
  const plans = useQuery({ queryKey: ["public-plans"], queryFn: () => api.get<{ plans: Plan[] }>("/public/plans"), staleTime: 300_000 });
  const [f, setF] = useState({ name: "", email: "", company: "", website: "", sells: "", plan: "", company_url: "" });
  const [touched, setTouched] = useState(false);
  useEffect(() => {
    const onPlan = (e: Event) => setF((x) => ({ ...x, plan: String((e as CustomEvent).detail) }));
    window.addEventListener("adx:plan", onPlan);
    return () => window.removeEventListener("adx:plan", onPlan);
  }, []);
  const emailOk = /^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$/.test(f.email.trim());
  const send = useMutation({ mutationFn: () => api.post("/public/waitlist", f) });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  if (send.isSuccess) {
    return (
      <div className="rounded-[14px] border border-line bg-surface p-7" role="status">
        <CheckCircle2 className="size-6 text-pine" />
        <h3 className="mt-3 text-[19px] font-semibold">Request received</h3>
        <p className="mt-1.5 max-w-md text-[15px] text-muted">We&apos;ll email {f.email.trim()} when your access is ready. Nothing else gets sent to that address.</p>
      </div>
    );
  }
  return (
    <form noValidate onSubmit={(e) => { e.preventDefault(); setTouched(true); if (emailOk) send.mutate(); }}
      className="space-y-4 rounded-[14px] border border-line bg-surface p-5 sm:p-7">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Your name" htmlFor="wl-name"><Input id="wl-name" autoComplete="name" value={f.name} onChange={set("name")} /></Field>
        <Field label="Work email" htmlFor="wl-email" error={touched && !emailOk ? "Enter an email like you@company.com." : undefined}>
          <Input id="wl-email" type="email" autoComplete="email" required value={f.email} onChange={set("email")} onBlur={() => f.email && setTouched(true)} aria-invalid={touched && !emailOk} />
        </Field>
        <Field label="Company" htmlFor="wl-company"><Input id="wl-company" autoComplete="organization" value={f.company} onChange={set("company")} /></Field>
        <Field label="Website" htmlFor="wl-site" hint="Optional"><Input id="wl-site" inputMode="url" placeholder="yourcompany.com" value={f.website} onChange={set("website")} /></Field>
      </div>
      <Field label="What do you sell, and to whom?" htmlFor="wl-sells" hint="One line is enough, for example: websites for dental clinics in Texas.">
        <Textarea id="wl-sells" value={f.sells} onChange={set("sells")} className="min-h-20" />
      </Field>
      <Field label="Plan you're interested in" htmlFor="wl-plan">
        <Select id="wl-plan" value={f.plan} onChange={set("plan")}>
          <option value="">Not sure yet</option>
          {plans.data?.plans.map((p) => <option key={p.id} value={p.id}>{p.name} (${p.price_usd}/month)</option>)}
        </Select>
      </Field>
      {/* honeypot: hidden from people and screen readers */}
      <div aria-hidden className="absolute -left-[9999px] h-0 w-0 overflow-hidden"><label>Company URL<input tabIndex={-1} autoComplete="off" value={f.company_url} onChange={set("company_url")} /></label></div>
      {send.isError && <p className="rounded-[var(--radius-control)] bg-danger-tint px-3 py-2 text-[13.5px] text-danger">{(send.error as Error).message || "The request didn't go through. Try again in a minute."}</p>}
      <div className="flex flex-col gap-3 pt-1 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-[13px] text-muted">We use your email only to contact you about access.</p>
        <Button type="submit" variant="primary" loading={send.isPending}>Request early access</Button>
      </div>
    </form>
  );
}
