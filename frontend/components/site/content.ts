import generated from "./plans.generated.json";

// Copy for the public website. Plain words, nothing invented: every claim here is something the product does today.
// Examples are marked as examples on the page.

export type Solution = {
  slug: string; menu: string; title: string; headline: string; intro: string;
  buyers: string; signals: string[]; angle: string; sources: string[];
  example: { to: string; subject: string; body: string; reply: string };
  faq: [string, string][];
};

export const SOLUTIONS: Solution[] = [
  {
    slug: "developers-it-services", menu: "Developer and IT services",
    title: "Lead generation for developer and IT firms",
    headline: "Find companies that are hiring developers right now, and offer them yours.",
    intro: "A company posting a React or Python job has a need today. AdxLead finds those posts on job boards and hiring threads, works out the role and the tech stack, finds a person to write to, and sends a short email about that role, not a generic pitch.",
    buyers: "Staff augmentation firms, dedicated team providers, outsourcing and offshore development companies.",
    signals: ["Open developer roles on Indeed, ZipRecruiter and remote job boards", "Hiring threads such as Hacker News Who is hiring", "Recently funded startups (funding news)", "The tech stack on their website (React, Next.js, Shopify, WordPress...)"],
    angle: "The first email names the role they are hiring for and offers a vetted developer who can start soon. No website criticism.",
    sources: ["Job boards", "Hiring threads", "Funding news", "Your own list (CSV)"],
    example: {
      to: "Head of Engineering, a SaaS company hiring a React developer",
      subject: "Your React developer opening",
      body: "Hi Sam,\n\nI saw you're hiring a senior React developer. While you interview, we can place a vetted React and Next.js developer with your team, usually within a week, on a monthly plan you can pause.\n\nWorth a 15-minute call this week?",
      reply: "We're still interviewing. Can you send two profiles?",
    },
    faq: [
      ["Which countries does it search?", "The ones you choose in the campaign, for example the US, the UK and Australia. Job boards are searched per country."],
      ["Does it email recruiters?", "It looks for engineering leaders and founders first. If only a careers or hiring address is public, it uses that, and moves to a named person when one is found."],
    ],
  },
  {
    slug: "web-design-agencies", menu: "Web design agencies",
    title: "Lead generation for web design agencies",
    headline: "Find businesses with a slow or broken website, and show them what to fix.",
    intro: "AdxLead searches Google Maps for the kind of business you build sites for, checks each website (speed on a phone, HTTPS, missing basics), and writes to the owner about what it found. The email links a short report they can open, so your first message is useful on its own.",
    buyers: "Web design and development agencies, freelancers who sell websites, redesign specialists.",
    signals: ["Website slow on a phone or not mobile-friendly", "No HTTPS, broken pages, missing contact or booking", "No website at all on Google Maps", "Old platform or copyright year"],
    angle: "The first email points to one or two real problems on their site and links a free report. Short, specific, no hard sell.",
    sources: ["Google Maps", "Your own list (CSV)", "Clutch and G2 exports"],
    example: {
      to: "Owner, a physiotherapy clinic in Austin",
      subject: "Your booking page on phones",
      body: "Hi Maria,\n\nI tried booking an appointment on your site from my phone and the form was cut off. Your page also takes about 8 seconds to load on mobile. I put the details in a short report: (link)\n\nHappy to fix both. Would that be useful?",
      reply: "Yes, that form has been a problem. What would it cost?",
    },
    faq: [
      ["What does the report show?", "The checks you pick for the campaign: speed on a phone, HTTPS, mobile layout, contact and booking, basic SEO. Only things it measured, nothing invented."],
      ["Can I search my own city?", "Yes. You set the business types and the cities. It searches each pair once and remembers the results for 30 days."],
    ],
  },
  {
    slug: "marketing-seo-agencies", menu: "Marketing and SEO agencies",
    title: "Lead generation for marketing and SEO agencies",
    headline: "Find businesses that are invisible online, and start with what they're missing.",
    intro: "For SEO, ads and social media agencies, AdxLead looks for gaps a business owner can see for themselves: no analytics, missing page titles, no social links, a site Google can't read well. The first email names the gap and what it costs them.",
    buyers: "SEO agencies, PPC and paid social agencies, local marketing agencies, social media managers.",
    signals: ["Missing page titles and descriptions", "No analytics or tag manager installed", "No social media links", "Few or no reviews on Google Maps"],
    angle: "The first email shows one gap with proof from their own site and offers a quick fix or a call.",
    sources: ["Google Maps", "Your own list (CSV)"],
    example: {
      to: "Owner, a dental clinic in Manchester",
      subject: "Your site's Google listing",
      body: "Hi Priya,\n\nYour home page has no title or description, so Google shows a random line of text in search results. There's also no analytics on the site, so you can't see where patients come from.\n\nI can fix both this week. Want me to send what that would look like?",
      reply: "Didn't know that. Send it over.",
    },
    faq: [
      ["Does it promise rankings?", "No. Emails only mention what was found on the site and what you offer. The writer is not allowed to invent numbers or results."],
      ["Can I offer a monthly retainer?", "Yes. Add your price list to the campaign with monthly items, and proposals become subscriptions with Stripe or Razorpay."],
    ],
  },
  {
    slug: "ai-automation-agencies", menu: "AI automation agencies",
    title: "Lead generation for AI automation agencies",
    headline: "Find businesses still doing by hand what you can automate.",
    intro: "AdxLead checks each business for the signs of manual work: no online booking, no chat, a contact form that goes nowhere, slow replies. Your first email names one task you could take off their plate.",
    buyers: "AI automation agencies, chatbot builders, workflow and CRM consultants.",
    signals: ["No online booking or scheduling", "No chat or WhatsApp on the site", "Contact form only, no instant reply", "Hiring for admin or support roles"],
    angle: "The first email describes one manual task you saw and how it could run on its own.",
    sources: ["Google Maps", "Job boards", "Your own list (CSV)"],
    example: {
      to: "Office manager, an accounting firm",
      subject: "Booking calls on your site",
      body: "Hi Tom,\n\nYour site asks people to email to book a consultation, so someone on your team has to reply to each one. A booking page and an automatic first reply would do that for you, day and night.\n\nCould I show you how it would work for your firm?",
      reply: "Possibly. What tools does it use?",
    },
    faq: [
      ["Do I need my own AI keys?", "No. AI is included in every plan."],
      ["Can it answer technical questions in replies?", "It answers simple questions from your own facts. Anything it isn't sure about, or anything about contracts or prices, comes to you."],
    ],
  },
  {
    slug: "b2b-outreach", menu: "B2B email outreach",
    title: "B2B lead search and email outreach",
    headline: "Search for B2B leads, find their emails and reach out without getting flagged.",
    intro: "If you sell to businesses and want to run email outreach yourself, AdxLead does the parts that take time: finding companies, finding a real address on their own site, checking the domain can receive mail, and sending at a safe pace from your own mailboxes.",
    buyers: "B2B service companies, consultants, agencies that run outreach for themselves or for clients.",
    signals: ["Your search terms and locations", "Companies from your own CSV", "Emails found on the company's own website, never guessed", "Domain mail check before anything is sent"],
    angle: "You write the angle; AdxLead personalises each email from what it found about the company.",
    sources: ["Google Maps", "Job boards", "Funding news", "Your own list (CSV)"],
    example: {
      to: "Founder, a logistics startup",
      subject: "Quick question about your ops team",
      body: "Hi Ana,\n\nI noticed you're hiring two operations coordinators. We help logistics teams cut manual tracking work with a simple dashboard your team can use from day one.\n\nWould it help to see it on your own data?",
      reply: "Maybe next month. Can you check back in March?",
    },
    faq: [
      ["Is this bulk email?", "No. Cold emails go one at a time from your own mailbox, inside daily limits. For newsletters to people who agreed, connect Mailchimp or Brevo."],
      ["Where do the emails come from?", "Only from public sources such as the company's own website, Google Maps and job posts. AdxLead never makes up or guesses an address."],
    ],
  },
];

