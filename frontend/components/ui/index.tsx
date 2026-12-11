"use client";
import { forwardRef, useEffect, useId, useRef, useState } from "react";
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";
import { Eye, EyeOff, Loader2, X } from "lucide-react";
import { STATUS_LABEL } from "@/lib/format";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

// ------------------------------------------------------------------ Button
type Variant = "primary" | "secondary" | "ghost" | "danger";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-post text-white hover:bg-post-deep border border-post",
  secondary: "bg-surface text-ink border border-line-strong hover:bg-sunken",
  ghost: "bg-transparent text-ink border border-transparent hover:bg-sunken",
  danger: "bg-surface text-danger border border-line-strong hover:bg-danger-tint",
};

export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant; size?: "sm" | "md"; loading?: boolean; icon?: ReactNode;
}>(function Button({ variant = "secondary", size = "md", loading, icon, className, children, disabled, ...rest }, ref) {
  return (
    <button ref={ref} disabled={disabled || loading}
      className={cx("inline-flex items-center justify-center gap-1.5 rounded-[var(--radius-control)] font-medium whitespace-nowrap transition-colors disabled:opacity-50 disabled:cursor-not-allowed",
        size === "sm" ? "h-7 px-2.5 text-[13px]" : "h-9 px-3.5 text-sm", VARIANTS[variant], className)} {...rest}>
      {loading ? <Loader2 className="size-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
});

// ------------------------------------------------------------------ form fields
/** Full width unless the caller passes its own width (w-auto, w-48...): Tailwind can't tell two widths apart by order. */
const width = (c?: string) => (c && /(^|\s)w-/.test(c) ? "" : "w-full");
const fieldBase = "rounded-[var(--radius-control)] border border-line-strong bg-surface px-3 text-sm text-ink placeholder:text-faint focus:border-pine focus:outline-none focus:ring-2 focus:ring-pine/15 disabled:bg-sunken";

export function Field({ label, hint, error, children, htmlFor }: { label?: string; hint?: string; error?: string; children: ReactNode; htmlFor?: string }) {
  return (
    <div className="space-y-1.5">
      {label && <label htmlFor={htmlFor} className="block text-[13px] font-medium text-ink">{label}</label>}
      {children}
      {error ? <p className="text-[12px] text-danger" role="alert">{error}</p> : hint ? <p className="text-[12px] text-muted">{hint}</p> : null}
    </div>
  );
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...p }, ref) {
  return <input ref={ref} className={cx(fieldBase, width(className), "h-9", className)} {...p} />;
});

export function PasswordInput(p: InputHTMLAttributes<HTMLInputElement>) {
  const [show, setShow] = useState(false);
  return (
    <div className="relative">
      <Input {...p} type={show ? "text" : "password"} className="pr-10" data-private="" />
      <button type="button" onClick={() => setShow(!show)} aria-label={show ? "Hide password" : "Show password"}
        className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-muted hover:text-ink">
        {show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
      </button>
    </div>
  );
}

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(function Textarea({ className, ...p }, ref) {
  return <textarea ref={ref} className={cx(fieldBase, width(className), "min-h-24 py-2 leading-relaxed", className)} {...p} />;
});

export function Select({ className, children, ...p }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={cx(fieldBase, width(className), "h-9 pr-8", className)} {...p}>{children}</select>;
}

export function Checkbox({ label, ...p }: InputHTMLAttributes<HTMLInputElement> & { label?: ReactNode }) {
  const id = useId();
  return (
    <label htmlFor={p.id || id} className="inline-flex cursor-pointer items-center gap-2 text-sm">
      <input id={p.id || id} type="checkbox" className="size-4 rounded border-line-strong accent-[var(--color-pine)]" {...p} />
      {label}
    </label>
  );
}

export function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={cx("relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors disabled:opacity-50", checked ? "bg-pine" : "bg-line-strong")}>
      <span className={cx("inline-block size-4 rounded-full bg-white shadow-sm transition-transform", checked ? "translate-x-[18px]" : "translate-x-0.5")} />
    </button>
  );
}

