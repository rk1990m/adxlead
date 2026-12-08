"use client";
import { useState } from "react";
import { track } from "./track";

/** Copy a block of text (template, generated email) to the clipboard. */
export function CopyButton({ text, label = "Copy email", event }: { text: string; label?: string; event?: Record<string, string> }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button"
      className="min-h-12 rounded-lg border border-line-strong bg-white px-4 text-[15px] font-medium hover:border-ink"
      onClick={() => navigator.clipboard?.writeText(text).then(() => {
        setDone(true); setTimeout(() => setDone(false), 1500);
        if (event) track("template_copied", event);
      })}>
      {done ? "Copied" : label}
    </button>
  );
}
