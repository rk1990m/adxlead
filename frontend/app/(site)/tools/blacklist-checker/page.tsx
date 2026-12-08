import { pageMeta } from "@/components/site/meta";
import Link from "next/link";
import { ToolPage } from "@/components/site/tool-page";
import { BlacklistTool } from "@/components/site/tools";

export const metadata = pageMeta({
  title: "Free domain and IP blacklist checker",
  description: "Check if your domain or IP is blacklisted on public spam blocklists in seconds, and learn how to get removed and recover your sender reputation. Free.",
  path: "/tools/blacklist-checker",
});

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
        ["Why domains end up on blocklists", <><p key="w1">Most listings come from a few causes. Sending to old or bought lists, where many addresses no longer exist, produces bounces and spam-trap hits. A hacked website contact form or a weak mailbox password lets someone else send spam from your domain. Sending too many emails too quickly from a new mailbox looks like a spammer&apos;s pattern. And very high complaint rates, people pressing &quot;Report spam&quot;, get noticed fast.</p>
          <p>Each blocklist has its own rules. Some list an address automatically after it hits their traps; others rely on reports. That is why one list may show you and another may not.</p></>],
        ["How to remove your domain or IP from a blacklist", <><p key="r1">First stop the cause, or you will be listed again within days. Change mailbox passwords, add a CAPTCHA or a hidden field to website forms, stop sending to any list you didn&apos;t build yourself, and pause cold email from the affected mailbox.</p>
          <p>Then open the removal page of each list that shows you; the list names in the results link to them. Many lists remove an address automatically after a quiet period, often a day to a week. Others ask you to fill in a short form explaining what you fixed. Never pay a third party for &quot;guaranteed removal&quot;; the lists themselves are free.</p></>],
        ["Recover your sender reputation", <p key="rep1">Coming off a list is the start, not the end. Send less for two to three weeks, only to people most likely to want your email, and watch bounces and replies. Keep SPF, DKIM and DMARC in place (check them with our <Link href="/tools/dmarc-checker">SPF, DKIM and DMARC checker</Link>), and if Gmail matters to you, watch your spam rate in <Link href="/blog/google-postmaster-tools">Google Postmaster Tools</Link>.</p>],
        ["Staying off lists with AdxLead", <p key="a1">AdxLead only emails addresses published on a company&apos;s own site or a public listing, checks that the domain can receive mail before writing, sends at a calm pace from each mailbox, and pauses a mailbox on its own if more than 5% of its recent cold emails bounce. Bounced addresses are never used again. Read how the <Link href="/outbound-sales-agent">outbound sales agent</Link> works.</p>],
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
