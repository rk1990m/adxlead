"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { ChevronDown, Menu, X } from "lucide-react";
import { Wordmark } from "@/components/logo";
import { cx } from "@/components/ui";
import { SOLUTIONS } from "./content";
import { TOOLS } from "./tools-list";
import { CookieSettingsLink } from "./consent";
import { btn, btnGhost } from "./styles";
export { btn, btnGhost };

const NAV = [
  { href: "/features", label: "Features" },
  { href: "/pricing", label: "Pricing" },
  { href: "/tools", label: "Free tools" },
  { href: "/templates", label: "Templates" },
  { href: "/blog", label: "Blog" },
];

/** The Solutions menu: the two agents and closing first, then each kind of business. */
export const AGENT_LINKS = [
  { href: "/outbound-sales-agent", title: "Outbound sales agent", note: "Finds B2B buyers and emails them from your mailbox." },
  { href: "/inbound-sales-agent", title: "Inbound sales agent", note: "Answers and qualifies form and email leads in minutes." },
  { href: "/proposal-and-payments", title: "Proposals and payments", note: "Proposals with Stripe or Razorpay payment links." },
  { href: "/agencies", title: "For agencies", note: "One account for every client you sell for." },
  { href: "/integrations", title: "Integrations", note: "Mailboxes, payments, forms and CRMs." },
  { href: "/demo", title: "Try the demo", note: "Sample emails for your business, no sign-up." },
];

/** Primary button style for the public site (solid airmail blue). */

