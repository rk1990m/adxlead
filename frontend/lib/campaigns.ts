import type { CampaignInfo } from "./api";

export type CampaignSettings = {
  offer?: Partial<Record<"company" | "website" | "one_liner" | "pitch" | "sender_name" | "sender_title" | "booking_link" | "postal_address" | "call_to_action", string>>
    & { proof_points?: string[]; banned_phrases?: string[] };
  hunter?: {
    maps?: { niches?: string[]; cities?: string[] };
    job_boards?: { search_terms?: string[]; countries?: string[] };
    hiring?: { keywords?: string[] };
    funding?: { enabled?: boolean };
    agency_reviews?: { enabled?: boolean };
  };
  qualifier?: { ideal_customer?: string; min_score?: number | null };
  sequence?: { followup_days?: number[] };
  sending?: { daily_limit?: number | null };
};

export type CampaignMailbox = {
  from_name: string; from_email: string; smtp_host: string; smtp_port: string; smtp_user: string;
  imap_host: string; imap_port: string; password_set: boolean; password_unreadable: boolean;
};

export type Campaign = CampaignInfo & {
  settings: CampaignSettings;
  mailbox: CampaignMailbox;
  created_at: string;
  sources_on?: string[];
  stats?: { leads: number; in_sequence: number; sent: number; replies: number; interested: number; won: number; revenue: number;
    mailbox: string; sent_today: number; cap_today: number };
};
