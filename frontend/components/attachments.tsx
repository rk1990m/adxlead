"use client";
import { Paperclip, ShieldAlert } from "lucide-react";

export type Attachment = { name: string; type: string; size: number; risk: "ok" | "unchecked" | "dangerous" | "virus"; reason: string };

function size(n: number) {
  return n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : n >= 1024 ? `${Math.round(n / 1024)} KB` : `${n} B`;
}

/** Attachments of an incoming email, as a list only. AdxLead never stores, opens or offers them for download. */
export function Attachments({ json }: { json?: string | null }) {
  let list: Attachment[] = [];
  try { list = json ? JSON.parse(json) : []; } catch { list = []; }
  if (!list.length) return null;
  const bad = list.some((a) => a.risk === "virus" || a.risk === "dangerous");
  return (
    <div className="mt-2 space-y-1 border-t border-line pt-2 text-[12.5px]">
      {list.map((a, i) => {
        const danger = a.risk === "virus" || a.risk === "dangerous";
        return (
          <div key={i} className={danger ? "flex items-start gap-1.5 text-danger" : "flex items-start gap-1.5 text-muted"}>
            {danger ? <ShieldAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden /> : <Paperclip className="mt-0.5 size-3.5 shrink-0" aria-hidden />}
            <span className="min-w-0 break-all">
              <b className="font-medium">{a.name}</b> · {size(a.size)}
              {a.risk === "virus" ? ` · Virus found: ${a.reason}` : danger ? ` · Risky: ${a.reason}` : a.risk === "unchecked" ? ` · Not checked: ${a.reason}` : ""}
            </span>
          </div>
        );
      })}
      <p className="text-muted">
        {bad ? "Don't open this attachment in your mail app. Delete the email there if you don't know the sender."
             : "AdxLead doesn't open or keep attachments. Open them only if you trust the sender."}
      </p>
    </div>
  );
}
