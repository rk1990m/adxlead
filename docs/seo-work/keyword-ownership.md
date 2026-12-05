# Keyword ownership: which page targets which search

Status: completed (provisional demand data). Owner: seo-research lane. Date: 2026-12-06.

## Evidence
- US search volumes and competitor rankings from CrakSEO `get_ranked_keywords` (instantly.ai, smartlead.ai, lemlist.com,
  aisdr.com, cazalead.com, theweblead.com), pulled 2026-12-05. Volumes are third-party estimates, US only.
- No Search Console data yet: adxlead.com has no first-party query data (not connected). India demand not measured.

## Two tracks
**Nearer-term (low competition, our existing pages):** free tools, niche "lead generation for X" pages, deliverability guides.
**Head-term / category leadership (high volume, high difficulty, long-term):** "ai lead generation" (1,600), "leads finder" (880),
"email outreach" (590) / "email outreach platforms" (880), "ai sdr" (1,600), "google maps scraper" (2,400), "cold email follow up"
(14,800). A new domain will not rank for these soon; they are owned by named pages now so links and content build up there.

## Ownership map (one primary page per query family)
| Query family | Owner page | Status |
|---|---|---|
| ai lead generation, lead generation software, AdxLead | `/` (home) | title + description + FAQ updated |
| leads finder, ai lead finder, cold email software features | `/features` | title + description updated |
| lead generation software for agencies | `/agencies` | title updated |
| lead generation for web design / SEO / AI automation agencies, IT services, B2B outreach | `/solutions/*` (5) | existing, breadcrumbs added |
| pricing, cost | `/pricing` | prices now in static HTML |
| spf / dkim / dmarc record checker | `/tools/dmarc-checker` | done earlier |
| blacklist checker, domain blacklisted check | `/tools/blacklist-checker` | done earlier |
| email spam checker, spam trigger words | `/tools/email-spam-checker` | done earlier |
| website audit tool, web audit | `/tools/website-audit` | done earlier |
| what is dmarc (9,900) | `/blog/what-is-dmarc` | new article |
| google postmaster tools (6,600) | `/blog/google-postmaster-tools` | new article |
| cold email follow up (14,800), follow up email template | `/blog/cold-email-follow-up` | new article |
| set up spf dkim dmarc (how-to) | `/help/spf-dkim-dmarc` | existing; links to tool and article |

Cannibalisation check: "what is DMARC" is answered briefly on the DMARC checker page and fully in the blog article; the checker
page links to the article for the full answer, so the tool page owns the "checker" intent and the article owns the "what is" intent.

## Not done / next
- Compare pages ("Instantly / Smartlead / lemlist alternative"): deferred, owner has not chosen them yet.
- "google maps scraper" and "ai sdr": no page owns them yet; candidates for future blog posts or a feature page.
- India keyword volumes: one paid call (~$0.05) was offered, not run.
