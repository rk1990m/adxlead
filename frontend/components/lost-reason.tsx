"use client";
import { useState } from "react";
import { Button, Dialog, Select } from "@/components/ui";

export const LOST_REASONS: [string, string][] = [["price", "Price"], ["timing", "Timing"], ["competitor", "Chose a competitor"],
  ["no_budget", "No budget"], ["not_fit", "Not a fit"], ["not_interested", "Not interested"], ["other", "Other"]];

/** Asks why a deal was lost (for the Win/Loss report) before moving a lead to Lost. */
export function LostReasonDialog({ company, open, onClose, onPick, busy }: { company: string; open: boolean; onClose: () => void;
  onPick: (reason: string) => void; busy?: boolean }) {
  const [reason, setReason] = useState("timing");
  return (
    <Dialog open={open} onClose={onClose} title={`Why was ${company} lost?`}
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={() => onPick(reason)}>Mark lost</Button></>}>
      <p className="mb-3 text-[13px] text-muted">Scheduled emails to this lead stop. The reason goes into your Win/Loss report.</p>
      <Select aria-label="Reason" value={reason} onChange={(e) => setReason(e.target.value)}>
        {LOST_REASONS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
      </Select>
    </Dialog>
  );
}
