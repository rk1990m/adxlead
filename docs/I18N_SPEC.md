# Multilingual readiness: German, Spanish and French

Status: ready for translation; no translated pages are published yet.

## What is in place

- `frontend/components/site/meta.ts`: `LOCALES` (today `["en"]`) and `pageMeta()` add `<link rel="alternate"
  hreflang>` for each locale plus `x-default` on every page. Adding a locale adds the hreflang links site-wide.
- Canonical URLs are per page; translated pages will each be canonical to themselves.

## Plan for phase 3 localisation

1. URLs: `/de/...`, `/es/...`, `/fr/...` (sub-folders, not sub-domains), starting with `/`, `/pricing`,
   `/outbound-sales-agent` and `/inbound-sales-agent`.
2. Routing: a route group `app/(site)/[locale]/...` with `generateStaticParams` over `LOCALES.filter(l => l !== "en")`;
   copy moved from components into per-locale dictionaries (`components/site/i18n/{de,es,fr}.ts`).
3. Add the locale to `LOCALES` only when its pages exist, so hreflang never points to a missing page.
4. `<html lang>` per locale; sitemap.ts lists each localised URL; `site_markdown.py` writes `.md` copies per locale.
5. Add the new top-level prefixes to `web/app.py::SITE_PREFIXES` (`/de`, `/es`, `/fr`).
6. Translation: written or reviewed by a native speaker. Never machine-translate legal pages; link the English
   terms and privacy policy until reviewed translations exist.
7. Prices stay in USD (Stripe) for these markets; mention VAT where it applies.
8. GDPR wording for Germany, Netherlands, Nordics, Spain and France: link the DPA; mention EU data handling as it is
   (do not claim EU hosting unless it's true).
