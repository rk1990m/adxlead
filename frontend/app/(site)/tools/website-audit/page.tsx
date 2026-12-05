import type { Metadata } from "next";
import { ToolPage } from "@/components/site/tool-page";
import { AuditTool } from "@/components/site/tools";

export const metadata: Metadata = {
  title: "Free website audit tool: 18 quick checks | AdxLead",
  description: "Free web audit for any website: HTTPS, speed, mobile, title and meta description, contact form, chat, booking, WhatsApp and analytics. No sign-up.",
  alternates: { canonical: "/tools/website-audit" },
};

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
