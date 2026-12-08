/** Public changelog (/changelog). Customer-facing changes only, newest first. Add an entry when something ships. */
export const CHANGES: { date: string; title: string; items: string[] }[] = [
  { date: "2026-12-08", title: "Inbound and outbound in one place, open sign-up and better reports", items: [
    "Sign-up is open: confirm your business email and your 14-day trial starts at once.",
    "Reports show which lead source brings replies, meetings and won deals, and who buys from you.",
    "A weekly summary email with what happened, what works and who to target next (switch it off in Reports).",
    "In-app help: a setup guide built from your account, an AI help chat and screenshot help.",
    "Newsletters to people who agreed: sign-up link with double opt-in, repeats every 2, 3 or 6 months.",
    "Your business name links to your own website in every email.",
    "Free tools: sales ROI calculator and sales email generator, plus template library and integrations pages.",
    "More sending mailboxes in every plan (Starter 3, Growth 6, Agency 5 per business) so cold emails take turns, plus a monthly inbound lead allowance.",
    "Plans can be paid in US dollars by international card through Razorpay.",
  ] },
  { date: "2026-12-07", title: "Inbound leads, goals and after-call follow-up", items: [
    "Inbound leads from website forms, Zapier, Make, n8n, Google Ads lead forms, Google Sheets and HubSpot forms.",
    "Campaign goals (sale, quote, call, demo, booking and more) guide every reply toward the next step.",
    "Direct proposal for standard inbound requests at list price.",
    "Call prep brief before each call, no-show follow-up and stalled-deal revival.",
    "Pipedrive and Zoho CRM join HubSpot; Calendly meetings show up in AdxLead.",
    "Lead fit score with hot leads emailed first.",
  ] },
  { date: "2026-12-06", title: "Booking, calendar, team and safety", items: [
    "Booking page for interested leads, your own booking link, or ask for a time; Telegram booking alerts.",
    "Calendar with busy times from your Google, Outlook or Apple calendar.",
    "Team members with invites, export of your data and self-service account closing.",
    "Email formats you approve, used instead of AI writing.",
    "Uploads checked before they're read; attachments in replies listed and checked, never opened.",
    "Two-step sign-in for the account owner and encrypted offsite backups.",
  ] },
];
