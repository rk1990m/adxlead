export type Post = { slug: string; title: string; description: string; date: string; minutes: number; body: string;
  /** Short label on the cover, e.g. "Outbound playbook". */ kicker?: string; faq?: [string, string][] };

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
Three follow-ups after the first email is a sensible default: four emails in total. After that, stop. More emails rarely change a "no" into a "yes", and each extra one raises the chance of a spam report, which hurts every email you send afterwards.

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
];
