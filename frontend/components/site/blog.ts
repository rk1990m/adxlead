export type Post = { slug: string; title: string; description: string; date: string; minutes: number; body: string;
  /** Short label on the cover, e.g. "Outbound playbook". */ kicker?: string; faq?: [string, string][];
  /** Shorter title for search results (<= 60 chars) when the headline is long. */ seo?: string };

// Blog posts. Body uses the same simple markdown as the help guides (## / ### headings, - lists, 1. steps,
// `code`, [links](/path), "> " quoted emails with \\n for line breaks). Facts only: no invented numbers or clients.
export const POSTS: Post[] = [
  {
    slug: "cold-email-follow-up",
    title: "Cold email follow-up: how many, how often and what to write",
    description: "When to send a follow-up to a cold email, how many to send, and four follow-up email templates you can adapt, with what to avoid.",
    date: "2026-12-06",
    minutes: 7,
    body: `Most replies to cold email don't come from the first message. People are busy, your email arrived at a bad moment, or they meant to answer and forgot. A short, polite follow-up gives them a second chance, and it's often the one they answer.

This guide covers how many follow-ups to send, how far apart, and what to put in each one.

## How many follow-ups to send
Two or three follow-ups after the first email is a sensible range: three or four emails in total. AdxLead sends two by default. After that, stop. More emails rarely change a "no" into a "yes", and each extra one raises the chance of a spam report, which hurts every email you send afterwards.

If someone answers at any point, even with "not now", the sequence stops and you reply as a person.

## How far apart
Leave more time between each email than the last:
- Follow-up 1: two or three working days after the first email
- Follow-up 2: about four days later
- Follow-up 3 (the last one): about a week later

Send on working days, in the morning of the reader's time zone. An email that arrives at 3 a.m. their time sits under everything that arrives before they wake up.

## Reply in the same thread
Send follow-ups as replies to your first email, with the same subject. The reader sees the whole conversation in one place and doesn't have to remember who you are. A new subject line on every email looks like a new campaign.

## Four follow-up email templates
Change the words to sound like you. The point of each one is what it does, not the exact wording.

### Follow-up 1: the short nudge
Keep it to two or three lines. Don't repeat your whole pitch.

> Hi Priya,\\n\\nBringing this back to the top of your inbox in case it got buried. Is missed after-hours calls something you're working on at Acme Dental this quarter?\\n\\nSam

### Follow-up 2: add something useful
Give them a new reason to reply: one thing you noticed, a short idea, or an answer to a question they're likely to have.

> Hi Priya,\\n\\nOne thing I noticed: your booking page asks patients to call during office hours, so anyone looking in the evening has to wait until the next day. Happy to show you how other clinics handle that, if it's useful.\\n\\nSam

### Follow-up 3: ask about the right person
Sometimes you've written to someone who doesn't own the problem.

> Hi Priya,\\n\\nIf front-desk tools aren't on your plate, who would be the right person to speak to? I'll write to them instead.\\n\\nSam

### The last email: close the loop
Say this is the last email, and make "no" an easy answer. This email often gets replies, because it's easy to answer.

> Hi Priya,\\n\\nI haven't heard back, so I'll assume the timing isn't right and won't write again. If it ever becomes a priority, just reply to this email.\\n\\nSam

## What to avoid
- "Just checking in" on its own. It asks the reader to do the work of remembering why you wrote.
- Guilt ("I've emailed you three times"). It never helps.
- Fake urgency or discounts that expire tomorrow. Readers and spam filters both notice.
- Attachments and lots of links. One link at most; none is often better.
- Following up after someone has said no or asked you to stop. Stop straight away.

Every cold email, follow-ups included, should have a way to opt out, such as "Not interested? Reply 'no' and I won't write again." It's required by laws such as CAN-SPAM in the US, and it lowers spam complaints everywhere.

## Check before you send
Paste your follow-ups into our free [email spam checker](/tools/email-spam-checker) to catch spammy words, too many links or a missing opt-out line. And make sure the domain you send from passes the [SPF, DKIM and DMARC checker](/tools/dmarc-checker): the best follow-up does nothing if it lands in spam.

## Doing this for hundreds of leads
Writing and timing follow-ups by hand works for ten leads, not for three hundred. [AdxLead](/features) writes each follow-up for the person it's going to, sends it in the same thread in their morning, and stops the moment they reply.`,
  },
  {
    slug: "what-is-dmarc",
    title: "What is DMARC? SPF, DKIM and DMARC explained simply",
    description: "What DMARC, SPF and DKIM are, how they work together, which records to add, and why Gmail and Yahoo now expect them from senders.",
    date: "2026-12-06",
    minutes: 6,
    body: `If you send email from your own domain, three DNS records decide whether Gmail, Outlook and Yahoo trust it: SPF, DKIM and DMARC. Without them, your email is easy to fake, so inboxes treat it with suspicion and much of it ends up in spam.

Here's what each one does, in plain words.

## SPF: who is allowed to send
SPF (Sender Policy Framework) is a TXT record on your domain that lists the services allowed to send email for it, such as Google Workspace, Zoho or Microsoft 365.

A typical SPF record for Google Workspace looks like this:

\`v=spf1 include:_spf.google.com ~all\`

Two rules trip people up:
- A domain may have only one SPF record. If you add a second one for a new tool, inboxes ignore both. Merge them into one record instead.
- Never end it with \`+all\`. That tells inboxes anyone in the world may send as you.

## DKIM: a signature on every email
DKIM (DomainKeys Identified Mail) adds a hidden signature to each email you send. A public key published in your DNS lets the receiving inbox check that the email really came from your domain and wasn't changed on the way.

You don't write the DKIM record yourself. You turn DKIM on in your email provider's admin, it gives you a record, and you add that record to your DNS. Each key has a name called a selector, such as \`google\` or \`s1\`, so the record lives at an address like \`google._domainkey.yourdomain.com\`.

## DMARC: what to do when checks fail
DMARC (Domain-based Message Authentication, Reporting and Conformance) ties SPF and DKIM together. It tells inboxes two things:

1. What to do with an email that claims to be from your domain but fails the checks: nothing (\`p=none\`), send it to spam (\`p=quarantine\`) or reject it (\`p=reject\`).
2. Where to send reports about the email they see from your domain.

DMARC also checks alignment: the domain in the From address must match the domain that passed SPF or DKIM. That's what stops someone from passing SPF with their own domain while showing yours in the From line.

A safe first DMARC record looks like this, added as a TXT record with the host \`_dmarc\`:

\`v=DMARC1; p=none; rua=mailto:dmarc@yourdomain.com\`

With \`p=none\` nothing is blocked; you just start receiving reports. Once the reports show only your own services sending for your domain, move to \`p=quarantine\`, and later \`p=reject\` if you want the strongest protection.

## Why this matters more now
Since 2024, Gmail and Yahoo require senders to authenticate their email. Everyone sending to Gmail needs SPF or DKIM. Senders of more than 5,000 emails a day to Gmail need all three, with DMARC at least at \`p=none\`, plus an easy way to unsubscribe from marketing email and a spam complaint rate kept low.

Even if you send far less, setting up all three is the simplest thing you can do to stay out of spam.

## How the three work together
Think of a letter. SPF is the list of post offices allowed to send letters for you. DKIM is your signature on the letter. DMARC is your instruction to the receiver about letters that come from the wrong post office or without your signature, and a request to tell you about them.

## Check your domain in a minute
Our free [SPF, DKIM and DMARC checker](/tools/dmarc-checker) reads all three records, shows what's missing and gives you the exact record to add. If DKIM shows as not found, type your provider's selector into the checker. For step-by-step setup, see [Set up SPF, DKIM and DMARC](/help/spf-dkim-dmarc).

## Before you send cold email
Many teams send cold email from a second domain (for example getyourbrand.com) so their main domain stays safe. Set up SPF, DKIM and DMARC on that domain too, wait a day for the records to spread, and start with a few emails a day. [AdxLead](/features) checks these records on every mailbox you connect, every day, and slows sending until they're right.`,
  },
  {
    slug: "google-postmaster-tools",
    title: "Google Postmaster Tools: setup and what it shows (2026)",
    description: "What Google Postmaster Tools is, how to verify your domain, what the Compliance status dashboard and spam rate mean, and why reputation scores are gone.",
    date: "2026-12-06",
    minutes: 6,
    body: `Google Postmaster Tools is Google's free dashboard for anyone who sends email to Gmail addresses. It's the only place where Gmail tells you how many of its users marked your email as spam, and whether your domain meets its sender rules.

## What changed: no more reputation scores
For years, the best-known part of Postmaster Tools was its Domain and IP Reputation charts, which rated senders High, Medium, Low or Bad. Google has retired those charts in the new version of Postmaster Tools (v2), saying reputation was only one of many factors in deliverability and was slow to reflect changes.

In their place, the Compliance status dashboard shows whether your domain meets Gmail's sender guidelines, requirement by requirement.

## What Postmaster Tools shows now
- **Compliance status:** a pass or "needs work" view of SPF and DKIM, From address alignment, DMARC, encryption, DNS records, your user-reported spam rate and unsubscribe handling. It also includes a Deliverability analysis tool with recommendations for your domain.
- **Spam rate:** the share of your email that Gmail users reported as spam.
- **Authentication:** how much of your email passed SPF, DKIM and DMARC.
- **Encryption:** how much of your email was sent over an encrypted connection.
- **Delivery errors:** email Gmail rejected or delayed, and why.
- **Feedback loop:** spam reports by campaign, for senders who add the feedback loop header.

Compliance status covers your main domain, not separate subdomains, and it uses a rolling average over several days. When you fix something, expect the dashboard to catch up within a day or more, not instantly.

## How to set it up
1. Go to postmaster.google.com and sign in with a Google account.
2. Add your sending domain, the one in your From address.
3. Google gives you a TXT record. Add it to your DNS where your domain is managed (GoDaddy, BigRock, Cloudflare, Hostinger and so on).
4. Go back to Postmaster Tools and verify. DNS changes can take a few minutes to a few hours to show.

If you send cold email from a separate domain, add that domain too. That's the one whose numbers matter for your outreach.

## Why you might see no data
Postmaster Tools only shows data once you send a fair amount of email to Gmail users every day. A new domain, or a sender writing to a few dozen people a day, may see empty charts. That's normal and doesn't mean anything is wrong. Compliance status can still help you check your setup.

## The number to watch: spam rate
Google asks senders to keep their user-reported spam rate below 0.3%, and recommends staying under 0.1%. A rate above that can send more of your email to spam, and for bulk senders it can stop Google from helping with delivery problems.

Ways to keep it low:
- Email people who are likely to care: a specific reason to write to each company beats a big list.
- Make it easy to say no. A clear opt-out line means people reply "no" instead of pressing "Report spam".
- Stop writing to anyone who doesn't reply after a few emails, and straight away to anyone who asks.
- Remove addresses that bounce.

## Check the basics first
Before Postmaster Tools has any data, you can check the same technical requirements yourself. Our free [SPF, DKIM and DMARC checker](/tools/dmarc-checker) shows missing records and the exact ones to add, and the [blacklist checker](/tools/blacklist-checker) shows whether your domain or mail server is on a public spam list. For why these records matter, read [What is DMARC?](/blog/what-is-dmarc)`,
  },
  {
    slug: "cold-email-to-payment-link",
    title: "From first cold email to payment link: the outbound closure playbook",
    seo: "Cold email to payment link: outbound closure playbook",
    description: "An outbound playbook for agencies: pick buyers with a reason to talk, write the first email, follow up, handle the yes and send a proposal with a payment link.",
    date: "2026-12-08",
    minutes: 13,
    kicker: "Outbound playbook",
    faq: [
      ["How long does it take to go from a cold email to a paid deal?", "It depends on the price and the buyer. For a small service with a clear price, a few weeks from first email to payment is common; for larger projects it takes longer. What you can control is the gaps: answer replies the same day and send the proposal within a day of the yes."],
      ["Should a cold email include the price?", "Usually not in the first email. Ask a question first. Share a price when they reply, ideally as a range or a clear package, and put the exact figure in the proposal."],
      ["When should I send the payment link?", "Inside the proposal, once they have agreed to the scope. A proposal with the payment link already in it removes one more email and one more delay."],
      ["How many follow-ups should a proposal get?", "Two or three short ones over a couple of weeks, then a polite closing note. Stop as soon as they answer, even if the answer is not now."],
      ["Do I need a CRM for this?", "You need one place where every lead's stage is visible. That can be a CRM, a spreadsheet at low volume, or a tool like AdxLead that keeps the whole path from search to payment in one pipeline."],
    ],
    body: `Picture a three-person web agency in Manchester. On Monday they agree they need two new clients before the end of the quarter. They know their numbers: a typical website project is a few thousand pounds, and a care plan after launch is a monthly fee. What they don't have is a system that turns "we need clients" into money in the bank.

Most agencies in that spot do one of two things. They buy a list and blast it, which burns their domain and annoys people. Or they send a handful of careful emails, get one interested reply, and then lose it somewhere between the reply, the call, the proposal and the invoice.

This playbook is the path in between. It has six stages, and each one hands its work to the next. The example is an agency, but it works the same for IT services, marketing, consultants and anyone selling a service to businesses.

## Stage 1: pick buyers who have a reason to talk now

The single biggest lever in outbound is who you write to. A brilliant email to the wrong company gets ignored. A plain email to a company with a fresh, visible need gets answered.

A reason to talk is something you can see from the outside:

- **A hiring signal.** A company posting a job for a React developer, an office manager or a marketing executive has a need today. If you sell that skill as a service, the job post is your opening line.
- **A website problem.** A clinic whose booking form doesn't work on a phone, or a law firm whose site takes eight seconds to load, has a problem the owner can check in ten seconds.
- **A gap they can see.** No analytics, no page titles, no way to book online, no reply to contact forms.
- **A change.** New funding, a new location, a new service they just launched.

Pick one kind of buyer per campaign. "Dental clinics in Manchester with a slow mobile site" will beat "small businesses in the UK" every time, because every email can say something specific.

### Where to find them

Google Maps is the best source for local businesses: search by business type and city, and you get the website, phone number and reviews. Job boards are best for hiring signals. Funding news and hiring threads find fast-growing startups. And your own list, exported from a past event or a directory, still counts.

Whatever the source, keep each company once. Finding the same business twice and emailing it from two campaigns is the fastest way to look careless.

## Stage 2: check each company before you write

Before you write, spend a minute on each company. Open the website on a phone. Is it fast? Can you book or buy? Is there a real person's name on the team page? For a hiring signal, read the job post: what stack, what seniority, how long has it been open?

Write down one or two facts you can mention. This is what makes the first email personal without being creepy: you mention something about their business, not something about their personal life.

### Find a real email address

Use only addresses the company publishes: on its website, its Google Maps listing or a job post. A named person (sarah@, the practice manager, the head of engineering) is better than a shared inbox (info@), but a shared inbox is fine when that's all there is. Check that the domain can receive email before you send.

Don't guess addresses from a pattern like firstname@company.com, and don't buy lists. Guessed and bought addresses bounce, and bounces are what get domains blocked. Our guide to [what DMARC is](/blog/what-is-dmarc) explains the other half of staying out of spam: setting up your own domain properly.

## Stage 3: write the first email

A good first cold email is short, specific and easy to answer. Five parts, in this order:

1. **A specific opener.** The fact you found. "I tried booking an appointment on your site from my phone and the form was cut off."
2. **The problem it causes.** One sentence. "That's usually where patients give up and call someone else."
3. **One relevant thing you can do.** Not your whole service list. "We fix booking pages like this, usually within a week."
4. **One small question.** "Would it help if I sent you what I'd change?"
5. **A plain signature.** Your name, company, postal address and a one-line way to opt out.

Keep it under about 120 words. No images, no attachments, at most one link. If you link something, make it useful on its own: a short report of what you found on their site works far better than a link to your portfolio.

Before you send, paste it into a [spam checker](/tools/email-spam-checker) to catch words and habits that push emails into spam, like "guaranteed", capitals in the subject or link shorteners.

## Stage 4: follow up, then stop

Most replies don't come from the first email. Send three short follow-ups, a few days apart at first and then further apart, each one adding something new: a different angle, a short example, or a simple "should I close the loop?". Then stop. Our [cold email follow-up guide](/blog/cold-email-follow-up) covers the timing and four templates you can adapt.

Send from your own mailbox, one email at a time, in the lead's morning on weekdays. Spread sending across a few mailboxes on a separate domain if you send more than a few dozen a day, and warm new mailboxes up slowly.

If someone replies at any point, even with "not now", the sequence stops and a human conversation starts.

## Stage 5: handle the yes properly

An interested reply is where most outbound pipelines leak. The person said yes on Thursday, someone saw it on Friday, a call was set for next week, and the proposal went out the week after. By then the urgency is gone.

Three rules close that gap:

- **Answer the same day.** Even a two-line reply that proposes a time or asks one clarifying question keeps the momentum.
- **Move the reply to a real person's address.** Cold emails often come from a separate sending domain. The conversation that matters should come from your main domain, from someone with a name.
- **Ask the questions that set the price.** For a website: how many pages, which features, any deadline. For a retainer: what's included, how many hours, what reporting.

Sort every reply into a stage you can act on: interested, question, later, not interested, unsubscribe. "Later" is not a lost lead; it's a reminder in a month.

## Stage 6: send the proposal with a payment link

The proposal is not a formality. It's the moment the client decides, so make it easy to say yes.

A good proposal for a service has: what they get, in their words; the price of each item; any discount, shown plainly; the total; and how to pay. When the payment link is inside the proposal, the client can accept and pay in one sitting. When it isn't, you wait for them to ask for an invoice, then you send one, then they forward it to accounts.

Here's how the two endings compare:

| Step | Proposal then invoice | Proposal with payment link |
|---|---|---|
| Emails after the yes | Several | One |
| Client action to pay | Ask for invoice, forward, pay | Open, check, pay |
| Where it can stall | Each handover | Only the decision |
| Monthly retainers | Manual reminders | Subscription in Stripe or Razorpay |

Use Stripe for card payments in dollars and other currencies, and Razorpay for clients in India in rupees. Both handle monthly subscriptions for care plans and retainers.

### Follow up on the proposal

If it isn't paid, follow up after a couple of days, again after a few more, then try one new angle around two weeks later, and send a polite closing note after about a month. Any reply stops the follow-ups. If the client has opened the proposal several times without answering, that's a good moment to pick up the phone or send a short personal note yourself.

## Putting it together

Here's the whole path for our Manchester agency:

1. Campaign: dental and physio clinics in Manchester with a slow or broken mobile booking page.
2. Source: Google Maps, about a hundred clinics a week.
3. Check: each site on a phone, one fact noted, an address found on the clinic's own site.
4. First email: the booking form problem, one offer, one question.
5. Follow-ups: three, then stop.
6. Replies: answered the same day from a real person's address.
7. Proposal: website fix plus an optional monthly care plan, with a payment link.

Nothing here is clever. The difference between a pipeline that pays and one that doesn't is mostly that every stage hands over cleanly to the next.

## Doing it without the copy-paste

This playbook works by hand for twenty leads. At two hundred, the handovers start to break. [AdxLead's outbound sales agent](/outbound-sales-agent) runs the same six stages in one pipeline: it finds the businesses, checks each website or job post, finds an address published on the company's own site, writes and sends the emails from your mailbox, sorts the replies, and builds the proposal with your prices and a payment link. Every email waits for your approval until you choose otherwise, and you press Send on every proposal.`,
  },
  {
    slug: "approval-mode-vs-autopilot",
    title: "Approval mode vs autopilot: running AI outbound without burning your domain",
    seo: "Approval mode vs autopilot for safe AI outbound",
    description: "When to approve every AI-written cold email, when to let it run on autopilot, and the safety rules that protect your domain and reputation either way.",
    date: "2026-12-08",
    minutes: 11,
    kicker: "Safe AI outbound",
    faq: [
      ["What is approval mode in AI outbound?", "Every email the AI writes waits for a person to approve, edit or skip it before it is sent. It is the human-in-the-loop setting, and it is the safest way to start a new campaign."],
      ["When is it safe to switch to autopilot?", "When you have read enough of the AI's emails for that campaign to trust them, typically after the first few dozen, and when your safety rules (sensitive topics, banned phrases, sending limits) are in place."],
      ["Can autopilot damage my domain?", "Autopilot itself doesn't; volume, bad addresses and spammy wording do. Keep daily limits per mailbox, only email addresses published by the company, and stop a mailbox when bounces rise."],
      ["Which replies should never be automatic?", "Anything about contracts, NDAs, refunds, custom prices, legal questions or complaints. Those should always reach a person."],
      ["Do I need approval mode for follow-ups too?", "Start with it for everything. Follow-ups are usually the first thing teams let run on their own, because they build on an email you already approved."],
    ],
    body: `A founder of a small IT staffing company in Sydney turns on an AI SDR on a Friday afternoon, points it at a list, and goes home. By Monday it has sent several hundred emails. A few of them mention a client the company doesn't have. One promises a start date nobody agreed. And Gmail has started putting the domain's emails in spam.

That story is a composite, not a real customer, but every part of it happens. The tool did what it was told. The mistake was skipping the stage where a human reads what the machine writes.

This guide is about that stage: approval mode, when to leave it, and the rules that keep you safe whichever mode you use.

## Two modes, one decision

**Approval mode** means every email the AI writes waits in a queue. You read it and approve it, edit it, or skip it. Nothing goes out without a click.

**Autopilot** means emails that pass every automatic check go out on their own, inside your sending limits. You still see everything, and anything that fails a check is held for you.

Neither is better in general. Approval mode costs your time and protects your reputation. Autopilot saves time and depends on how good your rules are. The question is when to move from one to the other.

| | Approval mode | Autopilot |
|---|---|---|
| Who presses send | You, on every email | The system, after checks |
| Your time | A few minutes per batch | Spot checks |
| Risk of a bad email going out | Very low | Depends on your rules |
| Best for | New campaigns, new offers, new markets | Campaigns you've watched for a while |
| What still comes to you | Everything | Sensitive replies and held drafts |

## Why every campaign should start in approval mode

A new campaign is a new combination: a new buyer, a new angle, maybe a new mailbox. The AI has never written for it before. The first emails tell you whether it understood your offer.

Read them for four things:

1. **Facts.** Does every claim come from something real: their website, their job post, your own facts? An AI that writes "we helped 50 clinics" when you've helped 5 is a liability.
2. **Tone.** Does it sound like you? Too pushy, too stiff, too long?
3. **The ask.** Is there one simple question, or a pile of calls to action?
4. **Compliance.** Is your postal address there, and a way to opt out?

Edit what's wrong. If you find yourself making the same edit again and again, fix the instruction or your facts rather than every email.

## When to switch on autopilot

There's no magic number, but a sensible rule is: when you've approved a few dozen emails for a campaign without making a meaningful edit, the campaign is ready. If you are still rewriting the opening line every time, it isn't.

Switch per campaign, not for the whole account. A campaign you've run for a month can be on autopilot while a new one next to it is still in approval mode.

Many teams switch in two steps: follow-ups first (they build on a first email you already approved), then first emails.

## The safety rules that matter in both modes

Approval mode protects you from bad writing. It doesn't protect you from bad sending. These rules do, and they apply whichever mode you're in.

### Rule 1: only email addresses you found

Use addresses published on the company's own website, its map listing or a job post. Never guess addresses from a pattern, never buy lists. Guessed and bought addresses bounce, and a high bounce rate is the quickest way to get a domain blocked.

### Rule 2: limit each mailbox

Send from your own mailboxes, a few dozen cold emails per mailbox per day at most once warmed up, and less while a new mailbox warms up over a few weeks. Space emails out rather than sending them in a burst. If you need more volume, add mailboxes, not speed.

### Rule 3: use a separate sending domain

Send cold email from a second domain (for example getyourbrand.com) with SPF, DKIM and DMARC set up, and keep your main domain for replies and clients. Check the records with our free [SPF, DKIM and DMARC checker](/tools/dmarc-checker). If something does go wrong, your main domain is untouched.

### Rule 4: stop when bounces rise

Watch bounces per mailbox. If more than a few percent of recent cold emails bounce, pause that mailbox and find out why before you send more. Bounced addresses should never be emailed again.

### Rule 5: sensitive replies always go to a person

Contracts, NDAs, refunds, custom prices, legal questions and complaints should never get an automatic answer, in any mode. Set this as a hard rule, not a preference.

### Rule 6: check every email automatically

Before anything goes out, check it for invented numbers and prices that aren't in your facts, links to other websites, email addresses, spam words and your own banned phrases. A second AI reviewing the first one's work catches a surprising amount. If a draft fails, hold it or rewrite it; don't send it.

### Rule 7: opt-outs are final

Every cold email carries a one-line way to opt out. When someone opts out, stop every campaign to that address, permanently. The rules differ by country, but this one is both the law in many places and simply good manners.

## What a good review session looks like

Approval mode only works if reviewing is fast. A good routine:

- Review once or twice a day, at a set time, not every time a notification arrives.
- Read the subject and first two lines first. If those are wrong, skip or edit; the rest rarely saves it.
- Approve in batches once you trust a campaign.
- Keep a short list of edits you keep making, and turn it into instructions.

Ten minutes a day is usually enough for a few dozen emails.

## Signs you went to autopilot too early

- Replies like "who is this?" or "we never worked with you".
- More "unsubscribe" replies than usual.
- A rising bounce rate on one mailbox.
- Emails in Gmail's spam folder when you test-send to yourself. [Google Postmaster Tools](/blog/google-postmaster-tools) will show your spam rate once you send enough to Gmail.

If you see any of these, switch the campaign back to approval mode, pause the affected mailbox, and fix the cause.

## How AdxLead handles it

[AdxLead](/features) starts every new campaign in approval mode, so its first emails wait for you. You turn on autopilot per campaign when you're ready, and you can pause all sending with one switch. Whichever mode you choose, every email is checked for invented numbers, foreign links and your banned phrases; contracts, refunds and custom prices always come to you; addresses are only taken from the company's own site or a public listing; each mailbox has a daily limit and pauses itself if more than 5% of its recent cold emails bounce. Read more on [how it stays safe](/safety).`,
  },
  {
    slug: "inbound-forms-to-proposals",
    title: "Connect inbound forms, reply sorting and proposals into one closing pipeline",
    seo: "Inbound forms to proposals: one closing pipeline",
    description: "How to wire website forms, ad lead forms and email inquiries into one pipeline that answers in minutes, sorts replies and sends proposals with payment links.",
    date: "2026-12-08",
    minutes: 12,
    kicker: "Inbound pipeline",
    faq: [
      ["What is an inbound sales pipeline?", "The path a lead takes after contacting you first: form or email arrives, first answer, qualification, follow-up, proposal, payment. A good one has no step where a lead can sit unnoticed."],
      ["How do I connect a website form to my sales pipeline?", "Point the form at one endpoint that creates a lead, either directly with a capture link or through Zapier, Make or n8n. Keep the form's answers and UTM tags with the lead so the first reply knows what they asked."],
      ["How quickly should an inbound lead get a reply?", "Within minutes if you can. The longer a lead waits, the more likely they've already spoken to someone else."],
      ["What should the first reply to an inbound lead say?", "Thank them, answer the obvious part of their question, and ask one question that moves toward a price, a call or a booking."],
      ["Should inbound leads get a proposal automatically?", "Only for standard packages with a clear match to your price list and no extra discount. Custom work, contracts and special prices should always go to a person."],
    ],
    body: `A marketing agency in Toronto runs Google Ads to a landing page with a short form. The leads come in: a dentist, a roofing company, a law firm. The form emails the founder. The founder is on client calls until four. By the time she answers, two of the three have booked a call with someone else.

Nothing was wrong with the ads or the form. The problem was what happened between the form and the first reply, and between the reply and the proposal. This guide is about turning that space into one pipeline.

## The pipeline in one line

Form or email arrives → lead created with what they asked → first answer within minutes → reply sorted → follow-up → proposal with payment link → paid.

Every arrow is a place where leads get lost today. The goal is to remove the arrows where a human only copies or forwards, and keep humans where they decide.

## Step 1: catch every inbound lead in one place

Inbound leads come from more places than most teams track:

- **Your website contact form.** The obvious one.
- **Ad lead forms.** Google Ads lead forms, LinkedIn and Meta lead forms, usually delivered by email or a spreadsheet nobody checks.
- **Email inquiries.** People who write to info@ or hello@ directly.
- **Automation tools.** Zapier, Make or n8n flows that move leads from one tool to another.
- **A shared spreadsheet.** Some ad platforms and event tools export leads to a Google Sheet.

Send all of them to one place that creates a lead record. For a website form, the simplest way is a capture link the form posts to. For ad forms and other tools, connect them through Zapier, Make or n8n, or read the Google Sheet they write to. For email, point the inbox at the same pipeline so new senders become leads automatically.

### Keep the context with the lead

Store what the person typed in every form field, the UTM tags (which ad or campaign brought them), and the page they came from. The first reply should read that. "Thanks for asking about a booking site for two clinics" beats "Thanks for getting in touch" every time.

### Filter the junk before anyone answers

Not every form entry is a lead. Throwaway email addresses, domains that can't receive mail, fake phone numbers, forms filled in two seconds, and gibberish are signs of bots or spam. Hold those before writing back, and let a person release one if it turns out to be real. Ignore vendor pitches and automatic emails in the inbox, and merge duplicates so the same person doesn't get answered twice.

## Step 2: answer within minutes

Speed matters more for inbound than for anything else in sales. The person contacted you because they have a need right now, and they may have contacted your competitors too.

A good first answer is short:

1. **Thank them and show you read it.** Mention their actual question.
2. **Answer the easy part.** If they asked whether you do something, say yes and how.
3. **Ask one question that moves forward.** Toward a price ("Do you need online payments, or bookings only?"), a call ("Would Thursday morning work for 15 minutes?") or a booking link.

Write it from a real person's address on your domain, not a no-reply address.

### Human in the loop, at first

For a new pipeline, let the first ten or so replies wait for approval. You'll see whether the answers match how you talk to clients, and you can fix the instructions before anything goes out on its own. After that, you can keep approving everything, or let replies that pass every check go straight away.

## Step 3: qualify without an interrogation

Qualifying an inbound lead means working out four things: who they are, how clear their need is, how soon they want it, and whether you sell what they need. You don't need a twelve-question form for that. Most of it is in what they wrote and where they came from.

A simple fit score on every lead helps you decide where to spend your own time first. Don't drop low-scoring inbound leads automatically; they found you, and a short polite answer costs nothing. Use the score to prioritise, not to ignore.

## Step 4: sort every reply into a next step

After the first answer, every reply needs a label you can act on:

| Reply | What happens next |
|---|---|
| Interested, wants a price | Proposal or a short scoping question |
| Wants a call | Booking link or two suggested times |
| Question about scope or timing | Answer from your facts, then the next step |
| Not now | Reminder in a few weeks |
| Not interested | Thank them, close the lead |
| Contract, refund, custom price, complaint | Straight to a person, no automatic answer |

The last row matters most. Anything that commits you legally or financially should always reach a human.

## Step 5: from yes to proposal and payment

When a request clearly matches something on your price list, you shouldn't be writing a proposal from scratch. Build it from your price list: the item, the price, any discount, the total and a payment link. For standard packages, you can even let the proposal go out automatically at list price, as long as there's no extra discount and nothing sensitive in the conversation. For anything custom, draft it and send it yourself.

Put the payment link inside the proposal. Stripe works for cards in most currencies, Razorpay for clients in India, and both handle monthly subscriptions for retainers. If the proposal isn't paid, follow up a couple of times, then once with a new angle, then close politely.

## Step 6: measure where leads come from

Once everything runs through one pipeline, you can finally answer the question every marketer asks: which channel brings paying clients? Not just form fills: replies, meetings and paid deals by source. If Google Ads brings many forms but few clients and your website form brings fewer forms but more clients, that changes where your budget goes.

## A checklist for your own pipeline

- Every form, ad form, inbox and sheet sends leads to one place.
- Form answers and UTM tags are stored with each lead.
- Junk and duplicates are held before anyone replies.
- The first answer goes out within minutes, from a real person's address.
- The first few replies wait for your approval.
- Every reply gets a label and a next step.
- Contracts, refunds, custom prices and complaints always reach a person.
- Proposals come from your price list with a payment link inside.
- You can see replies, meetings and paid deals by source.

Before you send anything from a new domain, check SPF, DKIM and DMARC with the [DNS checker](/tools/dmarc-checker); our guide to [what DMARC is](/blog/what-is-dmarc) explains why it matters for replies too.

## How AdxLead does this

[AdxLead's inbound sales agent](/inbound-sales-agent) gives each campaign a capture link for your website form and connects Zapier, Make, n8n, Google Ads lead forms, Google Sheets and HubSpot forms. Point an inbox at a campaign and new senders become leads. Each lead is scored, suspicious entries are held, and the first answer is written within minutes from your own facts; the first ten replies of a campaign wait for your approval. Contracts, refunds and custom prices always come to you, and a clear price-list match becomes a proposal with a payment link.`,
  },
  {
    slug: "inbound-objections-pricing-nda-scope",
    title: "Handling pricing, NDA and scope objections in inbound B2B sales",
    seo: "Pricing, NDA and scope objections in inbound sales",
    description: "What to say when an inbound lead pushes back on price, asks for an NDA or changes the scope, which replies to automate and which must always reach a person.",
    date: "2026-12-08",
    minutes: 12,
    kicker: "Inbound objections",
    faq: [
      ["How do I respond when a lead says the price is too high?", "Ask what they are comparing it with, then either explain what the price includes or offer a smaller first step. Don't drop the price in the first reply."],
      ["Should I sign an NDA before a sales call?", "Often it's reasonable, but read it first or have someone qualified read it. Never let an automated system agree to an NDA or a contract on your behalf."],
      ["How do I handle scope creep in a sales conversation?", "Name the change, price it separately, and put the original and the extra as two clear items in the proposal so the client chooses."],
      ["Can AI answer sales objections?", "AI can answer simple, factual questions from your own information, like what's included or how long it takes. Price changes, contracts, NDAs, refunds and complaints should always go to a person."],
      ["What if a lead asks for a discount?", "Decide your rule in advance: for example, a discount only for longer commitments or paying upfront, capped at a set amount. Anything beyond that is your call, not the system's."],
    ],
    body: `A small development agency in Pune gets an inquiry from a US startup. The founder likes the agency's work, then writes back three questions in one email: "Can you do it for less? Can you sign our NDA first? And can we add a mobile app to the scope?"

All three are normal. Each one, answered badly, can lose the deal or win it on terms that cost the agency money. This guide covers how to answer them, and which parts are safe to automate.

## First, separate questions from commitments

Inbound objections come in two kinds.

**Questions** ask for information: what's included, how long it takes, how you work, what tools you use. Your answer doesn't change the deal; it explains it. These are safe to answer quickly, and can be answered automatically from facts you've written down.

**Commitments** change the deal: a lower price, a contract, an NDA, a refund, a promise about dates or results. Your answer binds you. These should always go to a person, every time.

| The lead asks | Kind | Who answers |
|---|---|---|
| What's included in the package? | Question | Can be automatic, from your facts |
| How long does it usually take? | Question | Can be automatic, from your facts |
| Can you do it cheaper? | Commitment | A person |
| Can you sign our NDA? | Commitment | A person |
| Can we add a mobile app? | Both | Explain how extras work; a person prices it |
| Can we get a refund if we're unhappy? | Commitment | A person |
| Do you offer a guarantee? | Commitment | A person |

If you remember one thing from this article, make it that table.

## Pricing objections

"Can you do it for less?" rarely means "your price is wrong". It usually means one of four things: they're comparing you with something cheaper, they don't see what the price includes, they have a fixed budget, or they're testing.

### Ask before you answer

A good first reply asks what they're comparing with: "Happy to look at it. Are you comparing with a specific quote, or working to a budget?" That one question tells you which of the four you're dealing with.

### Then pick one of three answers

1. **Explain the value.** If they don't see what's included, list it plainly: the items, the support, what happens after launch. Often the objection disappears.
2. **Offer a smaller first step.** If they have a fixed budget, cut the scope, not the price. "For that budget, we can do the booking site now and the app in phase two."
3. **Hold your price.** If they're testing, a polite, confident answer works: "This is our standard price for this work, and here's what it covers."

### If you do discount, have a rule

Decide in advance when a discount is allowed: for example, for a longer commitment or for paying upfront, up to a set maximum. Show it in the proposal as a line item so the client sees exactly what they saved. Never let an automatic reply offer a discount that isn't in your written rules.

## NDA requests

Startups often ask for an NDA before they share details of their product. It's a reasonable request, and usually a good sign: they're serious.

But an NDA is a legal contract. Before you sign one, read it, or have someone qualified read it. Check what counts as confidential, how long it lasts, and whether it includes anything unusual like a non-compete or a penalty. If you have your own standard NDA, offering it can be faster than reviewing theirs.

A good reply: "Of course. Please send it over and we'll get it back to you by Thursday. If it's easier, we also have a standard mutual NDA we can send."

What you should never do is let an automated system agree to an NDA, or say "yes, we'll sign", on your behalf. Set this as a hard rule in whatever tool answers your inbound leads: any message mentioning an NDA, contract, terms or legal review goes straight to a person.

## Scope changes

"Can we add a mobile app?" arrives in almost every serious inquiry. Handled well, it makes the deal bigger. Handled badly, it turns a fixed-price project into an endless one.

### Name it and price it separately

Don't fold the extra into the original price. Reply that it's possible, ask the two or three questions that set its size, and say you'll price it as a separate item. In the proposal, show the original scope and the extra as two lines, so the client can choose one or both.

### Write down what's not included

The proposal should say what's in and what's out. "Includes: booking site for two locations, payment for deposits. Not included: mobile app (priced separately below)." It feels formal, and it prevents arguments later.

## Refunds, guarantees and complaints

"What if we're not happy?" deserves an honest answer, and that answer is a commitment. A refund policy, a guarantee or a promise of results binds you. These go to a person, and the answer should match whatever your terms actually say. The same goes for complaints from existing clients: never answer a complaint automatically.

## What to automate, and what not to

AI can make inbound sales much faster, as long as it stays on the question side of the line:

- **Safe to automate:** answering what's included, how long things take, how you work, which tools you use, where you're based, and moving the conversation to a call, a booking or a proposal for a standard package at list price.
- **Never automate:** price changes and discounts beyond your written rule, contracts, NDAs, refunds, guarantees, legal questions and complaints.

The best setup answers the safe part within minutes and sends the rest to you with a short note of what the lead asked, so you can reply properly the same day. Our playbook on [connecting inbound forms to proposals](/blog/inbound-forms-to-proposals) shows where this fits in the whole pipeline, and the [cold email follow-up guide](/blog/cold-email-follow-up) covers what to do when a lead goes quiet after an objection.

## A reply you can adapt

> Hi Alex,\\n\\nThanks for the questions. On the NDA: happy to sign, please send it over and we'll return it by Thursday. On the mobile app: yes, we build those too. Could you tell me whether you need iOS, Android or both, and whether it should work offline? I'll price it as a separate item so you can decide.\\n\\nOn price, are you comparing with another quote or working to a budget? If it's a budget, we can split the work into two phases.\\n\\nPriya

It answers all three, commits to nothing it shouldn't, and asks the questions that move the deal forward.

## How AdxLead handles objections

[AdxLead](/inbound-sales-agent) answers simple questions from the facts and price list you give it, and moves the conversation toward your campaign's goal: a price, a call or a booking. Any message about contracts, NDAs, refunds, custom prices or complaints is never answered automatically; it comes to you with a note. Extra discounts are capped by a limit you set, and proposals go out only when you press Send, or, for standard inbound requests, at list price when you switch on Direct proposal. If you want to see what slow replies cost you, try the [sales ROI calculator](/tools/sales-roi-calculator).`,
  },
];
