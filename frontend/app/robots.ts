import type { MetadataRoute } from "next";

export const dynamic = "force-static";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: "/", disallow: ["/overview", "/today", "/campaigns", "/leads", "/mailboxes", "/emails", "/inbox", "/pipeline", "/calendar", "/cal/", "/bulk",
      "/proposals", "/reports", "/integrations", "/settings", "/admin", "/hunter", "/auditor", "/login", "/signup", "/welcome", "/invite", "/billing", "/support-inbox", "/dashboard/", "/app/", "/verify", "/reset", "/forgot", "/audit/", "/proposal/", "/u/", "/pay/", "/api/", "/classic/"] },
    sitemap: "https://adxlead.com/sitemap.xml",
  };
}
