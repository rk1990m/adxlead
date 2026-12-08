# AdxLead Chrome extension: product and technical spec

Status: draft for decision. Nothing built yet.

## Goal

A small companion extension that brings AdxLead to the page a seller is already on: a prospect's website, a Gmail
thread or a LinkedIn company page. It also gives AdxLead a Chrome Web Store listing (discovery, reviews, a backlink).

## What it does (v1)

1. **Audit this website** (any http/https page): runs the same 18 checks as /tools/website-audit on the current site
   and shows the result in the popup, with "Open full report" (the shareable tool link).
2. **Check this domain's email setup**: SPF, DKIM, DMARC and MX for the site's domain, same as /tools/dmarc-checker.
3. **Find published emails**: lists email addresses published on this page and the site's contact/about pages (the
   same rule as the product: only addresses the company publishes, never guessed).
4. **Send to AdxLead** (signed-in users only): adds the company to a chosen campaign as a lead, so the outbound agent
   checks it and writes the first email for approval.
5. **Gmail**: in an open thread, a button "Add sender to AdxLead" that creates an inbound lead in a chosen campaign.

Not in v1: LinkedIn data scraping (against LinkedIn's terms), bulk actions, sending email from the extension.

## Permissions (minimal)

- `activeTab` + `scripting`: read the current page only when the user clicks the extension.
- `storage`: remember the chosen campaign.
- Host permission `https://app.adxlead.com/*` and `https://adxlead.com/*` only (API calls).
- No `<all_urls>`, no background reading of pages, no history, no cookies of other sites.

## How it talks to AdxLead

- Free features (1-3) call the existing public endpoints `/api/v1/public/tools/*` (same limits per IP). The
  website audit runs on the server through `net.fetch_page`, never in the extension.
- Signed-in features (4-5) need a new **extension token**: the user creates it in Settings > Integrations, it is
  stored hashed (SHA-256) like other tokens, scoped to "add lead" only, revocable, and sent as a Bearer header.
  New routes: `POST /api/v1/ext/leads` and `GET /api/v1/ext/campaigns`, both account-scoped, rate-limited, with an
  isolation test (`tests/test_isolation.py`).
- Page text sent to "Send to AdxLead" is limited to the URL and the company name; AdxLead fetches the site itself.

## Privacy and store listing

- Single purpose: "Check a business website and add it to your AdxLead sales pipeline."
- Data use disclosure: the current page URL is sent to AdxLead only when the user clicks a feature; nothing is sold.
- Privacy policy link: https://adxlead.com/privacy (add an "extension" paragraph before publishing).
- Screenshots: popup with audit result, DNS check, "Send to AdxLead" with campaign picker.

## Build

- Manifest V3, TypeScript, Vite, no remote code (store rule).
- Popup in the site theme (slate + lavender, Sora).
- Repo folder `extension/`; release zip built in CI; version tracked in the changelog.

## Effort

About 1-2 weeks: extension UI (3-4 days), token + two API routes + tests (2 days), store listing and review (2-5 days).
