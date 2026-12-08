/** Glossary (/glossary): short, plain definitions with links to the product and tools. */
export type Term = { slug: string; term: string; question?: string; short: string; description: string; sections: { h2: string; paras: string[] }[]; faq: [string, string][]; links: [string, string][] };

export const TERMS: Term[] = [
  {
    slug: "speed-to-lead", term: "Speed to lead",
    short: "The time between a lead contacting you and your first useful reply.",
    description: "Speed to lead is the time from an inbound lead's form or email to your first useful reply. What it is, why it matters for B2B sales and how to shorten it.",
    sections: [
      { h2: "What speed to lead means", paras: ["Speed to lead is how long a person waits between contacting your business, through a form, an ad lead form or an email, and getting a first useful reply from you. Useful matters: an automatic 'we received your message' email doesn't count, because it doesn't move the conversation forward.", "It's usually measured in minutes for inbound leads. A team that answers within minutes during the day and the next morning at night has a very different speed to lead from one that answers 'when someone gets to it'."] },
      { h2: "Why it matters", paras: ["People who contact you are usually comparing options at the same moment. The first business to answer with something relevant has an advantage that's hard to win back later. A slow answer doesn't lose every lead, but across a year the effect adds up, and inbound leads are the most expensive ones to lose because you already paid to attract them."] },
      { h2: "How to measure it", paras: ["Take the leads from the last month. For each, note when they contacted you and when the first real reply went out. Look at the median and at the slowest quarter: the slow ones usually arrive out of hours or on busy days."] },
      { h2: "How to shorten it", paras: ["Catch every lead in one place, so none sit in an inbox nobody watches. Write a first answer that a system can send from your own facts, with one question that moves toward a price or a call. Send anything about contracts, refunds or custom prices to a person. And look at the time each answer took, every week."] },
    ],
    faq: [["What is a good speed to lead?", "Within minutes for form and ad leads is a strong target. The aim is a useful first answer, not just an acknowledgement."], ["Does speed to lead apply to cold email?", "Not to the first email, but it applies to replies: answer interested replies the same day."]],
    links: [["Inbound sales agent", "/inbound-sales-agent"], ["Sales ROI calculator", "/tools/sales-roi-calculator"], ["Inbound forms to proposals", "/blog/inbound-forms-to-proposals"]],
  },
  {
    slug: "ai-sdr", term: "AI SDR", question: "What is an AI SDR?",
    short: "Software that does the prospecting work of a sales development rep.",
    description: "An AI SDR is software that does a sales rep's prospecting: finding leads, writing first emails, following up and sorting replies. How it works and its limits.",
    sections: [
      { h2: "What an AI SDR is", paras: ["A sales development representative (SDR) finds potential customers, starts conversations and hands interested ones to someone who closes. An AI SDR is software that does the same work: it finds companies that fit, researches each one, writes and sends the first emails and follow-ups, and sorts the replies."] },
      { h2: "What it does well", paras: ["Volume and consistency. It can research and write to hundreds of companies a week without getting tired, follow up exactly on time and never forget a lead. It's good at the repetitive part of prospecting."] },
      { h2: "Where it needs a human", paras: ["Judgement. An AI SDR can write something confident and wrong, promise what you don't offer, or answer a contract question it shouldn't. That's why approval mode, checks for invented facts and a rule that sensitive replies go to a person matter more than the AI model itself."] },
      { h2: "AI SDR vs AI sales agent", paras: ["An AI SDR usually stops at the booked meeting. An AI sales agent can go further: answer inbound leads, send the proposal and the payment link, and follow up until the deal is paid."] },
    ],
    faq: [["Does an AI SDR replace a human SDR?", "It replaces much of the repetitive work. You still need someone to approve, handle sensitive conversations and close."]],
    links: [["Outbound sales agent", "/outbound-sales-agent"], ["Approval mode vs autopilot", "/blog/approval-mode-vs-autopilot"], ["Compare AI sales tools", "/compare"]],
  },
  {
    slug: "email-deliverability", term: "Email deliverability",
    short: "Whether your emails reach the inbox rather than spam or nowhere.",
    description: "Email deliverability is whether your emails land in the inbox, the spam folder or nowhere. What affects it for cold email and how to check and improve yours.",
    sections: [
      { h2: "What deliverability means", paras: ["Delivered means the receiving server accepted your email. Deliverability is the bigger question: did it reach the inbox, or the spam folder, or was it rejected? For cold email, the difference between the inbox and spam is the difference between a reply and silence."] },
      { h2: "What affects it", paras: ["Your domain's setup (SPF, DKIM and DMARC), your sending reputation (bounces, spam complaints, sending patterns), the content (spammy words, many links, images) and who you send to (real, published addresses versus guessed or bought ones)."] },
      { h2: "How to improve it", paras: ["Set up SPF, DKIM and DMARC. Send cold email from a separate domain and warm new mailboxes up slowly. Only email addresses the company publishes. Keep emails short and plain. Stop a mailbox when bounces rise. And watch your spam rate with Google Postmaster Tools."] },
    ],
    faq: [["How do I check my deliverability?", "Check your DNS records, check your domain against blocklists, and send test emails to your own Gmail and Outlook inboxes to see where they land."]],
    links: [["SPF, DKIM and DMARC checker", "/tools/dmarc-checker"], ["Blacklist checker", "/tools/blacklist-checker"], ["Google Postmaster Tools", "/blog/google-postmaster-tools"]],
  },
  {
    slug: "inbound-lead-qualification", term: "Inbound lead qualification",
    short: "Working out how well a person who contacted you fits what you sell.",
    description: "Inbound lead qualification is deciding how well a person who contacted you fits what you sell and how soon they'll buy. A simple framework and what to automate.",
    sections: [
      { h2: "What it means", paras: ["Inbound lead qualification is the step after a lead contacts you: deciding how well they fit, how clear their need is, how soon they want it and whether you sell what they need. It tells you where to spend your time first."] },
      { h2: "A simple framework", paras: ["Four questions cover most of it: who they are (company, size, role), what they need (how clear and how big), when they want it, and whether it matches what you sell. Most of the answers are in what they wrote and where they came from; you don't need a long form."] },
      { h2: "What to automate", paras: ["Scoring and the first reply can be automated from your own facts. Filtering out spam and fake form entries should be automatic. Decisions about price, contracts and custom work should stay with a person. And never drop a low-scoring inbound lead without a polite answer: they found you."] },
    ],
    faq: [["Should I use a long qualification form?", "Usually not. Long forms lose leads. Ask one or two questions in the first reply instead."]],
    links: [["Inbound sales agent", "/inbound-sales-agent"], ["Handling objections", "/blog/inbound-objections-pricing-nda-scope"], ["Sales ROI calculator", "/tools/sales-roi-calculator"]],
  },
  {
    slug: "sales-closure-rate", term: "Sales closure rate",
    short: "The share of qualified opportunities that become paying clients.",
    description: "Sales closure rate (close rate) is the share of opportunities that become paying clients. How to calculate it, what changes it and why the proposal step matters.",
    sections: [
      { h2: "What it is", paras: ["Your closure rate, or close rate, is the share of opportunities that become paying clients. Define 'opportunity' once and keep it: for example, a lead who agreed to see a proposal. Then closure rate = clients won ÷ opportunities, over the same period."] },
      { h2: "What changes it", paras: ["Who you talk to (better-fitting leads close more), how fast you follow up, how clear the proposal is, and how easy it is to pay. Many deals are lost not on price but in the gaps: a slow proposal, an invoice that needs chasing, a question that waited three days for an answer."] },
      { h2: "How to improve it", paras: ["Answer interested replies the same day. Send the proposal within a day of the yes, with the payment link inside it. Follow up a few times, politely, then close. And look at why lost deals were lost, so you can fix the pattern rather than each deal."] },
    ],
    faq: [["What is a good close rate?", "It varies a lot by industry, price and how you define an opportunity. Compare yourself with your own past months rather than with other people's numbers."]],
    links: [["Proposals and payments", "/proposal-and-payments"], ["Cold email to payment link", "/blog/cold-email-to-payment-link"], ["Sales ROI calculator", "/tools/sales-roi-calculator"]],
  },
  {
    slug: "dmarc-alignment", term: "DMARC alignment", question: "What is DMARC alignment?",
    short: "Whether the domain in your From address matches the domain SPF or DKIM checked.",
    description: "DMARC alignment means the domain in your From address matches the domain checked by SPF or DKIM. What relaxed and strict alignment mean and how to fix failures.",
    sections: [
      { h2: "What alignment means", paras: ["DMARC doesn't only ask whether SPF or DKIM passed. It asks whether they passed for the same domain your reader sees in the From address. That match is called alignment. An email can pass SPF for your email provider's domain and still fail DMARC because that domain isn't yours."] },
      { h2: "Relaxed and strict", paras: ["Relaxed alignment (the default) accepts a subdomain: mail.example.com aligns with example.com. Strict alignment needs an exact match. Most senders use relaxed."] },
      { h2: "How to fix alignment failures", paras: ["Turn on DKIM signing with your own domain in your email provider (Google Workspace, Zoho and others all support it), and make sure your SPF record includes the services that send as you. DMARC passes when either SPF or DKIM passes and aligns; DKIM is usually the easier one to get aligned."] },
    ],
    faq: [["Do I need both SPF and DKIM aligned?", "No. DMARC passes if either one passes and aligns. Aligned DKIM is the most reliable."]],
    links: [["SPF, DKIM and DMARC checker", "/tools/dmarc-checker"], ["What is DMARC?", "/blog/what-is-dmarc"], ["Set up SPF, DKIM and DMARC", "/help/spf-dkim-dmarc"]],
  },
];
