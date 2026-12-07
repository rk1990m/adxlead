// Thin client for the Flask JSON API (/api/v1). Same origin, session cookie, CSRF header on writes.

let csrfToken: string | null = null;

export class ApiError extends Error {
  status: number;
  code: string;
  data: Record<string, unknown>;
  constructor(status: number, code: string, message: string, data: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.data = data;
  }
}

export function setCsrf(token: string | null) {
  csrfToken = token;
}

const FRIENDLY: Record<number, string> = {
  401: "Your session has ended. Please log in again.",
  403: "Your session expired. Reload the page and try again.",
  404: "That item no longer exists.",
  409: "This was already done or is still running.",
  429: "Too many attempts. Wait a few minutes and try again.",
  500: "The server had a problem. Try again in a minute.",
  502: "A connected service did not answer. Check Settings and try again.",
};

async function request<T>(method: string, path: string, body?: unknown, isForm = false): Promise<T> {
  const headers: Record<string, string> = {};
  if (method !== "GET") {
    if (!csrfToken) await ensureCsrf();
    headers["X-CSRF-Token"] = csrfToken || "";
  }
  let payload: BodyInit | undefined;
  if (isForm) payload = body as FormData;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  } else if (method !== "GET") {
    headers["Content-Type"] = "application/json";
    payload = "{}";
  }
  let res: Response;
  try {
    res = await fetch(`/api/v1${path}`, { method, headers, body: payload, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "network", "Can't reach the server. Check your internet connection.");
  }
  const type = res.headers.get("content-type") || "";
  const data = type.includes("application/json") ? await res.json() : {};
  if (!res.ok) {
    if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/")) {
      window.dispatchEvent(new CustomEvent("adx:unauthorized"));
    }
    throw new ApiError(res.status, data.error || "error", data.message || FRIENDLY[res.status] || "Something went wrong.", data);
  }
  return data as T;
}

export async function ensureCsrf() {
  const me = await request<Me>("GET", "/auth/me");
  csrfToken = me.csrf;
  return me;
}

export const api = {
  get: <T>(p: string) => request<T>("GET", p),
  post: <T>(p: string, b?: unknown) => request<T>("POST", p, b),
  put: <T>(p: string, b?: unknown) => request<T>("PUT", p, b),
  patch: <T>(p: string, b?: unknown) => request<T>("PATCH", p, b),
  del: <T>(p: string) => request<T>("DELETE", p),
  upload: <T>(p: string, form: FormData) => request<T>("POST", p, form, true),
};

// ------------------------------------------------------------------ types
export type Me = {
  authenticated: boolean;
  user: string | null;
  csrf: string;
  first_login: boolean;
  autopilot_paused: boolean | null;
  workspace: { name: string; kind: string } | null;
  is_admin?: boolean;
  account_status?: "pending" | "active" | "suspended" | "banned" | "closed" | null;
  role?: "owner" | "member" | null;
  plan?: { id: string; name: string; trial_days_left: number | null; expired: boolean } | null;
};

export type Lead = {
  id: number;
  source: string;
  company: string;
  website: string | null;
  domain: string | null;
  email: string | null;
  contact_name: string | null;
  contact_role: string | null;
  phone: string | null;
  socials?: string | null;
  email_kind?: "person" | "shared" | null;
  city: string | null;
  country: string | null;
  niche: string | null;
  signal: string | null;
  signal_url?: string | null;
  status: string;
  score: number | null;
  seq_step: number;
  audit_views: number;
  audit_token?: string | null;
  fit_reason?: string | null;
  fits?: number | null;
  fits_detail?: string | null;
  campaign_id?: number | null;
  created_at: string;
  updated_at: string;
};

export type Issue = { code: string; text: string };
export type Audit = {
  id: number;
  score: number;
  issues: Issue[];
  facts: Record<string, unknown> & { emails_found?: string[]; load_seconds?: number; platform?: string };
  created_at: string;
};

export type Message = {
  id: number;
  lead_id: number;
  kind: string;
  step: number;
  subject: string | null;
  body: string | null;
  status: string;
  category: string | null;
  note: string | null;
  quality?: number | null;
  attachments?: string | null;
  scheduled_at: string | null;
  created_at: string;
  sent_at: string | null;
  company?: string;
  email?: string;
  contact_name?: string;
  lead_status?: string;
};

export type EventRow = { id: number; lead_id: number | null; type: string; detail: string | null; created_at: string; company?: string };

export type QuoteLine = { role: string; name: string; seats: number; hours: number; hourly: number; previous_hourly: number; total: number; previous_total: number };
export type Discount = { label: string; percent: number; amount: number; applies: string };
export type Quote = {
  package: string; package_name: string; billing: string; period: string; hours_per_period: number; seats: number;
  lines: QuoteLine[]; previous_total: number; list_total: number; price_cut_savings: number; discounts: Discount[];
  per_period_intro: number; per_period_after: number; first_payment: number; total_saving_first_payment: number;
  discount_percent_vs_previous: number; valid_until?: string;
};

export type DealRow = {
  id: number; lead_id: number; status: string; company: string; email: string | null; contact_name: string | null;
  first_payment: number; package: string; billing: string; seats: number; previous_total: number; url: string; kind?: string; currency?: string;
  views: number; followups_sent: number; payment_url: string | null; created_at: string; sent_at: string | null; paid_at: string | null;
  billing_state?: string | null; billing_state_at?: string | null; renewals_paid?: number;
};

export const BILLING_STATE: Record<string, { label: string; tone: string }> = {
  active: { label: "Paid", tone: "bg-pine-tint text-pine" },
  renewed: { label: "Renewed", tone: "bg-pine-tint text-pine" },
  payment_failed: { label: "Payment failed", tone: "bg-danger-tint text-danger" },
  cancelling: { label: "Cancels at period end", tone: "bg-amber-tint text-amber" },
  cancelled: { label: "Cancelled", tone: "bg-danger-tint text-danger" },
};

export type Deal = {
  id: number; lead_id: number; status: string; quote: Quote; scope: string | null; notes: string | null; token: string;
  payment_url: string | null; views: number; followups_sent: number; created_at: string; sent_at: string | null;
  paid_at: string | null; url: string; lead: Lead;
};

export type Job = {
  id: string; kind: string; label: string; status: "running" | "done" | "failed"; progress: string;
  started_at: string; finished_at: string | null; result: Record<string, unknown> | null; error: string | null;
};

export type Meta = {
  statuses: string[];
  sources: string[];
  lead_sources: string[];
  stages: { id: string; label: string }[];
  drop_targets: Record<string, string>;
  roles: { slug: string; name: string; hourly: number; previous_hourly: number }[];
  packages: { id: string; name: string; weekly: number; monthly: number }[];
  max_extra_discount: number;
  defaults: { niches: string[]; cities: string[]; search_terms: string[] };
  public_base_url: string;
  campaigns: CampaignInfo[];
};

export type CampaignInfo = { id: number; name: string; status: "draft" | "active" | "paused" | "stopped"; is_default: boolean;
  pricing: "cloudesk" | "list" | "none"; mode: "settings" | "auto" | "manual"; currency: string };
