import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/logo";
import { JourneyDemo } from "@/components/landing/journey-demo";
import { EarlyAccessForm, NavActions, Pricing } from "@/components/landing/parts";
import { GoogleTagManager } from "@/components/landing/google-tag-manager";

export const metadata: Metadata = {
  title: { absolute: "AdxLead: the sales agent that finds clients and follows up until they pay" },
  description: "AdxLead finds businesses that need what you sell, audits their website, writes each one a personal email, answers replies and sends proposals with a payment link. You approve what matters.",
  robots: { index: true, follow: true },
  openGraph: { title: "AdxLead", description: "Finds your next clients, writes to them and follows up until they pay.", type: "website" },
};

const STEPS = [
  ["Find", "Searches Google Maps, job boards, hiring posts and funding news for businesses that match who you sell to. You can also import your own list."],
  ["Audit", "Checks each website for the things owners care about: speed on a phone, HTTPS, missing basics. Finds a contact email, checks the domain can receive mail, and makes a short report the prospect can open."],
  ["Qualify", "Decides whether the business is a fit and who makes the decision, so your mailbox isn't spent on people who will never buy."],
  ["Write and send", "Writes a first email built on what the audit found, then follow-ups. Sends in the prospect's morning on weekdays, inside daily limits that keep your mailbox healthy."],
  ["Handle replies", "Reads every reply and sorts it: interested, question, later, not interested, unsubscribe. Answers the simple ones and passes anything sensitive to you."],
  ["Close", "Builds a proposal from your own price list with every discount shown, adds a payment link, follows up, and marks the deal won when it's paid."],
];

const CONTROLS = [
  ["Approval mode", "Until you switch autopilot on, every email waits for you to approve, edit or skip it."],
  ["Sensitive replies come to you", "Contracts, NDAs, refunds, custom prices and complaints are never answered automatically."],
  ["You press Send on proposals", "A proposal and its payment link go out only after you confirm."],
  ["Clean outreach", "Every cold email carries your postal address and an unsubscribe line. People who opt out are never emailed again."],
  ["Your own mailbox", "Emails go from your address, so replies land where you already work. New mailboxes are warmed up slowly."],
  ["One switch to pause", "Pause all sending at any moment. Finding and auditing leads keeps going."],
];

const FAQ = [
  ["Can I use AdxLead today?", "It's in early access. Leave your details below and we'll contact you with the next step when your access is ready."],
  ["Which address do the emails come from?", "Your own mailbox: Google Workspace, Gmail or any provider that gives you SMTP and IMAP. Replies arrive in your normal inbox as well."],
  ["Will it email people without asking me?", "Only if you turn on autopilot. In approval mode each email waits in a queue, and you can switch between the two at any time."],
  ["Where do the leads come from?", "Google Maps listings, job posts from companies hiring developers, remote-job boards, funding news and agency review lists. You can also upload a CSV of your own."],
  ["What writes the emails?", "Claude, by Anthropic. It writes from what the audit actually found about each business, and it never invents clients, results or numbers."],
  ["Do I need to be technical?", "No. Keys and settings are filled in on one settings page, and each connection has a test button that tells you if it works."],
];