export type Guide = { slug: string; title: string; summary: string; minutes: number; body: string };

// Help centre guides. Body is simple markdown-ish text rendered by the guide page (## headings, - lists, 1. steps).
export const GUIDES: Guide[] = [
  {
    slug: "connect-a-mailbox", title: "Connect a mailbox for cold emails", minutes: 5,
    summary: "Add a Google Workspace or Zoho mailbox so AdxLead can send from your address.",
    body: `Cold emails go from your own mailbox, so replies land where you already work.

## Before you start
- Use an address on a separate sending domain (for example try-yourbrand.com), not your main domain. If something goes wrong with cold email, your main domain stays safe.
- Google Workspace and Zoho Mail both work. Free Gmail addresses are held to 10 cold emails a day.

## Steps
1. In Google: turn on 2-step verification, then create an app password (Google Account, Security, App passwords).
2. In AdxLead open Mailboxes and press Add cold mailbox.
3. Enter the address as Login and paste the app password. SMTP server: smtp.gmail.com (Zoho: smtp.zoho.com), port 587.
4. Press Add mailbox, then Test sign-in.
5. Press Check DNS. Fix anything it marks red before sending (see the DNS guide).

## How much it sends
A new mailbox starts low and grows over a few weeks (warm-up), up to about 30 to 50 cold emails a day. Add more mailboxes to send more.`,
  },
  {
    slug: "spf-dkim-dmarc", title: "Set up SPF, DKIM and DMARC", minutes: 10,
    summary: "Three DNS records that tell Gmail and Outlook your emails are really from you.",
    body: `Without these records, many of your emails land in spam. AdxLead checks them every day and holds a mailbox to 10 cold emails a day until SPF and DMARC pass.

## SPF
Add one TXT record on the sending domain:
- Google Workspace: \`v=spf1 include:_spf.google.com ~all\`
- Zoho: \`v=spf1 include:zoho.com ~all\`
Only one SPF record per domain. If one exists, add the include to it.

## DKIM
1. Google Admin: Apps, Google Workspace, Gmail, Authenticate email. Generate a key and copy the TXT record it shows.
2. Add it at your domain provider, then press Start authentication in Google.
Zoho has the same step under Mail Admin, Domains, Email configuration.

## DMARC
Add a TXT record named \`_dmarc\` with: \`v=DMARC1; p=none; rua=mailto:you@yourdomain.com\`
Start with p=none. After a few weeks with no problems you can move to p=quarantine.

## Check it
In AdxLead, Mailboxes, press Check DNS on the mailbox. Changes can take up to a few hours to show.`,
  },
  {
    slug: "link-domain", title: "Use your own domain for links", minutes: 10,
    summary: "Unsubscribe, report, proposal and payment links in your emails open on your own domain.",
    body: `Links in your emails should use your own domain, so the email and its links match.

## Steps
1. Pick a sub-name on your sending domain, for example link.try-yourbrand.com.
2. At your domain provider add an A record: name \`link\`, value: the server IP shown in Settings, Integrations, Website.
3. Wait 15 to 30 minutes, then press Check again in that box. It says when the domain points to AdxLead.
4. Put the full address, for example https://link.try-yourbrand.com, in Public address and save.

Only the public pages your leads need open on that domain: unsubscribe, report, proposal and payment. Your dashboard never does.`,
  },
  {
    slug: "first-campaign", title: "Create your first campaign", minutes: 10,
    summary: "Tell AdxLead what you sell and who buys it. It drafts the rest from your website.",
    body: `A campaign is one offer to one kind of buyer: who to look for, what to say, which mailboxes to send from.

## Steps
1. Open Campaigns and press New campaign.
2. Enter your website. AdxLead reads it and drafts who buys from you, the signals to look for and the email angle. Change anything that's wrong.
3. Check the targets: business types and cities for Google Maps, search terms and countries for job boards.
4. Pick the mailboxes for cold emails and the email that answers hot leads.
5. Add your prices if you want proposals with payment links.
6. Start the campaign. Until you turn autopilot on, every email waits for your approval.

## Tips
- Start with one narrow buyer. "Dental clinics in Austin" works better than "small businesses".
- Read the first emails before they go. You can edit, skip or approve each one.`,
  },
  {
    slug: "mailchimp-brevo", title: "Connect Mailchimp or Brevo", minutes: 5,
    summary: "Add clients and people who said yes to your newsletter list automatically.",
    body: `AdxLead doesn't send newsletters. It adds the right people to your own Mailchimp or Brevo list, and you send from there.

## Steps
1. Open Settings, Bulk email.
2. Pick Mailchimp or Brevo and paste an API key (the page shows where to find it).
3. Load your lists and pick one.
4. Turn on Add new clients automatically, or add leads who agreed one by one from their page.

## Who can be added
Only leads who replied to you or paid. Leads that were only found and emailed can never be added. Anyone who unsubscribes from your emails is unsubscribed from the list too.`,
  },
  {
    slug: "sending-limits", title: "Why there are sending limits", minutes: 4,
    summary: "How warm-up and daily sending limits protect a new mailbox, keep cold emails out of spam and decide how many you can send.",
    body: `Gmail and Outlook watch how many emails a new address sends to strangers. Too many too fast and everything goes to spam, and the domain can be blocked.

## What AdxLead does
- A new mailbox starts with a few emails a day and grows over two to four weeks.
- Each mailbox has a daily limit, usually 30 to 50 cold emails.
- Emails go out on weekdays in the prospect's morning, one by one.
- If more than 5% of emails bounce, that mailbox pauses and you get an alert.

## Sending more
Add more mailboxes. Ten mailboxes at 40 a day is 400 cold emails a day, each one sent at a safe pace.`,
  },
];

