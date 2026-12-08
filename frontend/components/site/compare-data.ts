/** Comparison pages. Facts about other products come only from their own public pages, checked on CHECKED
 *  (linked on each page). Where a vendor publishes no price, the page says so instead of guessing. */
import { CHECKED } from "./stack-compare";

export type Compare = {
  slug: string; name: string; title: string; description: string; h1: string; intro: string;
  them: string; rows: [string, string, string][]; sources: [string, string][];
  sections: { h2: string; paras: string[] }[]; faq: [string, string][];
};

export { CHECKED };

export const COMPARES: Compare[] = [
  {
    slug: "adxlead-vs-11x", name: "11x",
    title: "11x.ai alternative: AdxLead vs 11x pricing",
    description: "Compare AdxLead and 11x Alice: monthly plans from $49 vs yearly contracts from $36,000, your own mailboxes, inbound replies and payment links included.",
    h1: "AdxLead vs 11x: an affordable 11x.ai alternative for agencies",
    intro: "11x builds AI digital workers for mid-market and enterprise sales teams. AdxLead is an AI sales agent for agencies and small B2B teams, with monthly plans, your own mailboxes, and inbound replies and payment links in the same plan.",
    them: "11x Alice",
    rows: [
      ["Starting price", "$49 a month, or ₹1,999 in India", "From $36,000 a year for Alice Growth"],
      ["Billing", "Monthly, cancel any time", "Billed yearly; longer terms on higher plans"],
      ["New prospects a month", "500, 1,500 or 5,000 by plan", "2,000 on Growth, 5,000 on Pro"],
      ["Sending mailboxes", "Your own mailboxes", "Gmail mailboxes managed by 11x"],
      ["Inbound leads", "Included: forms and email answered and qualified", "Julian, a separate product priced separately"],
      ["Proposals and payment links", "Included, with your Stripe or Razorpay account", "Not listed on the Alice pricing page"],
      ["Approval before sending", "On by default for new campaigns", "Ask 11x"],
      ["Free trial", "14 days, no card", "Not listed on the pricing page"],
    ],
    sources: [["11x Alice pricing", "https://11x.ai/products/alice/pricing"], ["11x pricing overview", "https://docs.11x.ai/help-center/overview/11x-pricing-overview"]],
    sections: [
      { h2: "11x pricing in short", paras: [
        "11x publishes a starting price for Alice, its outbound worker: the Growth plan starts at $36,000 a year, billed yearly, for up to 5 users and 2,000 new prospects a month, with managed Gmail mailboxes. Pro and Enterprise are quoted. Julian, its inbound phone and chat worker, is priced separately.",
        "That is built for a sales team replacing or adding SDR headcount. If you are an agency or a small B2B team, a yearly commitment of that size is often the whole sales budget.",
      ] },
      { h2: "Where AdxLead is different", paras: [
        "AdxLead plans are monthly: $49, $149 or $399 a month, or ₹1,999 to ₹16,999 in India with Razorpay. Each plan covers finding leads, writing and sending cold email, answering inbound leads, and sending proposals with payment links.",
        "Emails go from your own mailboxes, so replies land in your inbox and your domain reputation stays yours. Every new campaign starts in approval mode, and contracts, refunds and custom prices always come to you.",
      ] },
      { h2: "When 11x may be the better fit", paras: [
        "If you run a larger sales team that wants managed mailboxes, phone and chat agents and an enterprise contract with custom integrations, 11x is built for that. AdxLead is built for teams that want to start small, keep their own mailboxes and close the deal in the same tool.",
      ] },
    ],
    faq: [
      ["How much does 11x cost?", "11x lists Alice Growth from $36,000 a year, billed yearly, on its pricing page. Pro and Enterprise are quoted, and Julian (inbound) is priced separately."],
      ["Is AdxLead a cheaper alternative to 11x?", "AdxLead plans are $49, $149 or $399 a month, billed monthly, with outbound, inbound, proposals and payment links included. It is built for agencies and small teams rather than enterprise sales teams."],
      ["Does AdxLead use its own mailboxes like 11x?", "No. AdxLead sends from mailboxes you connect, such as Google Workspace or Zoho, so replies and reputation stay with you."],
    ],
  },
  {
    slug: "adxlead-vs-artisan", name: "Artisan",
    title: "Artisan Ava alternative: AdxLead vs Artisan AI",
    description: "Compare AdxLead with Artisan's Ava: published monthly prices from $49, outbound and inbound sales in one plan, your own mailboxes and payment links built in.",
    h1: "AdxLead vs Artisan: an Artisan Ava alternative with published prices",
    intro: "Artisan sells Ava, an AI BDR for outbound. AdxLead is an AI sales agent for agencies and small B2B teams that covers outbound, inbound replies, proposals and payment links, with prices you can read before you talk to anyone.",
    them: "Artisan (Ava)",
    rows: [
      ["Starting price", "$49 a month, or ₹1,999 in India", "Not published; price on request"],
      ["Billing", "Monthly, cancel any time", "Quoted by Artisan"],
      ["Outbound prospecting", "Google Maps, job boards, hiring and funding news, your own list", "Included"],
      ["Inbound leads", "Included: forms and email answered and qualified", "Ask Artisan"],
      ["Proposals and payment links", "Included, with your Stripe or Razorpay account", "Ask Artisan"],
      ["Approval before sending", "On by default for new campaigns", "Available, per Artisan's site"],
      ["Free trial", "14 days, no card", "Ask Artisan"],
    ],
    sources: [["Artisan pricing", "https://www.artisan.co/pricing"]],
    sections: [
      { h2: "Artisan pricing in short", paras: [
        `When we checked on ${CHECKED}, Artisan's pricing page showed plans sized by the number of leads contacted, with prices on request. We don't repeat third-party estimates here; ask Artisan for a quote that matches your volume.`,
      ] },
      { h2: "Where AdxLead is different", paras: [
        "AdxLead's prices are on the pricing page: $49, $149 or $399 a month, or ₹1,999 to ₹16,999 in India. You can start a 14-day trial with a business email, without a call or a card.",
        "One plan covers both directions of sales: the outbound agent finds and emails new buyers, and the inbound agent answers people who fill in your form or email you. Both end with a proposal and a payment link to your own Stripe or Razorpay account.",
        "Both tools let you approve outreach first; in AdxLead it is on by default for every new campaign. Emails go from your own mailboxes, and email addresses are only taken from the company's own website or a public listing, never guessed.",
      ] },
      { h2: "When Artisan may be the better fit", paras: [
        "If you want a vendor-led setup with a sales process, a single AI BDR focused on outbound and a quote for a larger team, talk to Artisan. If you want to start this week at a known monthly price and close deals in the same tool, try AdxLead.",
      ] },
    ],
    faq: [
      ["How much does Artisan cost?", `Artisan did not publish Ava's prices when we checked on ${CHECKED}; plans are quoted by their sales team.`],
      ["Is AdxLead a cheaper alternative to Artisan AI?", "AdxLead's plans are published: $49, $149 or $399 a month, with outbound, inbound, proposals and payment links included. Compare that with the quote Artisan gives you for the same volume."],
      ["Can I try AdxLead without a sales call?", "Yes. Sign up with your business email and the 14-day trial starts when you confirm it. No card is needed."],
    ],
  },
  {
    slug: "adxlead-vs-apollo-instantly", name: "Apollo + Instantly",
    title: "Apollo + Instantly alternative for agencies",
    description: "Compare AdxLead with an Apollo + Instantly stack: one AI sales agent for leads, cold email, inbound replies, proposals and payment links, from $49 a month.",
    h1: "AdxLead vs Apollo + Instantly: one AI sales agent instead of a stack",
    intro: "Apollo finds contacts and Instantly sends cold email; most teams then add a CRM, a booking tool and a payment provider. AdxLead does the whole path in one tool, from finding the lead to the payment link, for agencies and small B2B teams.",
    them: "Apollo + Instantly",
    rows: [
      ["Price", "$49, $149 or $399 a month", "Apollo Basic from $49 a seat a month (billed yearly) + Instantly Growth $47 a month, before a CRM"],
      ["Where leads come from", "Google Maps, job boards, hiring and funding news, your own list", "Apollo's contact database"],
      ["Email addresses", "Only addresses published on the company's own site or a public listing", "Database records"],
      ["Sending", "Your own mailboxes, paced, in each lead's morning", "Your own mailboxes (Instantly)"],
      ["Inbound leads", "Included: forms and email answered and qualified", "Not covered by these two tools"],
      ["Proposals and payment links", "Included, with Stripe or Razorpay", "Separate tools"],
      ["Rupee billing", "Yes, with Razorpay", "No"],
    ],
    sources: [["Apollo pricing", "https://www.apollo.io/pricing"], ["Instantly pricing", "https://instantly.ai/pricing"]],
    sections: [
      { h2: "What the stack costs", paras: [
        "On their own pricing pages, Apollo's Basic plan is $49 a seat a month billed yearly, and Instantly's Growth outreach plan is $47 a month for 5,000 emails and 1,000 uploaded contacts. That is about $96 a month for one person before you add a CRM, a booking tool or more seats. Both are good tools; the cost is in the handovers between them.",
      ] },
      { h2: "All-in-one AI sales agent software", paras: [
        "AdxLead finds the companies, checks each website or job post for a sign of need, finds a real email address on the company's own site, writes the email, sends it from your mailbox and sorts the reply. When someone fills in your website form, the inbound agent answers them too. Proposals and payment links come at the end of both.",
        "Because it is one pipeline, reports show which source brings replies, meetings and paid deals, without exporting anything.",
      ] },
      { h2: "When the stack may be the better fit", paras: [
        "If you need a large contact database with filters by job title across many countries, or you send very high volumes from dozens of mailboxes, Apollo and Instantly are built for that. AdxLead is built for teams that want fewer, better-targeted emails and the whole sale in one place.",
      ] },
    ],
    faq: [
      ["Is AdxLead an alternative to Apollo and Instantly?", "For agencies and small B2B teams, yes: it finds leads, sends cold email from your mailboxes, answers inbound leads and sends proposals with payment links in one plan. It does not have a contact database like Apollo's; it finds companies from Google Maps, job boards and news."],
      ["How much do Apollo and Instantly cost together?", "On their pricing pages, Apollo Basic is $49 a seat a month billed yearly and Instantly Growth is $47 a month, so about $96 a month for one person before a CRM."],
      ["Can I import my Apollo list into AdxLead?", "Yes. Import a CSV and AdxLead checks each company, finds a published address on its own website and writes to it."],
    ],
  },
];
