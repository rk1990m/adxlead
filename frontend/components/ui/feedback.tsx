"use client";
import { createContext, useCallback, useContext, useRef, useState } from "react";
import type { ReactNode } from "react";
import { CheckCircle2, AlertCircle, X } from "lucide-react";
import { Button, Dialog, cx } from "./index";

// ------------------------------------------------------------------ toasts
type Toast = { id: number; kind: "success" | "error"; text: string };
const ToastCtx = createContext<{ success: (t: string) => void; error: (t: unknown) => void }>({ success: () => {}, error: () => {} });

// ------------------------------------------------------------------ confirm dialog
type ConfirmOpts = { title: string; body?: ReactNode; confirm?: string; danger?: boolean };
const ConfirmCtx = createContext<(o: ConfirmOpts) => Promise<boolean>>(async () => false);

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const seq = useRef(0);
  const push = useCallback((kind: Toast["kind"], text: string) => {
    const id = ++seq.current;
    setToasts((t) => [...t.slice(-3), { id, kind, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "error" ? 7000 : 3500);
  }, []);
  const toast = {
    success: (t: string) => push("success", t),
    error: (e: unknown) => push("error", e instanceof Error ? e.message : String(e)),
  };

  const [pending, setPending] = useState<(ConfirmOpts & { resolve: (v: boolean) => void }) | null>(null);
  const confirm = useCallback((o: ConfirmOpts) => new Promise<boolean>((resolve) => setPending({ ...o, resolve })), []);
  const close = (v: boolean) => { pending?.resolve(v); setPending(null); };

  return (
    <ToastCtx.Provider value={toast}>
      <ConfirmCtx.Provider value={confirm}>
        {children}
        <Dialog open={!!pending} onClose={() => close(false)} title={pending?.title || ""}
          footer={<>
            <Button onClick={() => close(false)}>Cancel</Button>
            <Button variant={pending?.danger ? "danger" : "primary"} onClick={() => close(true)}>{pending?.confirm || "Confirm"}</Button>
          </>}>
          <div className="text-sm text-muted">{pending?.body}</div>
        </Dialog>
        <div aria-live="polite" className="pointer-events-none fixed right-4 top-[68px] z-[60] flex w-[min(380px,calc(100vw-2rem))] flex-col gap-2">
          {toasts.map((t) => (
            <div key={t.id} role={t.kind === "error" ? "alert" : "status"}
              className={cx("pointer-events-auto flex items-start gap-2.5 rounded-[var(--radius-control)] border bg-surface px-3.5 py-3 text-sm shadow-[0_6px_24px_-8px_rgba(20,23,28,.25)]",
                t.kind === "error" ? "border-danger/30" : "border-line")}>
              {t.kind === "error" ? <AlertCircle className="mt-0.5 size-4 shrink-0 text-danger" /> : <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-pine" />}
              <span className="flex-1">{t.text}</span>
              <button aria-label="Dismiss" onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} className="text-faint hover:text-ink"><X className="size-3.5" /></button>
            </div>
          ))}
        </div>
      </ConfirmCtx.Provider>
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);
export const useConfirm = () => useContext(ConfirmCtx);