export const FEATURES = [
  { id: "find", title: "Find leads", text: "Searches Google Maps, job boards, hiring threads and funding news for the buyers you describe. Every company is saved once, so the same business is never found twice.", points: ["Google Maps by business type and city", "Job boards by role and country", "Funding news and hiring threads", "Import your own CSV"] },
  { id: "audit", title: "Check each one", text: "Opens each website and records what it finds: speed on a phone, HTTPS, booking, chat, analytics. For developer services it reads the job post instead and notes the role and tech stack.", points: ["A short report the lead can open", "Contact email found on their own site", "Mail check on the domain before sending", "Fit and decision-maker worked out"] },
  { id: "write", title: "Write the emails", text: "Writes a first email and follow-ups built on what it found. A second AI checks every email for made-up numbers, foreign links and banned phrases before it can go.", points: ["Four emails, then a gentle nurture", "Your banned phrases are never used", "Weak drafts are rewritten or held for you", "Your first emails wait for your approval"] },
  { id: "send", title: "Send safely", text: "Sends from your own mailboxes, one by one, in the prospect's morning on weekdays. New mailboxes warm up slowly and pause themselves if too many emails bounce.", points: ["Several mailboxes, each with its own limit", "SPF, DKIM and DMARC checked daily", "Unsubscribe link and postal address in every email", "Links on your own domain"] },
  { id: "reply", title: "Handle replies", text: "Reads every reply and sorts it: interested, question, later, not interested, unsubscribe. Simple questions get an answer from your facts; anything sensitive comes to you.", points: ["Replies come from your hot leads email", "Contracts, refunds and prices always go to you", "Later means a reminder, not a lost lead", "Unsubscribes stop every campaign for that person"] },
  { id: "close", title: "Send proposals and get paid", text: "Builds a proposal from your price list with every discount shown, adds a payment link, and follows up. When it's paid, the deal is marked won.", points: ["Razorpay, Stripe, a payment link or bank transfer", "Monthly and yearly subscriptions", "You press Send on every proposal", "Clients can join your Mailchimp or Brevo list"] },
];

