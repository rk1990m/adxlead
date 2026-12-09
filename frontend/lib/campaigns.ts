import type { CampaignInfo } from "./api";

export type CampaignSettings = {
  offer?: Partial<Record<"company" | "website" | "one_liner" | "pitch" | "sender_name" | "sender_title" | "booking_link" | "postal_address" | "call_to_action" | "brand_link", string>>
    & { proof_points?: string[]; banned_phrases?: string[] };
  hunter?: {
    daily_leads?: number | null;
    daily_auto?: boolean;
    maps?: { niches?: string[]; cities?: string[] };
    job_boards?: { search_terms?: string[]; countries?: string[] };
    hiring?: { keywords?: string[] };
    funding?: { enabled?: boolean };
    agency_reviews?: { enabled?: boolean };
  };
  qualifier?: { ideal_customer?: string; min_score?: number | null };
  sequence?: { followup_days?: number[] };
  sending?: { daily_limit?: number | null; from_name?: string; window?: string; gap_minutes?: number | null; verify_strict?: boolean; reply_mailbox_id?: number | null; reply_mailbox_ids?: number[]; link_domain?: string };
  auditor?: { checks?: string[] };
  interest?: Interest;
  formats?: Formats;
  words?: Partial<Words>;
  goal?: string | null;
  inbound?: InboundSettings;
  exclude?: { presets?: string[]; words?: string[] };
};

export type ReplyMode = "first10" | "instant" | "always";
export type InboundSettings = { reply_mode: ReplyMode; direct_proposal: boolean; form_link: string; address: string };
export type GoalOption = { id: string; label: string; won: string; needs: string[]; words: Words };

export type Words = { lead: string; interested: string; meeting_booked: string; won: string };

export type FormatStep = { subject: string; body: string };
export type EmailFormat = { id: string; name: string; steps: Record<"1" | "2" | "3" | "4" | "5", FormatStep> };
export type Formats = { items: EmailFormat[]; personal_line: boolean; approved: boolean; approved_hash?: string };

export type InterestMode = "booking" | "link" | "ask_time" | "email_only";
export type BookingHours = { duration: number; weekdays: number[]; start: string; end: string; tz: string; buffer: number;
  notice_hours: number; ahead_days: number; daily_max: number; meeting_link: string };
export type AfterCall = { prep: boolean; no_show: boolean; revive: boolean };
export type CalendarSource = "adxlead" | "calendly";
export type Interest = { mode: InterestMode | ""; instructions: string; booking: BookingHours; after_call?: AfterCall; calendar?: CalendarSource };
export type InterestOptions = { modes: { id: InterestMode; label: string; allowed: boolean }[]; defaults: BookingHours;
  durations: number[]; booking_allowed: boolean; link_domain: string };
export type Booking = { id: number; lead_id: number; start_at: string; end_at: string; lead_tz: string | null; note: string | null;
  company: string; contact_name: string | null; email: string | null; campaign: string | null };

export type PriceItem = { id?: string; name: string; price: number | string; billing: string; description: string };

export type Payment = {
  provider: "" | "razorpay" | "stripe" | "link" | "manual" | "none";
  link_url: string; instructions: string; razorpay_key_id: string;
  razorpay_secret_set: boolean; stripe_secret_set: boolean; effective: string;
  stripe_webhook_set?: boolean; razorpay_webhook_set?: boolean; webhook_urls?: { stripe: string; razorpay: string };
};

export type MailboxRole = "cold" | "replies";

export type Mailbox = {
  id: number; is_main: boolean; role: MailboxRole; label: string; address: string; from_name: string; from_email: string;
  smtp_host: string; smtp_port: string; smtp_user: string; imap_host: string; imap_port: string;
  daily_limit: number | null; status: "active" | "paused"; configured: boolean; password_set: boolean; password_unreadable: boolean;
  sent_today: number; cap_today: number; campaigns: { id: number; name: string }[];
  health: MailboxHealth | null; pause_reason: string; in_plan?: boolean;
  bounces: { sent: number; bounced: number }; bounce_limit: { rate: number; min_sent: number; days: number };
};

export type MailboxHealth = {
  domain: string; level: "ok" | "warning" | "bad" | "unknown"; limited: boolean; free: boolean; summary: string; checked_at: string;
  spf?: { ok: boolean; record: string; warning?: string }; dkim?: { ok: boolean; selector: string };
  dmarc?: { ok: boolean; record: string; note?: string }; mx?: boolean; provider?: string;
  fixes?: { what: string; type: string; host: string; value: string; note: string }[];
};

export type Campaign = CampaignInfo & {
  settings: CampaignSettings;
  interest_effective?: InterestMode;
  formats_approved?: boolean;
  format_stats?: Record<string, { sent: number; replied: number; interested: number }>;
  created_at: string;
  mailbox_ids: number[];
  price_list: PriceItem[];
  payment: Payment;
  sources_on?: string[];
  autopilot?: boolean;
  mailboxes?: { id: number; label: string; is_main: boolean }[];
  playbook?: Playbook | null;
  profile?: BusinessProfile | null;
  stats?: { leads: number; in_sequence: number; sent: number; replies: number; interested: number; won: number; revenue: number;
    sent_today: number; cap_today: number };
};

export type Playbook = { type: string; buyer?: string; signals?: string[]; contact_roles: string[]; angle: string; report: boolean; from?: Record<string, string> };
export type BusinessProfile = { id?: number; name?: string; website?: string; what_you_sell?: string; customers?: string; deal_size?: string;
  regions?: string; buyers?: string; not_fit?: string; when_needed?: string };
export type PlaybookType = { label: string; buyer: string; signals: string[]; contact_roles: string[]; angle: string; report: boolean;
  sources: Record<string, boolean>; checks: string[] };
export type ProfileResponse = { profile: BusinessProfile | null; questions: { id: string; question: string }[]; types: Record<string, PlaybookType>; order: string[] };
export type PlaybookDraft = { playbook: Playbook; sources: Record<string, boolean>; checks: string[]; ideal_customer: string;
  targets: { niches: string[]; cities: string[]; job_terms: string[]; hiring_keywords: string[] }; known: Record<string, string>;
  questions: { id: string; question: string }[] };

export type CampaignsResponse = {
  items: Campaign[];
  main: Record<string, string>;
  mailboxes: Mailbox[];
  autopilot: boolean;
  max_extra_discount: number;
  ai: boolean;
  currencies: string[];
  billing: Record<string, string>;
  checks?: { groups: Record<string, string[]>; labels: Record<string, string> };
};

export const STATUS_TEXT: Record<string, string> = { draft: "Not started", active: "Running", paused: "Paused", stopped: "Stopped" };