// ------------------------------------------------------------------ surfaces
/** A bordered box with an optional header. With no children (a collapsed section) only the header shows. */
export function Panel({ title, action, children, className, pad = true }: { title?: ReactNode; action?: ReactNode; children?: ReactNode; className?: string; pad?: boolean }) {
  const body = children !== null && children !== undefined && children !== false;
  return (
    <section className={cx("rounded-[var(--radius-panel)] border border-line bg-surface", className)}>
      {(title || action) && (
        <header className={cx("flex items-center justify-between gap-3 px-4 py-3", body && "border-b border-line")}>
          <h2 className="text-[13px] font-semibold text-ink">{title}</h2>
          {action}
        </header>
      )}
      {body && <div className={pad ? "p-4" : ""}>{children}</div>}
    </section>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-[22px] font-semibold tracking-[-0.015em] text-ink">{title}</h1>
        {description && <p className="mt-1 max-w-[70ch] text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

// ------------------------------------------------------------------ badges
const STATUS_TONE: Record<string, string> = {
  new: "bg-sunken text-muted", audited: "bg-sky-tint text-sky", ready: "bg-sky-tint text-sky",
  in_sequence: "bg-sunken text-ink", replied: "bg-amber-tint text-amber", interested: "bg-pine-tint text-pine",
  meeting_booked: "bg-pine-tint text-pine", proposal_sent: "bg-amber-tint text-amber", won: "bg-pine text-white",
  nurture: "bg-sunken text-muted", lost: "bg-danger-tint text-danger", disqualified: "bg-sunken text-faint",
  bounced: "bg-danger-tint text-danger", unsubscribed: "bg-danger-tint text-danger", skipped: "bg-sunken text-faint",
  escalated: "bg-amber-tint text-amber", draft: "bg-sunken text-muted", approved: "bg-sky-tint text-sky",
  sent: "bg-pine-tint text-pine", paid: "bg-pine text-white", received: "bg-sunken text-ink",
  running: "bg-sky-tint text-sky", done: "bg-pine-tint text-pine", failed: "bg-danger-tint text-danger",
};

export function Badge({ tone, children }: { tone?: string; children: ReactNode }) {
  return <span className={cx("inline-flex items-center rounded px-1.5 py-0.5 text-[12px] font-medium leading-none whitespace-nowrap", tone || "bg-sunken text-muted")}>{children}</span>;
}

export function StatusBadge({ status, label }: { status: string; label?: string }) {
  return <Badge tone={STATUS_TONE[status]}>{label || STATUS_LABEL[status] || status}</Badge>;
}

export function ScorePill({ score }: { score: number | null }) {
  if (score == null) return <span className="text-faint">–</span>;
  const tone = score >= 60 ? "text-pine" : score >= 35 ? "text-amber" : "text-faint";
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="h-1.5 w-10 overflow-hidden rounded-full bg-sunken" aria-hidden>
        <span className={cx("block h-full rounded-full", score >= 60 ? "bg-pine" : score >= 35 ? "bg-amber" : "bg-faint")} style={{ width: `${Math.min(score, 100)}%` }} />
      </span>
      <span className={cx("num text-[13px] font-medium", tone)}>{score}</span>
    </span>
  );
}

// ------------------------------------------------------------------ states
export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("skeleton h-4", className)} aria-hidden />;
}

export function SkeletonRows({ rows = 6 }: { rows?: number }) {
  return (
    <div className="space-y-3 p-4" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => <Skeleton key={i} className={i % 3 === 0 ? "w-2/3" : "w-full"} />)}
    </div>
  );
}

export function EmptyState({ icon, title, body, action }: { icon?: ReactNode; title: string; body?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
      {icon && <div className="mb-3 text-faint">{icon}</div>}
      <p className="text-sm font-medium text-ink">{title}</p>
      {body && <p className="mt-1 max-w-[46ch] text-[13px] text-muted">{body}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const msg = error instanceof Error ? error.message : "Something went wrong.";
  return (
    <div role="alert" className="m-4 flex items-center justify-between gap-3 rounded-[var(--radius-control)] border border-danger/30 bg-danger-tint px-4 py-3 text-sm text-danger">
      <span>{msg}</span>
      {retry && <Button size="sm" variant="secondary" onClick={retry}>Try again</Button>}
    </div>
  );
}

// ------------------------------------------------------------------ tabs
export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: string; count?: number }[]; value: string; onChange: (id: string) => void }) {
  return (
    <div role="tablist" className="-mb-px flex gap-1 overflow-x-auto border-b border-line">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={cx("flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-[13px] font-medium transition-colors",
            value === t.id ? "border-pine text-ink" : "border-transparent text-muted hover:text-ink")}>
          {t.label}
          {t.count != null && t.count > 0 && <span className="num rounded bg-sunken px-1 text-[11px] text-muted">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ dialog
export function Dialog({ open, onClose, title, children, footer, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    setTimeout(() => ref.current?.querySelector<HTMLElement>("input,textarea,select,button:not([data-close])")?.focus(), 10);
    return () => { document.removeEventListener("keydown", onKey); prev?.focus(); };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-ink/30 p-0 sm:items-center sm:p-4" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={ref} role="dialog" aria-modal="true" aria-label={title}
        className={cx("max-h-[92vh] w-full overflow-y-auto rounded-t-[var(--radius-panel)] border border-line bg-surface sm:rounded-[var(--radius-panel)]", wide ? "sm:max-w-3xl" : "sm:max-w-md")}>
        <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <h2 className="text-[15px] font-semibold">{title}</h2>
          <button data-close onClick={onClose} aria-label="Close" className="rounded p-1 text-muted hover:bg-sunken hover:text-ink"><X className="size-4" /></button>
        </div>
        <div className="px-5 py-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ pagination
export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  if (total <= pageSize) return null;
  return (
    <div className="flex items-center justify-between border-t border-line px-4 py-2.5 text-[13px] text-muted">
      <span className="num">{(page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} of {total}</span>
      <div className="flex gap-1.5">
        <Button size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</Button>
        <Button size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</Button>
      </div>
    </div>
  );
}