/** The inbound agent: people who contact the business first (website forms, ad forms, email inquiries). */
export const INBOUND_FEATURES = [
  { id: "capture", title: "Catch every inbound lead", text: "Each campaign gets a capture link for your website form, plus connections for Zapier, Make or n8n, Google Ads lead forms, a Google Sheet and HubSpot forms. Point an inbox at a campaign and new senders become leads too.", points: ["Website forms and ad lead forms", "Incoming email inquiries", "Form answers, UTM tags and ad name kept with the lead", "Duplicates and vendor pitches ignored"] },
  { id: "qualify", title: "Reply and qualify in minutes", text: "AdxLead reads what the person asked, scores how well they fit, and writes a first answer from your own facts that moves them to the next step: a price, a call, a visit or a booking.", points: ["Answered in minutes, not days", "The first 10 replies of a campaign wait for your approval", "Fake and suspicious form entries held, not answered", "A fit score on every lead"] },
  { id: "follow", title: "Answer questions and objections", text: "Questions about price, timing or scope get an answer from what you've written down. Anything about contracts, NDAs, refunds or custom prices comes to you with a note, never an automatic reply.", points: ["Every reply answered in the same thread", "Your booking page or your own booking link", "Sensitive questions always go to you", "Your rules for what it may say"] },
  { id: "inbound-close", title: "Proposal and payment link", text: "When a request clearly matches one item on your price list, the proposal is drafted for you to send. Turn on Direct proposal and it goes out at list price without waiting.", points: ["Built from your own price list", "Stripe, Razorpay, a payment link or bank transfer", "Follow-ups until it's paid", "Won when the payment arrives"] },
];

