import type { MetadataRoute } from "next";
import { GUIDES, SOLUTIONS } from "@/components/site/content";

export const dynamic = "force-static";

const BASE = "https://adxlead.com";

/** Public website pages only. The app and lead-facing pages (reports, proposals, unsubscribe) are never listed. */
export default function sitemap(): MetadataRoute.Sitemap {
  const pages = ["", "/features", "/pricing", "/agencies", "/safety", "/security", "/help", "/about", "/contact",
    "/terms", "/acceptable-use", "/cookies", "/refunds",
    ...SOLUTIONS.map((s) => `/solutions/${s.slug}`), ...GUIDES.map((g) => `/help/${g.slug}`)];
  return pages.map((p) => ({ url: BASE + p, changeFrequency: p === "" ? "weekly" : "monthly", priority: p === "" ? 1 : p.startsWith("/solutions") || p === "/pricing" ? 0.8 : 0.5 }));
}
