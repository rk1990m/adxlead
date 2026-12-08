"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Check, Circle, ImagePlus, LifeBuoy, Mail, Send, Trash2, X } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { Button, Dialog, Tabs, Textarea, cx } from "@/components/ui";
import { useToast } from "@/components/ui/feedback";

type Step = { id: string; title: string; done: boolean; detail: string; href: string; optional?: boolean };
type Usage = { questions_left: number | null; screenshots_left: number | null };
type Guide = { steps: Step[]; done: number; total: number; next: string | null; usage: Usage };
type Msg = { role: "user" | "assistant"; text: string; page?: string; had_image?: number };

const ACCEPT = [".png", ".jpg", ".jpeg", ".webp"];

/** Anything that must never be in a screenshot: password fields, fields marked data-private, and this panel. */
function keepNode(node: Node) {
  if (!(node instanceof Element)) return true;
  if (node.hasAttribute("data-help-panel") || node.hasAttribute("data-private")) return false;
  if (node instanceof HTMLInputElement && node.type === "password") return false;
  return true;
}

/** Pages that show other people's accounts or emails: no screenshots there. */
const NO_SCREENSHOT = ["/admin", "/support-inbox"];

/** The part of the app the user is looking at, as a PNG. Runs only in the browser, only when the user presses the button. */
async function captureScreen(): Promise<Blob> {
  const { toBlob } = await import("html-to-image");
  const w = window.innerWidth, h = window.innerHeight;
  const blob = await toBlob(document.body, {
    width: w, height: h, pixelRatio: 1, cacheBust: true, filter: keepNode,
    backgroundColor: "#f5f5fa",
    style: { transform: `translate(${-window.scrollX}px, ${-window.scrollY}px)`, transformOrigin: "top left" },
  });
  if (!blob) throw new Error("capture");
  return blob;
}

export function HelpAssistant() {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"guide" | "ask">("guide");
  const panelRef = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    // a dialog opened from the panel (Email support) handles its own Escape first
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.querySelector("[aria-modal=true]")) setOpen(false); };
    document.addEventListener("keydown", onKey);
    setTimeout(() => panelRef.current?.querySelector<HTMLElement>("[role=tab][aria-selected=true]")?.focus(), 10);
    return () => { document.removeEventListener("keydown", onKey); opener.current?.focus(); };
  }, [open]);

  return (
    <>
      <button ref={opener} onClick={() => setOpen(true)} title="Setup guide and help chat"
        className="inline-flex items-center gap-1.5 rounded-full border border-line px-2.5 py-1 text-[12.5px] font-medium text-ink hover:bg-sunken">
        <LifeBuoy className="size-4" aria-hidden /> <span className="hidden sm:inline">Help</span><span className="sr-only sm:hidden">Help</span>
      </button>
      {/* in a portal: the top bar's backdrop blur would otherwise pin this fixed panel inside the bar */}
      {open && typeof document !== "undefined" && createPortal(
        <div ref={panelRef} data-help-panel role="dialog" aria-label="Help"
          className="fixed inset-y-0 right-0 z-50 flex w-full flex-col border-l border-line bg-surface sm:w-[400px]">
          <div className="flex h-14 shrink-0 items-center justify-between border-b border-line px-4">
            <h2 className="text-[15px] font-semibold">Help</h2>
            <button onClick={() => setOpen(false)} aria-label="Close help" className="rounded p-1 text-muted hover:bg-sunken hover:text-ink"><X className="size-4" /></button>
          </div>
          <div className="shrink-0 px-4 pt-2">
            <Tabs tabs={[{ id: "guide", label: "Setup guide" }, { id: "ask", label: "Ask the assistant" }]} value={tab}
              onChange={(t) => setTab(t as "guide" | "ask")} />
          </div>
          <div className="min-h-0 flex-1">
            {tab === "guide" ? <GuideTab onAsk={() => setTab("ask")} onNavigate={() => setOpen(false)} /> : <AskTab />}
          </div>
        </div>,
        document.body)}
    </>
  );
}

function GuideTab({ onAsk, onNavigate }: { onAsk: () => void; onNavigate: () => void }) {
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["help-guide"], queryFn: () => api.get<Guide>("/help/guide") });
  if (isLoading) return <p className="p-4 text-sm text-muted" aria-busy="true">Loading your setup…</p>;
  if (error || !data) return (
    <div className="p-4 text-sm"><p className="text-danger">Couldn&apos;t load your setup.</p>
      <Button size="sm" className="mt-2" onClick={() => refetch()}>Try again</Button></div>
  );
  const needed = data.steps.filter((s) => !s.optional);
  const extra = data.steps.filter((s) => s.optional);
  const allDone = data.done === data.total;
  return (
    <div className="h-full overflow-y-auto px-4 py-4">
      <p className="text-sm text-ink">{allDone ? "You're set up. AdxLead is finding and emailing leads for you." : `${data.done} of ${data.total} steps done.`}</p>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-sunken" aria-hidden>
        <div className="h-full bg-pine" style={{ width: `${Math.round((data.done / Math.max(1, data.total)) * 100)}%` }} />
      </div>
      <ol className="mt-4 space-y-1">
        {needed.map((s) => <StepRow key={s.id} s={s} current={s.id === data.next} onNavigate={onNavigate} />)}
      </ol>
      <h3 className="mt-6 text-[13px] font-semibold text-muted">When you&apos;re ready</h3>
      <ul className="mt-1 space-y-1">
        {extra.map((s) => <StepRow key={s.id} s={s} current={false} onNavigate={onNavigate} />)}
      </ul>
      <div className="mt-6 rounded-[var(--radius-control)] border border-line px-3 py-3 text-[13.5px] text-muted">
        Stuck on a step? The assistant can look at your screen and tell you what to do next.
        <div className="mt-2"><Button size="sm" onClick={onAsk}>Ask the assistant</Button></div>
      </div>
    </div>
  );
}

