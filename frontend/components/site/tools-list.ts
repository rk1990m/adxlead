/** The free tools on the public site. Each runs without sign-in against /api/v1/public/tools/*. */
export const TOOLS = [
  { slug: "dmarc-checker", name: "SPF, DKIM and DMARC checker", menu: "SPF, DKIM, DMARC checker",
    summary: "See whether your domain is set up to send email, and get the exact records to add if it isn't." },
  { slug: "blacklist-checker", name: "Domain and IP blacklist checker", menu: "Blacklist checker",
    summary: "Check your domain, website and mail server against public spam blocklists." },
  { slug: "email-spam-checker", name: "Email spam checker", menu: "Email spam checker",
    summary: "Paste a cold email to find the words, links and habits that send it to spam, before you send it." },
  { slug: "website-audit", name: "Free website audit", menu: "Website audit",
    summary: "18 quick checks on any homepage: security, speed, mobile, Google basics and how visitors get in touch." },
  { slug: "sales-roi-calculator", name: "Sales ROI calculator", menu: "Sales ROI calculator",
    summary: "Work out what slow inbound replies cost you and what an outbound pipeline could be worth, with your own numbers." },
  { slug: "sales-email-generator", name: "Sales email and inbound reply generator", menu: "Sales email generator",
    summary: "Write a spam-safe first cold email, a reply to an inbound lead and a proposal outline from what you sell." },
] as const;
