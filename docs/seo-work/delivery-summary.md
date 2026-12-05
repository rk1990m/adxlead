# Delivery summary: adxlead.com SEO, AEO and GEO pass

Date: 2026-12-06. Status: implemented locally, tests passed, pushed to GitHub. Not yet live. Owner of next steps: Rohit.

## Outcome
- Every public page: clean title (brand once), description 70 to 165 characters, canonical, one H1, favicon, share image,
  Open Graph and Twitter card. Details: [audit-and-changes.md](audit-and-changes.md).
- Structured data: Organization, WebSite, SoftwareApplication with price range, FAQPage, BreadcrumbList, BlogPosting.
- Pricing now readable without JavaScript (prices in static HTML, generated from plans.py).
- AEO: direct answers for "What is AdxLead?" and "How much does it cost?"; three answer-first articles.
- GEO: one entity description across schema, home FAQ and llms.txt.
- Markdown profile: `.md` for all 33 public pages, `/sitemap.md`, six topic maps, `/llms.txt`, comments in robots.txt and
  sitemap.xml. Details: [markdown-delivery.md](markdown-delivery.md).
- Keyword-to-page ownership, nearer-term and head-term tracks: [keyword-ownership.md](keyword-ownership.md).

## Coverage (27 skills)
17 completed, 3 blocked on owner inputs, 2 deferred by owner, 5 not applicable. Full ledger: `orchestration-ledger.json`.

## Next, in order
1. Deploy (`git pull && sudo bash deploy/update.sh`) and finish HTTPS (certbot reinstall + redirect). Until HTTPS works, Google
   sees "Not secure" and canonical URLs point to https.
2. Live checks: open `/llms.txt`, `/sitemap.md`, `/features.md` (text, not HTML); paste 3 URLs into Google's Rich Results Test.
3. Connect Google Search Console for adxlead.com, submit `sitemap.xml`. This unblocks the first-party baseline.
4. Content: compare pages (if approved), a "google maps scraper" and an "AI SDR" page, India keyword check.
5. Links: share the free tools where agencies ask about deliverability; this is the main authority lever for a new domain.

## Not claimed
No ranking, AI citation or traffic change is claimed; there is no baseline yet. Search volumes are US estimates.