function StepRow({ s, current, onNavigate }: { s: Step; current: boolean; onNavigate: () => void }) {
  return (
    <li className={cx("flex gap-3 rounded-[var(--radius-control)] px-2 py-2", current && "bg-sunken")}>
      {s.done
        ? <Check className="mt-0.5 size-4 shrink-0 text-pine" aria-label="Done" />
        : <Circle className="mt-0.5 size-4 shrink-0 text-faint" aria-label="Not done" />}
      <div className="min-w-0 flex-1">
        <p className={cx("text-sm", s.done ? "text-muted" : "font-medium text-ink")}>{s.title}</p>
        {!s.done && <p className="mt-0.5 text-[13px] leading-snug text-muted">{s.detail}</p>}
        {!s.done && (
          <Link href={s.href} onClick={onNavigate} className="mt-1 inline-block text-[13px] font-medium text-lav-ink hover:underline">
            {current ? "Do this now" : "Open"}
          </Link>
        )}
      </div>
    </li>
  );
}

function AskTab() {
  const path = usePathname();
  const qc = useQueryClient();
  const toast = useToast();
  const [text, setText] = useState("");
  const [shot, setShot] = useState<{ blob: Blob; url: string; name: string } | null>(null);
  const [capturing, setCapturing] = useState(false);
  const [supportOpen, setSupportOpen] = useState(false);
  const [note, setNote] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const chat = useQuery({ queryKey: ["help-chat"], queryFn: () => api.get<{ messages: Msg[]; usage: Usage }>("/help/chat") });
  const msgs = chat.data?.messages ?? [];
  const usage = chat.data?.usage;
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [msgs.length]);
  useEffect(() => () => { if (shot) URL.revokeObjectURL(shot.url); }, [shot]);

  const setImage = (blob: Blob, name: string) => {
    if (!["image/png", "image/jpeg", "image/webp"].includes(blob.type)) { toast.error("Use a PNG, JPG or WebP image."); return; }
    if (blob.size > 6 * 1024 * 1024) { toast.error("That image is over 6 MB. Take a smaller screenshot."); return; }
    setShot({ blob, url: URL.createObjectURL(blob), name });
  };

  const ask = useMutation({
    mutationFn: () => {
      const fd = new FormData();
      fd.append("question", text.trim());
      fd.append("page", path);
      if (shot) fd.append("screenshot", shot.blob, shot.name);
      return api.upload<{ answer: string; usage: Usage }>("/help/ask", fd);
    },
    onMutate: () => {
      const q = text.trim() || "(screenshot)";
      qc.setQueryData(["help-chat"], (old: { messages: Msg[]; usage: Usage } | undefined) =>
        ({ usage: old?.usage ?? { questions_left: null, screenshots_left: null }, messages: [...(old?.messages ?? []), { role: "user", text: q, had_image: shot ? 1 : 0 }] }));
    },
    onSuccess: () => { setText(""); setShot(null); },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "The assistant can't answer right now."),
    onSettled: () => qc.invalidateQueries({ queryKey: ["help-chat"] }),
  });

  const clear = useMutation({
    mutationFn: () => api.post("/help/clear", {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["help-chat"] }),
  });

  const escalate = useMutation({
    mutationFn: () => api.post<{ ok: boolean; email: string }>("/help/escalate", { note: note.trim() }),
    onSuccess: (r) => { setSupportOpen(false); setNote(""); toast.success(r.email ? `Sent. Our team will answer at ${r.email}.` : "Sent to our support team."); },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Couldn't send it. Try again."),
  });

  const takeShot = async () => {
    setCapturing(true);
    try { setImage(await captureScreen(), "screen.png"); }
    catch { toast.error("Couldn't capture this screen. Attach a screenshot instead."); }
    finally { setCapturing(false); }
  };

  const onPaste = (e: React.ClipboardEvent) => {
    const item = Array.from(e.clipboardData.items).find((i) => i.type.startsWith("image/"));
    const f = item?.getAsFile();
    if (f) { e.preventDefault(); setImage(f, f.name || "pasted.png"); }
  };

  const canSend = (text.trim().length > 0 || !!shot) && !ask.isPending;
  const noShots = usage?.screenshots_left === 0;
  const blocked = NO_SCREENSHOT.some((p) => path === p || path.startsWith(p + "/"));

  return (
    <div className="flex h-full flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4" aria-live="polite">
        {chat.isLoading && <p className="text-sm text-muted">Loading…</p>}
        {chat.error && <p className="text-sm text-danger">Couldn&apos;t load the chat.</p>}
        {!chat.isLoading && msgs.length === 0 && (
          <div className="text-[13.5px] leading-relaxed text-muted">
            <p>Ask anything about using AdxLead, for example:</p>
            <ul className="mt-2 space-y-1">
              {["How do I connect my Gmail or Zoho mailbox?", "Why are my emails not going out?", "How do I find leads for dentists in Pune?"].map((q) => (
                <li key={q}><button className="text-left text-lav-ink hover:underline" onClick={() => setText(q)}>{q}</button></li>
              ))}
            </ul>
            <p className="mt-3">Press <span className="font-medium text-ink">Show my screen</span> and the assistant will look at the page you&apos;re on. What&apos;s on the page, including lead details, goes to the AI service to answer you. Passwords, keys and secret links are left out, and the picture isn&apos;t saved.</p>
          </div>
        )}
        <div className="space-y-3">
          {msgs.map((m, i) => (
            <div key={i} className={cx("max-w-[90%] whitespace-pre-wrap rounded-[var(--radius-control)] px-3 py-2 text-[13.5px] leading-relaxed",
              m.role === "user" ? "ml-auto bg-post text-white" : "bg-sunken text-ink")}>
              {m.text}
              {m.had_image ? <span className="mt-1 block text-[12px] opacity-75">Screenshot attached</span> : null}
            </div>
          ))}
          {ask.isPending && <div className="w-fit rounded-[var(--radius-control)] bg-sunken px-3 py-2 text-[13.5px] text-muted" aria-busy="true">Looking…</div>}
        </div>
        <div ref={endRef} />
      </div>

      <div className="shrink-0 border-t border-line px-4 py-3">
        {shot && (
          <div className="mb-2 flex items-center gap-2">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={shot.url} alt="Screenshot to send" className="h-14 w-24 rounded border border-line object-cover object-top" />
            <span className="text-[12px] text-muted">Sent to the AI service to answer you. It isn&apos;t saved.</span>
            <button onClick={() => setShot(null)} aria-label="Remove screenshot" className="ml-auto rounded p-1 text-muted hover:bg-sunken"><X className="size-4" /></button>
          </div>
        )}
        <Textarea rows={2} value={text} maxLength={1500} placeholder="Type your question… (you can paste a screenshot)"
          aria-label="Your question" onPaste={onPaste} className="resize-none py-2"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && canSend) { e.preventDefault(); ask.mutate(); } }} />
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          {!blocked && <Button size="sm" variant="ghost" icon={<Camera className="size-3.5" />} loading={capturing} disabled={noShots || !!shot}
            onClick={takeShot} title={noShots ? "No screenshot checks left today" : undefined}>Show my screen</Button>}
          <Button size="sm" variant="ghost" icon={<ImagePlus className="size-3.5" />} disabled={noShots || !!shot}
            onClick={() => fileRef.current?.click()} aria-label="Attach a screenshot">Attach</Button>
          <input ref={fileRef} type="file" accept={ACCEPT.join(",")} className="hidden"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) setImage(f, f.name); }} />
          <Button size="sm" variant="primary" className="ml-auto" icon={<Send className="size-3.5" />} disabled={!canSend}
            loading={ask.isPending} onClick={() => ask.mutate()}>Send</Button>
        </div>
        <div className="mt-2 flex items-center gap-3 text-[12px] text-muted">
          <button className="inline-flex items-center gap-1 hover:text-ink" onClick={() => setSupportOpen(true)}><Mail className="size-3.5" /> Email support</button>
          {msgs.length > 0 && <button className="inline-flex items-center gap-1 hover:text-ink" onClick={() => clear.mutate()}><Trash2 className="size-3.5" /> Clear chat</button>}
          {usage?.questions_left != null && <span className="ml-auto num">{usage.questions_left} questions left today</span>}
        </div>
      </div>

      <Dialog open={supportOpen} onClose={() => setSupportOpen(false)} title="Send this chat to our team"
        footer={<>
          <Button onClick={() => setSupportOpen(false)}>Cancel</Button>
          <Button variant="primary" loading={escalate.isPending} onClick={() => escalate.mutate()}>Send to support</Button>
        </>}>
        <p className="text-[13.5px] text-muted">We&apos;ll send your recent questions and answers (not screenshots) to the AdxLead team. They reply by email.</p>
        <Textarea rows={3} className="mt-3" value={note} maxLength={1500} placeholder="Anything else we should know? (optional)"
          aria-label="Note for support" onChange={(e) => setNote(e.target.value)} />
        <p className="mt-2 text-[12px] text-muted">Never paste passwords or API keys here.</p>
      </Dialog>
    </div>
  );
}
