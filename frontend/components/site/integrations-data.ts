/** Integrations directory (/integrations). Only what the product really does today; limits are stated plainly. */
export type Integration = {
  slug: string; name: string; group: "Mailboxes" | "Payments" | "Lead capture" | "CRM and email tools" | "Calendar";
  title: string; description: string; summary: string;
  sections: { h2: string; paras: string[]; list?: string[] }[];
  faq: [string, string][]; links: [string, string][];
};

export const INTEGRATIONS: Integration[] = [
  {
    slug: "gmail-google-workspace", name: "Gmail and Google Workspace", group: "Mailboxes",
    title: "Send cold email from Google Workspace with AdxLead",
    description: "Connect a Google Workspace mailbox to AdxLead with an app password: cold emails go from your own address, replies are read automatically, DNS is checked daily.",
    summary: "Send cold emails and replies from your own Google Workspace addresses, and let AdxLead read the replies.",
    sections: [
      { h2: "How it connects", paras: ["AdxLead sends with SMTP and reads replies with IMAP, signed in with a Google app password. You create the app password in your Google Account after turning on 2-step verification, paste it into AdxLead once, and press Test sign-in."],
        list: ["SMTP server smtp.gmail.com, port 587", "Replies read from the same mailbox", "One mailbox per sending address; add as many as your plan allows"] },
      { h2: "Safe sending from Google Workspace", paras: ["Each mailbox has its own daily limit and warms up over a few weeks. SPF, DKIM and DMARC on the sending domain are checked every day; if SPF or DMARC fails, that mailbox is held to a low daily limit until it's fixed. If too many recent cold emails bounce, the mailbox pauses itself and you get an alert.", "Use a separate sending domain for cold email and keep your main domain for the replies that matter. A free @gmail.com address works, but is held to 10 cold emails a day."] },
    ],
    faq: [["Do I need to give AdxLead my Google password?", "No. You use an app password made just for AdxLead, which you can revoke in your Google Account at any time."], ["Can I use a free Gmail address?", "Yes, but free addresses are held to 10 cold emails a day. A Google Workspace address on your own domain is better for outreach."]],
    links: [["Connect a mailbox (guide)", "/help/connect-a-mailbox"], ["SPF, DKIM and DMARC checker", "/tools/dmarc-checker"]],
  },
  {
    slug: "outlook-microsoft-365", name: "Outlook and Microsoft 365", group: "Mailboxes",
    title: "Outlook and Microsoft 365: what works today",
    description: "Can AdxLead send from Outlook or Microsoft 365? What works today, Microsoft's sign-in changes, and the setup we recommend instead for cold email.",
    summary: "What works with Microsoft 365 mailboxes today, and what we recommend instead.",
    sections: [
      { h2: "The short answer", paras: ["AdxLead connects to mailboxes with a password (SMTP to send, IMAP to read replies). Microsoft 365 no longer allows password sign-in for IMAP, and is turning off password sign-in for sending by default. So a Microsoft 365 mailbox can't be connected to AdxLead the normal way today."] },
      { h2: "What we recommend", paras: ["Keep Microsoft 365 for your team's own email, and send cold email from a separate domain on Google Workspace or Zoho Mail, which both support app passwords. Your replies, proposals and payment emails can then come from that domain too.", "If you need to keep everything on Microsoft 365, tell us: sign-in with Microsoft (OAuth) is on our list, and requests decide what we build next."] },
    ],
    faq: [["Will Outlook support come?", "Sign-in with Microsoft is planned but not available yet. We'll list it in the changelog when it ships."], ["Can I forward replies from Outlook?", "Replies are read from the mailbox that sent the email, so the simplest setup is to send from a Google Workspace or Zoho mailbox."]],
    links: [["Connect a mailbox (guide)", "/help/connect-a-mailbox"], ["Contact us", "/contact"]],
  },
  {
    slug: "stripe", name: "Stripe", group: "Payments",
    title: "Stripe payment links in sales proposals",
    description: "Add Stripe payment links to AdxLead proposals: one-off and monthly subscriptions, automatic paid check, webhook updates, money paid straight to your Stripe account.",
    summary: "Payment links inside your proposals, with subscriptions and an automatic paid check.",
    sections: [
      { h2: "How it works", paras: ["Each campaign can use its own Stripe account. When you send a proposal, the payment button opens a fresh Stripe Checkout for exactly what's in it. One-off items are charged once; items billed weekly, monthly or yearly become a subscription. A discount shows as a coupon.", "When the client pays, AdxLead sees it and marks the deal won. With a webhook set up, renewals, failed payments and cancellations show on the deal and email you."] },
      { h2: "Your keys, your money", paras: ["Your Stripe keys are saved encrypted and only used to call Stripe. Payments go straight to your Stripe account; AdxLead never holds your clients' money. Stripe charges its own fees."] },
    ],
    faq: [["Can clients pay monthly?", "Yes. Price-list items billed monthly become a Stripe subscription."], ["Does AdxLead take a cut?", "No. You pay your AdxLead plan; Stripe charges its own payment fees."]],
    links: [["Proposals and payments", "/proposal-and-payments"], ["Pricing", "/pricing"]],
  },
  {
    slug: "razorpay", name: "Razorpay", group: "Payments",
    title: "Razorpay payment links for proposals in India",
    description: "Use Razorpay with AdxLead to take payments in rupees from proposals: payment links, subscriptions with add-ons, webhooks, and money paid to your own account.",
    summary: "Rupee payments from your proposals for clients in India, including subscriptions.",
    sections: [
      { h2: "How it works", paras: ["Connect your Razorpay keys to a campaign. Proposals get a Razorpay payment link; monthly items become a Razorpay plan and subscription, with one-time items added on. A paid link marks the deal won.", "With the webhook set up, renewals, failures and cancellations show on the deal and email you."] },
      { h2: "Your keys, your money", paras: ["Keys are saved encrypted and only used to call Razorpay. Money goes to your Razorpay account; Razorpay charges its own fees."] },
    ],
    faq: [["Can I use both Stripe and Razorpay?", "Yes, per campaign: for example Stripe for clients abroad and Razorpay for clients in India."], ["Is AdxLead itself billed in rupees?", "Yes, plans are available in rupees with Razorpay for businesses in India."]],
    links: [["Proposals and payments", "/proposal-and-payments"], ["Pricing", "/pricing"]],
  },
  {
    slug: "webhooks-forms", name: "Website forms, Zapier, Make and n8n", group: "Lead capture",
    title: "Send website and ad form leads to AdxLead",
    description: "Connect website forms, Zapier, Make, n8n, Google Ads lead forms and Google Sheets to AdxLead so every inbound lead is answered and qualified within minutes.",
    summary: "One capture link per campaign for your website form, automation tools and ad lead forms.",
    sections: [
      { h2: "Ways to connect", paras: ["Each campaign gets a capture link. Point your website form at it (it can send people on to your own thank-you page), or post JSON to it from Zapier, Make or n8n. Google Ads lead forms connect with their own key, and a Google Sheet shared with AdxLead is read every few minutes."],
        list: ["Website form: name, email, company, website, phone, message", "Zapier, Make, n8n: any extra fields are kept as form answers", "Google Ads lead forms: checked with your key; test leads ignored", "Google Sheets: new rows picked up automatically"] },
      { h2: "What happens to each lead", paras: ["Form answers, UTM tags and the ad name are stored with the lead. Fake or suspicious entries are held, duplicates are merged, and every real lead gets a fit score and a first answer within minutes. The first 10 replies of a campaign wait for your approval."] },
    ],
    faq: [["Is the capture link protected from spam?", "Yes: a hidden field catches bots, there are limits per address and per day, and suspicious entries are held instead of answered."], ["Can I connect HubSpot forms?", "Yes. With HubSpot connected, form submissions come in as inbound leads."]],
    links: [["Inbound sales agent", "/inbound-sales-agent"], ["Inbound forms to proposals (blog)", "/blog/inbound-forms-to-proposals"]],
  },
  {
    slug: "mailchimp-brevo", name: "Mailchimp and Brevo", group: "CRM and email tools",
    title: "Add clients to Mailchimp or Brevo from AdxLead",
    description: "Connect Mailchimp or Brevo to AdxLead: won clients and leads who replied join your list, unsubscribes and deletions sync, and leads you only found are never added.",
    summary: "Clients and people who said yes join your own newsletter list.",
    sections: [
      { h2: "Who gets added", paras: ["Only people who replied to you or paid: won clients (automatically, if you switch it on) and leads you confirm agreed. Leads AdxLead only found and emailed are never added. Unsubscribed, bounced and deleted addresses are never added either."] },
      { h2: "Kept in sync", paras: ["If someone unsubscribes from your AdxLead emails, they're unsubscribed from the list too, and a deletion request removes them there. Your API key is saved encrypted. AdxLead adds people to your list; your newsletters are sent by Mailchimp or Brevo."] },
    ],
    faq: [["Does AdxLead send my newsletters?", "With Mailchimp or Brevo connected, no: they send them. AdxLead also has its own newsletter sending for people who agreed, if you prefer one tool."]],
    links: [["Connect Mailchimp or Brevo (guide)", "/help/mailchimp-brevo"]],
  },
  {
    slug: "hubspot-pipedrive-zoho", name: "HubSpot, Pipedrive and Zoho CRM", group: "CRM and email tools",
    title: "Sync AdxLead with HubSpot, Pipedrive or Zoho CRM",
    description: "Connect HubSpot, Pipedrive or Zoho CRM to AdxLead: contacts, deal stages, notes and opt-outs sync, and a deal closed in your CRM stops AdxLead following up.",
    summary: "Contacts, deal stages, notes and opt-outs in the CRM your team already uses.",
    sections: [
      { h2: "What syncs", paras: ["When a lead replies, it becomes a contact in your CRM. Deal stages follow the pipeline with your own stage mapping, call notes and inbound details are added as notes, and opt-outs are marked. If you mark a deal won or lost in the CRM, AdxLead stops following up."] },
      { h2: "How it connects", paras: ["HubSpot uses a private app token, Pipedrive a personal API token, and Zoho CRM a Self Client with your data centre. Tokens are saved encrypted. Without a CRM, AdxLead's own pipeline keeps everything."] },
    ],
    faq: [["Do I need a CRM?", "No. AdxLead has its own pipeline. Connect a CRM only if your team already works in one."], ["What happens to data deletion requests?", "Deleting a person in AdxLead also deletes them in the connected CRM."]],
    links: [["Features", "/features"]],
  },
  {
    slug: "calendly-google-calendar", name: "Calendly and your calendar", group: "Calendar",
    title: "Calendly and calendar booking with AdxLead",
    description: "Use AdxLead's booking page or your Calendly link: busy times from Google, Outlook or Apple calendars close slots, reminders go out and calls get a prep brief.",
    summary: "Book calls with interested leads on AdxLead's booking page or through Calendly.",
    sections: [
      { h2: "Two ways to book", paras: ["Use AdxLead's own booking page on your link domain, with your weekly hours and busy times from your Google, Outlook or Apple calendar's secret address. Or connect Calendly: meetings booked there by your leads show up in AdxLead so reminders, the call brief and the no-show follow-up still work."] },
      { h2: "Around the call", paras: ["Leads get a confirmation with a calendar file and a reminder the day before. You get a reminder an hour before with a short brief on the lead. If they don't show, a polite rebook email can go out."] },
    ],
    faq: [["Does it need my Google login?", "No. Busy times come from your calendar's secret address, and only the times are kept, never the event titles."]],
    links: [["Features", "/features"]],
  },
];