/** A header menu that opens a short list of links (click to open; Escape or a click outside closes it). */
function Dropdown({ id, label, active, open, onToggle, items }: {
  id: string; label: string; active: boolean; open: boolean; onToggle: () => void;
  items: { href: string; title: string; note?: string }[];
}) {
  return (
    <div className="relative">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={onToggle}
        className={cx("flex items-center gap-1 rounded-md px-3 py-2 text-[15px] hover:text-lav-ink", active ? "text-lav-ink" : "text-ink")}>
        {label} <ChevronDown className={cx("size-4 transition-transform duration-150", open && "rotate-180")} />
      </button>
      {open && (
        <div id={id} className="absolute left-0 top-full mt-2 max-h-[75vh] w-80 overflow-y-auto rounded-lg border border-line bg-white p-2 shadow-[0_8px_24px_rgba(20,23,28,0.08)]">
          {items.map((i) => (
            <Link key={i.href} href={i.href} className="block rounded-md px-3 py-2.5 hover:bg-paper">
              <span className="block text-[15px] font-medium">{i.title}</span>
              {i.note && <span className="mt-0.5 block text-[13px] leading-snug text-muted">{i.note}</span>}
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

export function SiteHeader() {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const [menu, setMenu] = useState<"solutions" | "tools" | null>(null);
  const navRef = useRef<HTMLElement>(null);
  useEffect(() => { setOpen(false); setMenu(null); }, [path]);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (navRef.current && !navRef.current.contains(e.target as Node)) setMenu(null); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { setMenu(null); setOpen(false); } };
    document.addEventListener("mousedown", close); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, []);
  const active = (href: string) => path === href || path.startsWith(href + "/");

  return (
    <header className="sticky top-0 z-40 border-b border-line bg-paper/95">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-5 sm:px-8">
        <Link href="/" className="flex items-center text-post" aria-label="AdxLead home"><Wordmark className="text-[22px]" /></Link>
        <nav ref={navRef} aria-label="Main" className="hidden items-center gap-1 lg:flex">
          <Dropdown id="solutions-menu" label="Solutions" active={["/solutions", "/outbound-sales-agent", "/inbound-sales-agent", "/proposal-and-payments", "/agencies", "/compare", "/integrations", "/demo"].some(active)} open={menu === "solutions"}
            onToggle={() => setMenu((m) => (m === "solutions" ? null : "solutions"))}
            items={[...AGENT_LINKS, ...SOLUTIONS.map((s) => ({ href: `/solutions/${s.slug}`, title: s.menu }))]} />
          {NAV.map((n) => n.href === "/tools" ? (
            <Dropdown key={n.href} id="tools-menu" label={n.label} active={active("/tools")} open={menu === "tools"}
              onToggle={() => setMenu((m) => (m === "tools" ? null : "tools"))}
              items={[...TOOLS.map((t) => ({ href: `/tools/${t.slug}`, title: t.menu, note: t.summary })), { href: "/tools", title: "All free tools" }]} />
          ) : (
            <Link key={n.href} href={n.href} className={cx("rounded-md px-3 py-2 text-[15px] hover:text-lav-ink", active(n.href) ? "text-lav-ink" : "text-ink")}>{n.label}</Link>
          ))}
        </nav>
        <div className="ml-auto hidden items-center gap-2 sm:flex">
          <a href="/login" className="rounded-md px-3 py-2 text-[15px] hover:text-lav-ink">Log in</a>
          <a href="/signup" className="inline-flex h-10 items-center rounded-lg bg-post px-4 text-[15px] font-medium text-white transition-colors duration-150 hover:bg-post-deep">Start free trial</a>
        </div>
        <button type="button" className="ml-auto rounded-md p-2 lg:hidden sm:ml-0" aria-label={open ? "Close menu" : "Open menu"} aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
      </div>
      {open && (
        <nav aria-label="Main" className="border-t border-line bg-white px-5 pb-6 pt-2 lg:hidden">
          <p className="pt-3 text-[14px] text-muted">Solutions</p>
          {AGENT_LINKS.map((a) => <Link key={a.href} href={a.href} className="block py-2.5 text-[16px]">{a.title}</Link>)}
          {SOLUTIONS.map((s) => <Link key={s.slug} href={`/solutions/${s.slug}`} className="block py-2.5 text-[16px]">{s.menu}</Link>)}
          {NAV.map((n) => n.href === "/tools" ? (
            <div key={n.href} className="border-t border-line">
              <p className="pt-4 text-[14px] text-muted">{n.label}</p>
              {TOOLS.map((t) => <Link key={t.slug} href={`/tools/${t.slug}`} className="block py-2.5 text-[16px]">{t.menu}</Link>)}
              <Link href="/tools" className="block pb-3 pt-2 text-[16px]">All free tools</Link>
            </div>
          ) : <Link key={n.href} href={n.href} className="block border-t border-line py-3 text-[16px]">{n.label}</Link>)}
          <div className="mt-4 flex gap-2">
            <a href="/login" className={cx(btnGhost, "flex-1")}>Log in</a>
            <a href="/signup" className={cx(btn, "flex-1")}>Start free trial</a>
          </div>
        </nav>
      )}
    </header>
  );
}

export function SiteFooter() {
  const cols: [string, [string, string][]][] = [
    ["Product", [["/features", "Features"], ["/outbound-sales-agent", "Outbound sales agent"], ["/inbound-sales-agent", "Inbound sales agent"], ["/proposal-and-payments", "Proposals and payments"], ["/integrations", "Integrations"], ["/demo", "Demo"], ["/pricing", "Pricing"], ["/agencies", "For agencies"], ["/safety", "Safety and control"], ["/security", "Trust center"]]],
    ["Compare", [["/compare/adxlead-vs-11x", "AdxLead vs 11x"], ["/compare/adxlead-vs-artisan", "AdxLead vs Artisan"], ["/compare/adxlead-vs-apollo-instantly", "AdxLead vs Apollo + Instantly"]]],
    ["Who it's for", SOLUTIONS.map((s) => [`/solutions/${s.slug}`, s.menu] as [string, string])],
    ["Free tools", [...TOOLS.map((t) => [`/tools/${t.slug}`, t.menu] as [string, string]), ["/tools", "All tools"]]],
    ["Resources", [["/help", "Help centre"], ["/blog", "Blog"], ["/templates", "Email templates"], ["/glossary", "Glossary"], ["/changelog", "Changelog"], ["/partners", "Partners"], ["/contact", "Contact"]]],
    ["Company", [["/about", "About"], ["/terms", "Terms"], ["/privacy", "Privacy"], ["/acceptable-use", "Acceptable use"], ["/trial", "Free trial"], ["/refunds", "Refunds"], ["/dpa", "Data processing"], ["/cookies", "Cookies"]]],
  ];
  return (
    <footer className="border-t border-line bg-white">
      <div className="mx-auto grid max-w-6xl gap-10 px-5 py-14 sm:px-8 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-[1.2fr_repeat(6,1fr)]">
        <div>
          <Link href="/" className="flex items-center text-post" aria-label="AdxLead home"><Wordmark className="text-[20px]" bg="#ffffff" /></Link>
          <p className="mt-3 max-w-[30ch] text-[14px] text-muted">An AI sales agent for outbound and inbound leads, from the first email to the payment.</p>
        </div>
        {cols.map(([title, links]) => (
          <div key={title}>
            <h2 className="text-[14px] font-semibold">{title}</h2>
            <ul className="mt-3 space-y-2 text-[14px] text-muted">
              {links.map(([href, label]) => (
                <li key={href}>{href === "/privacy" || href === "/login"
                  ? <a href={href} className="hover:text-ink">{label}</a>
                  : <Link href={href} className="hover:text-ink">{label}</Link>}</li>
              ))}
              {title === "Company" && <li><CookieSettingsLink className="hover:text-ink" /></li>}
            </ul>
          </div>
        ))}
      </div>
      <div className="border-t border-line">
        <p className="mx-auto max-w-6xl px-5 py-5 text-[13px] text-muted sm:px-8">© {new Date().getFullYear()} AdxLead. Built in India, used for outreach to the US, the UK, Australia and beyond.</p>
      </div>
    </footer>
  );
}


/** Page intro used by every inner page: title, one paragraph, optional actions. Left aligned. */
export function PageIntro({ title, children, actions }: { title: string; children?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <section className="border-b border-line">
      <div className="mx-auto max-w-6xl px-5 pb-14 pt-16 sm:px-8 sm:pt-20">
        <h1 className="max-w-[22ch] text-[2.5rem] sm:text-[3.25rem]">{title}</h1>
        {children && <div className="mt-5 max-w-[62ch] text-[18px] text-muted [&_a]:text-lav-ink [&_a]:underline [&_a]:underline-offset-4">{children}</div>}
        {actions && <div className="mt-8 flex flex-wrap gap-3">{actions}</div>}
      </div>
    </section>
  );
}

export function CtaBand({ title = "See it work on your own buyers", text = "Start a 14-day free trial with your business email. No card needed, and every email waits for your approval until you say otherwise." }: { title?: string; text?: string }) {
  return (
    <section className="no-print border-t border-line bg-white">
      <div className="mx-auto flex max-w-6xl flex-col gap-6 px-5 py-16 sm:px-8 md:flex-row md:items-end md:justify-between">
        <div>
          <h2 className="max-w-[24ch] text-[2rem]">{title}</h2>
          <p className="mt-3 max-w-[55ch] text-[17px] text-muted">{text}</p>
        </div>
        <div className="flex flex-wrap gap-3">
          <a href="/signup" className={btn}>Start free trial</a>
          <Link href="/pricing" className={btnGhost}>See pricing</Link>
        </div>
      </div>
    </section>
  );
}
