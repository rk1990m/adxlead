// Formatting + the plain-language names users see for internal values.

export const money = (n: number | null | undefined, digits = 0) =>
  n == null ? "–" : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: digits, minimumFractionDigits: digits }).format(n);

export const number = (n: number | null | undefined) => (n == null ? "–" : new Intl.NumberFormat("en-US").format(n));

export const pct = (a: number, b: number) => (b > 0 ? `${Math.round((a / b) * 100)}%` : "–");

function parse(ts: string) {
  return new Date(/[zZ]|[+-]\d\d:\d\d$/.test(ts) ? ts : ts + "Z");
}

export function ago(ts: string | null | undefined) {
  if (!ts) return "–";
  const s = (Date.now() - parse(ts).getTime()) / 1000;
  const future = s < 0;
  const a = Math.abs(s);
  const v = a < 60 ? "just now" : a < 3600 ? `${Math.round(a / 60)} min` : a < 86400 ? `${Math.round(a / 3600)} h` : `${Math.round(a / 86400)} d`;
  if (v === "just now") return v;
  return future ? `in ${v}` : `${v} ago`;
}

export function dateTime(ts: string | null | undefined) {
  if (!ts) return "–";
  return parse(ts).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function shortDate(ts: string | null | undefined) {
  if (!ts) return "–";
  return parse(ts).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export const STATUS_LABEL: Record<string, string> = {
  new: "New", audited: "Audited", ready: "Qualified", in_sequence: "In sequence", replied: "Replied",
  interested: "Interested", meeting_booked: "Meeting booked", proposal_sent: "Proposal sent", won: "Won",
  nurture: "Check back later", lost: "Lost", disqualified: "Not a fit", bounced: "Bounced", unsubscribed: "Unsubscribed",
  skipped: "Skipped",
};

export const SOURCE_LABEL: Record<string, string> = {
  maps: "Google Maps", job_boards: "Job boards", hiring: "Hiring developers", funding: "Funding news",
  agency_reviews: "Agency reviews", manual: "Added by hand", import: "CSV import",
};

export const CATEGORY_LABEL: Record<string, string> = {
  interested: "Interested", question: "Question", not_now: "Later", not_interested: "Not interested",
  unsubscribe: "Unsubscribe", out_of_office: "Out of office", other: "Other",
};

export const KIND_LABEL: Record<string, string> = {
  first: "Email 1", followup: "Follow-up", nurture: "Check-in", reply: "Reply", proposal: "Proposal",
  welcome: "Welcome", renewal: "Payment reminder", inbound: "Their reply", booking: "Call booking",
};

export function messageLabel(m: { kind: string; step: number }) {
  if (m.kind === "followup") return m.step === 4 ? "Breakup email" : `Follow-up ${m.step - 1}`;
  return KIND_LABEL[m.kind] || m.kind;
}

const EVENT_LABEL: Record<string, string> = {
  found: "Found", audited: "Website audited", viewed_audit: "Opened the audit report", viewed_proposal: "Opened the proposal",
  proposal_created: "Proposal drafted", login_failed: "Failed login", job_failed: "Background job failed",
  autopilot_paused: "Autopilot paused", autopilot_resumed: "Autopilot resumed", message_approve: "Email approved",
  message_skip: "Email skipped", message_save: "Email edited", message_written: "Reply written",
  call_booked: "Booked a call", call_moved: "Moved the call", call_cancelled: "Call cancelled",
};

export function eventLabel(type: string) {
  if (type.startsWith("status:")) return `Moved to ${STATUS_LABEL[type.slice(7)] || type.slice(7)}`;
  if (type.startsWith("reply:")) return `Replied: ${CATEGORY_LABEL[type.slice(6)] || type.slice(6)}`;
  if (type.startsWith("sent:")) return `Sent ${KIND_LABEL[type.slice(5)] || type.slice(5)}`;
  if (type.startsWith("email_queued:")) return `Email ${type.split(":")[1]} scheduled`;
  return EVENT_LABEL[type] || type.replace(/_/g, " ");
}

export const ISSUE_GROUP: Record<string, string> = {
  no_https: "Security", mixed_content: "Security", old_jquery: "Security",
  not_mobile: "Mobile", flash: "Mobile",
  slow: "Speed", low_pagespeed: "Speed", site_builder: "Speed",
  no_title: "SEO", no_meta_description: "SEO", no_h1: "SEO", images_no_alt: "SEO",
  outdated_copyright: "Content", no_contact_form: "Content", unreachable: "Availability", no_website: "Availability",
};

/** Only http(s) and mailto links go into href; javascript:, data: and junk from scraped data become "#". */
export function safeHref(url: string | null | undefined) {
  const u = (url || "").trim();
  return /^(https?:\/\/|mailto:)/i.test(u) ? u : "#";
}

/** Quick check before uploading; the server's upload vault checks the real content and scans it again. */
export function fileProblem(file: File, types: string[], maxMb: number): string | null {
  const ext = file.name.includes(".") ? file.name.slice(file.name.lastIndexOf(".")).toLowerCase() : "";
  if (!types.includes(ext)) return `Choose ${types.join(" or ")} file. Other file types aren't accepted.`;
  if (file.size === 0) return "The file is empty.";
  if (file.size > maxMb * 1024 * 1024) return `The file must be under ${maxMb} MB.`;
  return null;
}
