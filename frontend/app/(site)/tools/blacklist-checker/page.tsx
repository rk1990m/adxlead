import type { Metadata } from "next";
import { ToolPage } from "@/components/site/tool-page";
import { BlacklistTool } from "@/components/site/tools";

export const metadata: Metadata = {
  title: "Free domain and IP blacklist checker | AdxLead",
  description: "Domain blacklisted check: see if your domain, website IP or mail server is on a public spam blocklist, and find out how to get removed. Free, no sign-up.",
  alternates: { canonical: "/tools/blacklist-checker" },
};

export default function BlacklistChecker() {
  return (
    <ToolPage
      slug="blacklist-checker"
      title="Domain and IP blacklist checker"
      intro={<p>Check if your domain is blacklisted in a few seconds. Type a domain or an IP address. We look up its website and mail server addresses on public spam blocklists and show where it's listed.</p>}
      tool={<BlacklistTool />}
      sections={[
        ["What a blacklist is", <p key="1">Blocklists (often called blacklists) are lists of IP addresses and domains seen sending spam. Many inboxes check them before accepting an email, so a listing can send your email to spam or get it rejected.</p>],
        ["What we check", <><p key="2">For a domain, we check the IP addresses of its website and its mail server, plus the domain itself. You can also enter one IP address directly, such as the server your email is sent from.</p>
          <p>We query free public lists: SpamCop, PSBL, Mailspike, UCEPROTECT level 1, DroneBL, s5h and SURBL. Spamhaus limits free lookups, so check it on <a href="https://check.spamhaus.org/" target="_blank" rel="noopener noreferrer">Spamhaus's own site</a>.</p></>],
        ["If you're listed", <p key="3">Find the cause first: a hacked contact form, a weak mailbox password, or sending to old lists that bounce. Fix it, then use the list's removal page (each list name above links to it). Most lists remove an address on their own once the spam stops.</p>],
        ["Shared addresses", <p key="4">If you send through Google Workspace, Microsoft 365 or a shared web host, the IP addresses belong to them and are shared with many customers. A listing on a shared address is usually theirs to fix. What you control is your domain's reputation: SPF, DKIM, DMARC and low bounce rates.</p>],
      ]}
      faq={[
        ["How do I check if my domain is blacklisted?", "Type your domain above. We look up the domain itself and the IP addresses of its website and mail server on public blocklists, and link each list's removal page."],
        ["What does \"Couldn't check\" mean?", "The list didn't answer in time or limits lookups from our server. It doesn't mean you're listed. Try again later or check on the list's own site."],
        ["My website IP is listed. Does that affect my email?", "Only if your email is sent from the same server. If you use Google Workspace or Microsoft 365, email goes out from their servers, not your website's."],
        ["How do I stay off blacklists?", "Send only to addresses you found on the company's own site, keep bounces low, warm up new mailboxes slowly, and include an unsubscribe line in every cold email."],
        ["Do you save what I check?", "No. Results are kept in memory for a few minutes so a repeat check is quick, then they're gone."],
      ]}
    />
  );
}
