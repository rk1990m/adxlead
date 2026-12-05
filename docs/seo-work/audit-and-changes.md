# Site audit and changes (SEO, AEO, GEO)

Status: implemented locally and pushed to GitHub; not yet live. Owner: router (seo) with technical, page, content, schema,
images, architecture, AEO and GEO lanes. Date: 2026-12-06. Scope: the 33 indexable public pages of adxlead.com
(the app pages are noindex and out of scope).

## Findings (before) and what changed
| # | Finding (evidence: built HTML in frontend/out, 2026-12-06) | Severity | Change |
|---|---|---|---|
| 1 | Every page title had the brand twice ("... \| AdxLead · AdxLead") | important | Site layout title template "%s \| AdxLead"; page titles no longer add the brand; brand-first titles use absolute titles |
| 2 | Home title 85 characters, home description 198 | important | Home: "AdxLead: AI lead generation and cold email for agencies" + 150-character description |
| 3 | Legal pages had 28 to 41 character descriptions; features, DMARC checker and one article over 165 | minor | All descriptions now 70 to 165 characters |
| 4 | No favicon, no Apple touch icon | important | `app/icon.svg`, `app/apple-icon.png` (logo, slate) |
| 5 | No share image or Twitter card | important | `public/og.png` (1200x630), Open Graph and Twitter card on every page, articles typed `article` |
| 6 | Pricing page rendered no prices without JavaScript | important | Build-time copy of the plans (`plans.generated.json`, generated from `plans.py`, test keeps them equal) renders in static HTML; the API still replaces it after load |
| 7 | No Organization / WebSite / SoftwareApplication schema | important | Organization + WebSite on every page, SoftwareApplication with AggregateOffer (USD, from plans.py) on home |
| 8 | No breadcrumbs schema | minor | BreadcrumbList on blog posts, help guides, tools and solutions pages |
| 9 | Home FAQ had no direct "What is AdxLead?" or price answer (AEO) | important | Two FAQ answers added, visible on the page and in FAQPage schema; price answer computed from plans.py |
| 10 | Entity description differed between places (GEO) | minor | One description used in Organization schema, home FAQ and llms.txt |
| 11 | Solutions meta descriptions were cut mid-word at 158 characters | minor | Cut at a word boundary |
| 12 | Blog article JSON-LD pointed to a non-existent image | minor | Points to /og.png; author/publisher reference the Organization |

## Checked and fine
One H1 per page; canonical on every page; robots.txt blocks the app and private paths; sitemap.xml lists every public page;
internal links between tools, guides and articles; GTM only on public pages.

## Limitations
- Not live: HTTPS was still missing on adxlead.com at the time (certbot reinstall pending). Live checks not run.
- No Search Console / analytics baseline; no AI-answer baseline. Nothing here proves ranking, citation or traffic.
- Schema validated as JSON only; Google Rich Results Test not run (needs a live URL).