const PRICED = generated.plans.filter((p) => p.price_usd > 0);
const FROM_USD = Math.min(...PRICED.map((p) => p.price_usd));
const FROM_INR = Math.min(...PRICED.map((p) => p.price_inr || Infinity));

export const FAQ: [string, string][] = [
  ["What is AdxLead?", "AdxLead is an AI sales agent for agencies and B2B service businesses. Its outbound agent finds businesses that need what you sell and emails them from your own mailbox. Its inbound agent answers people who contact you through your website or email. Both follow up, sort replies and send your proposal with a payment link."],
  ["What is the best affordable AI sales agent for outbound and inbound leads?", `That depends on your volume and budget. AdxLead is built for agencies and small B2B teams: one monthly plan from $${FROM_USD} (₹${FROM_INR.toLocaleString("en-IN")} in India) covers finding leads, cold email, inbound replies, proposals and payment links, with approval mode on by default. Enterprise AI SDRs usually sell yearly contracts in the thousands of dollars a month.`],
  ["How much does AdxLead cost?", `Plans start at $${FROM_USD} a month (₹${FROM_INR.toLocaleString("en-IN")} in India), with AI included in every plan. Dollars are paid with Stripe, rupees with Razorpay. See the pricing page for what each plan includes.`],
  ["How fast does it answer inbound leads?", "A website or ad form lead is usually answered within minutes. While a campaign is new, its first 10 replies wait for you to approve them, so the first answers go out when you press Send."],
  ["Will it email people without asking me?", "Not until you allow it. New campaigns start in approval mode: every email waits for you to approve, edit or skip it. You can turn on autopilot when you trust what it writes, and pause everything with one switch."],
  ["Which address do the emails come from?", "Your own mailboxes. You connect them once, and replies land in your inbox as well as in AdxLead."],
  ["Where do the leads and emails come from?", "Public sources: Google Maps, job boards, hiring threads, funding news and the company's own website, plus any list you import. Email addresses are never guessed."],
  ["Do I need AI keys or technical skills?", "No. AI is included in every plan. You need a mailbox and access to your domain's DNS settings, and the help guides walk through both."],
  ["Is there a free trial?", "Yes. Sign up with your business email and confirm it: your 14-day trial starts at once, with no credit card. It includes up to 100 leads, 100 cold emails in total, and your first 30 emails written and sent for you. After that you approve each email until you choose a plan."],
  ["Is this legal?", "AdxLead is built for B2B outreach with an unsubscribe link and your postal address in every email, and it stops when someone opts out. Rules differ by country, so check what applies to you."],
];