export default function Home() {
  return (
    <div className="min-h-dvh bg-canvas text-ink">
      <GoogleTagManager />
      <header className="sticky top-0 z-30 border-b border-line/70 bg-canvas/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-5 sm:px-8">
          <Link href="/" className="flex items-center gap-2" aria-label="AdxLead home"><Logo /><span className="text-[16px] font-semibold tracking-[-0.01em]">AdxLead</span></Link>
          <nav className="hidden items-center gap-7 text-[14px] text-muted md:flex" aria-label="Sections">
            <a href="#how" className="hover:text-ink">How it works</a>
            <a href="#control" className="hover:text-ink">Control</a>
            <a href="#pricing" className="hover:text-ink">Pricing</a>
            <a href="#faq" className="hover:text-ink">FAQ</a><a href="/privacy" className="hover:text-ink">Privacy</a>
          </nav>
          <NavActions />
        </div>
      </header>

      <main>
        <section className="mx-auto max-w-6xl px-5 pb-16 pt-14 sm:px-8 sm:pt-20 lg:pb-24">
          <h1 className="max-w-[17ch] text-[40px] font-semibold leading-[1.04] tracking-[-0.035em] sm:text-[58px] lg:text-[68px]">
            The sales agent that finds your next clients and follows up until they pay.
          </h1>
          <p className="mt-6 max-w-[62ch] text-[17px] leading-relaxed text-muted sm:text-[18px]">
            AdxLead looks for businesses that need what you sell, checks their website, and writes each one a personal email about what
            it found. It answers the replies and sends the proposal with a payment link. You decide how much it does on its own.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <a href="#early-access" className="inline-flex h-11 items-center rounded-[var(--radius-control)] bg-pine px-5 text-[15px] font-medium text-white hover:bg-pine-deep">Request early access</a>
            <a href="#how" className="inline-flex h-11 items-center rounded-[var(--radius-control)] border border-line-strong bg-surface px-5 text-[15px] font-medium hover:border-ink/40">See how it works</a>
          </div>
          <div className="mt-14 lg:mt-16"><JourneyDemo /></div>
        </section>

        <section id="how" className="border-t border-line bg-surface">
          <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8 lg:py-24">
            <h2 className="max-w-[24ch] text-[30px] font-semibold leading-tight tracking-[-0.025em] sm:text-[38px]">Six agents, one after another, for every lead.</h2>
            <p className="mt-4 max-w-[60ch] text-[16px] leading-relaxed text-muted">Each step hands its work to the next. You see every lead, email and reply in one place, and you can step in anywhere.</p>
            <ol className="mt-12 grid gap-x-10 gap-y-10 sm:grid-cols-2 lg:grid-cols-3">
              {STEPS.map(([t, d], n) => (
                <li key={t} className="border-t border-line pt-5">
                  <span className="num text-[13px] font-medium text-pine">{n + 1}</span>
                  <h3 className="mt-1 text-[18px] font-semibold tracking-[-0.01em]">{t}</h3>
                  <p className="mt-2 text-[15px] leading-relaxed text-muted">{d}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="control" className="mx-auto grid max-w-6xl gap-10 px-5 py-16 sm:px-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-16 lg:py-24">
          <div>
            <h2 className="max-w-[16ch] text-[30px] font-semibold leading-tight tracking-[-0.025em] sm:text-[38px]">It works on its own. It doesn&apos;t act behind your back.</h2>
            <p className="mt-4 max-w-[48ch] text-[16px] leading-relaxed text-muted">Start with every email waiting for your approval. Turn on autopilot once you trust what it writes.</p>
          </div>
          <dl className="divide-y divide-line border-y border-line">
            {CONTROLS.map(([t, d]) => (
              <div key={t} className="grid gap-1 py-4 sm:grid-cols-[220px_1fr] sm:gap-6">
                <dt className="text-[15px] font-semibold">{t}</dt>
                <dd className="text-[15px] leading-relaxed text-muted">{d}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section id="pricing" className="border-t border-line bg-surface">
          <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8 lg:py-24">
            <h2 className="text-[30px] font-semibold leading-tight tracking-[-0.025em] sm:text-[38px]">Pricing</h2>
            <p className="mt-4 max-w-[62ch] text-[16px] leading-relaxed text-muted">Every plan includes all six agents. Plans differ in how many new leads you contact each month, how many campaigns and sending mailboxes you run, and how much the tool learns from your results.</p>
            <div className="mt-10"><Pricing /></div>
          </div>
        </section>

        <section id="faq" className="mx-auto max-w-3xl px-5 py-16 sm:px-8 lg:py-24">
          <h2 className="text-[30px] font-semibold leading-tight tracking-[-0.025em] sm:text-[38px]">Questions</h2>
          <div className="mt-8 divide-y divide-line border-y border-line">
            {FAQ.map(([q, a]) => (
              <details key={q} className="group py-1">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 py-4 text-[16px] font-medium [&::-webkit-details-marker]:hidden">
                  {q}<span className="text-[20px] leading-none text-muted transition-transform group-open:rotate-45" aria-hidden>+</span>
                </summary>
                <p className="max-w-[64ch] pb-5 text-[15px] leading-relaxed text-muted">{a}</p>
              </details>
            ))}
          </div>
        </section>

        <section id="early-access" className="border-t border-line bg-pine-tint/40">
          <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 sm:px-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-16 lg:py-24">
            <div>
              <h2 className="max-w-[14ch] text-[30px] font-semibold leading-tight tracking-[-0.025em] sm:text-[38px]">Get early access</h2>
              <p className="mt-4 max-w-[44ch] text-[16px] leading-relaxed text-muted">Tell us what you sell. We&apos;re letting businesses in a few at a time, and we&apos;ll email you when yours is ready.</p>
            </div>
            <EarlyAccessForm />
          </div>
        </section>
      </main>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-6xl flex-col gap-3 px-5 py-8 text-[13.5px] text-muted sm:flex-row sm:items-center sm:justify-between sm:px-8">
          <span className="flex items-center gap-2"><Logo className="size-5" /> AdxLead</span>
          <span className="flex gap-5"><a href="/login" className="hover:text-ink">Log in</a><a href="#faq" className="hover:text-ink">FAQ</a><a href="/privacy" className="hover:text-ink">Privacy</a><span>© {new Date().getFullYear()} AdxLead</span></span>
        </div>
      </footer>
    </div>
  );
}
