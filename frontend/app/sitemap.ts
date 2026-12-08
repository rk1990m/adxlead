import type { MetadataRoute } from "next";
import { GUIDES, SOLUTIONS } from "@/components/site/content";
import { TOOLS } from "@/components/site/tools-list";
import { POSTS } from "@/components/site/blog";
import { COMPARES } from "@/components/site/compare-data";

export const dynamic = "force-static";

const BASE = "https://adxlead.com";

/** Public website pages only. The app and lead-facing pages (reports, proposals, unsubscribe) are never listed. */
export default function sitemap(): MetadataRoute.Sitemap {
  const pages = ["", "/features", "/pricing", "/agencies", "/outbound-sales-agent", "/inbound-sales-agent", "/proposal-and-payments",
    "/compare", ...COMPARES.map((c) => `/compare/${c.slug}`), "/safety", "/security", "/help", "/about", "/contact",
    "/terms", "/privacy", "/acceptable-use", "/trial", "/dpa", "/cookies", "/refunds", "/tools", ...TOOLS.map((t) => `/tools/${t.slug}`), "/blog", ...POSTS.map((p) => `/blog/${p.slug}`),
    ...SOLUTIONS.map((s) => `/solutions/${s.slug}`), ...GUIDES.map((g) => `/help/${g.slug}`)];
  const dates = Object.fromEntries(POSTS.map((p) => [`/blog/${p.slug}`, p.date]));
  return pages.map((p) => ({ url: BASE + p, ...(dates[p] ? { lastModified: dates[p] } : {}), changeFrequency: p === "" ? "weekly" : "monthly", priority: p === "" ? 1 : p.startsWith("/solutions") || p.startsWith("/tools") || p.startsWith("/compare") || ["/pricing", "/features", "/agencies", "/outbound-sales-agent", "/inbound-sales-agent", "/proposal-and-payments"].includes(p) ? 0.8 : 0.5 }));
}
