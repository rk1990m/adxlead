import type { Metadata } from "next";

/** Languages the site is published in. Add "de", "es" or "fr" here (and their routes) when a translation ships;
 *  every page then gets matching hreflang links. See docs/I18N_SPEC.md. */
export const LOCALES = ["en"] as const;
const languages = (path: string) => ({ ...Object.fromEntries(LOCALES.map((l) => [l, l === "en" ? path : `/${l}${path === "/" ? "" : path}`])), "x-default": path });

/** Metadata for one public page: title, description, canonical, and the same text for share cards
 *  (Open Graph + Twitter), so a shared link never falls back to the site-wide title. */
export function pageMeta({ title, description, path, absolute = false, type = "website" }: {
  title: string; description: string; path: string; absolute?: boolean; type?: "website" | "article";
}): Metadata {
  const shareTitle = absolute ? title : `${title} | AdxLead`;
  const image = { url: "/og.png", width: 1200, height: 630, alt: "AdxLead" };
  return {
    title: absolute ? { absolute: title } : title,
    description,
    alternates: { canonical: path, languages: languages(path) },
    openGraph: { title: shareTitle, description, url: path, siteName: "AdxLead", type, locale: "en_US", images: [image] },
    twitter: { card: "summary_large_image", title: shareTitle, description, images: ["/og.png"] },
  };
}
