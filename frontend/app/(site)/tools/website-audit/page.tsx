import { pageMeta } from "@/components/site/meta";
import Link from "next/link";
import { ToolPage } from "@/components/site/tool-page";
import { AuditTool } from "@/components/site/tools";

export const metadata = pageMeta({
  title: "Free website audit tool for agencies",
  description: "Free website audit: 18 quick checks on any homepage for security, speed, mobile, Google basics and contact options. Find what to fix, or pitch clients.",
  path: "/tools/website-audit",
});

export default function WebsiteAudit() {
  return (
    <ToolPage
      slug="website-audit"
      title="Free website audit tool"
      intro={<p>A quick web audit for any site. Enter an address to get 18 checks on its homepage, in plain English: what works and what's missing.</p>}
      tool={<AuditTool />}
      sections={[
        ["What it checks", <p key="1">Security (HTTPS, insecure files, old scripts), speed and mobile setup, the basics Google reads (title, meta description, main heading, image alt text), how visitors get in touch (form, chat, online booking, WhatsApp) and marketing (visitor tracking, social links).</p>],
        ["Who it's for", <><p key="2">Business owners who want a quick look at their own site, and web design, SEO and marketing agencies who want a short, specific list before they speak to a prospect.</p>
          <p>Agencies use the same checks inside AdxLead: it audits each prospect's site and starts the first email with one real problem it found, instead of a generic pitch.</p></>],
        ["What it doesn't do", <p key="3">It reads the homepage only and measures speed once from our server, so treat it as a first look. For a full speed report, use Google PageSpeed Insights; for a full SEO crawl, use a crawler such as Screaming Frog.</p>],
        ["Using the audit to win web design clients", <><p key="u1">For agencies, the audit is a conversation starter. A business owner rarely knows their booking form is cut off on a phone or that their site has no HTTPS. Pick one or two real problems from the results, not all 18, and mention them in a short, friendly email. Offer to fix them; don&apos;t lecture.</p>
          <p>Proof works better than adjectives. &quot;Your page takes about 8 seconds to load on mobile&quot; is something they can check themselves. &quot;Your website is outdated&quot; is an opinion they can ignore.</p></>],
        ["The checks, grouped", <><p key="g1"><strong>Basics and trust:</strong> HTTPS, insecure files on a secure page, an old footer year, Flash, old jQuery and limited site builders. <strong>Speed and mobile:</strong> whether the homepage loads in under 3 seconds and is set up for phones. <strong>Google search:</strong> a page title, a meta description, a main heading and alt text on images.</p>
          <p><strong>Getting enquiries:</strong> a form on the homepage, live chat, online booking and a WhatsApp link. <strong>Marketing:</strong> visitor tracking and links to social media. For many small businesses the enquiry checks matter most, because that is where customers are lost.</p></>],
        ["Free website audit vs a full SEO audit", <p key="v1">This tool reads one homepage in a few seconds. A full SEO audit crawls every page, looks at search data and backlinks, and takes hours. Use this one to spot obvious problems fast, on your own site or a prospect&apos;s, and to decide whether a deeper look is worth it.</p>],
        ["Run it on every lead automatically", <p key="a1">AdxLead&apos;s outbound agent runs checks like these on every business it finds on Google Maps, writes to the owner about what it found, and links a short report they can open. See <Link href="/solutions/web-design-agencies">AdxLead for web design agencies</Link> or the <Link href="/outbound-sales-agent">outbound sales agent</Link>.</p>],
      ]}
      faq={[
        ["Is the website audit really free?", "Yes. No sign-up and no email needed. There's an hourly limit per visitor so the tool stays fast for everyone."],
        ["Why does it say my site is slow when it feels fast?", "We time one load of the homepage from our server. A first load without cache, or a server far from ours, can be slower than what you see. Run it again or check PageSpeed Insights."],
        ["Can I audit a competitor's website?", "Yes, any public website. We only read the homepage, the same way a browser does."],
        ["Do you store the sites I check?", "No. Results are kept in memory for a few minutes so a repeat check is quick, then they're gone."],
      ]}
    />
  );
}
