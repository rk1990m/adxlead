# Analytics and Search Console setup (adxlead.com)

## What is tracked, and where

Google Tag Manager (container GTM-WGBP4KCH) runs **only on the public website**, after consent for visitors in the
UK, EU, EEA and Switzerland. The app (app.adxlead.com), sign-in pages, reports, proposals and unsubscribe pages never
load it. Events are pushed to `window.dataLayer` by `frontend/components/site/track.ts`; no names or email addresses
are ever sent.

| Event | When | Parameters |
|---|---|---|
| `tool_used` | A free tool runs a check | `tool` |
| `report_shared` | "Copy share link" or "Print or save as PDF" on a tool result | `tool`, `how` (link / print) |
| `generate_lead` | Early-access/contact form sent, or a tool report emailed | `form` (early_access / tool_report), `tool` |
| `demo_simulated` | The /demo sandbox shows samples | – |
| `signup_started` | "Start 14-day free trial" pressed from the demo or generator | `from` |
| `sign_up` | /welcome reached after creating an account | – |
| `template_copied` | A template or generated email copied | `template` |
| `micro_offer_shown` / `micro_offer_clicked` | The demo offer on pricing and comparison pages | – |

### Make GTM send the new events to GA4

The live GTM tag "GA4 Event - sign_up and generate_lead" fires on the Custom Event trigger
`^(sign_up|generate_lead)$`. To record the new events too:

1. GTM > Triggers > the Custom Event trigger used by that tag > change the event name regex to
   `^(sign_up|generate_lead|tool_used|report_shared|demo_simulated|signup_started|template_copied|micro_offer_shown|micro_offer_clicked)$`
   (keep "Use regex matching" on).
2. GTM > Variables > add Data Layer Variables `tool`, `how`, `from`, `form`, `template`, and add them as event
   parameters on the GA4 event tag.
3. Preview, check the events in Tag Assistant, then Submit and Publish.
4. GA4 > Admin > Events: mark `sign_up` and `generate_lead` as key events once they appear.

### App events (mailbox connected, first campaign, paid upgrade)

`mailbox_connected`, `first_campaign_launched` and `paid_upgrade` happen inside the app, where no tracking runs by
design (privacy policy: no third-party scripts in the app). They are visible today in Admin (accounts, plans, usage).
Sending them to GA4 would need the GA4 Measurement Protocol from the server with an API secret, and a privacy policy
update saying so. Not built; decide first whether you want customer activity in Google Analytics at all.

## Google Search Console

1. Go to https://search.google.com/search-console and add a **Domain** property: `adxlead.com`
   (this is `sc-domain:adxlead.com`; it covers https, http, www and app.).
2. Google shows a TXT record. Add it at the DNS provider for adxlead.com, wait a few minutes, press Verify.
3. Sitemaps > add `https://adxlead.com/sitemap.xml` > Submit.
4. Check Pages > "Why pages aren't indexed" after a few days. App pages are noindex on purpose.
5. URL Inspection > Request indexing for the most important new pages (home, /outbound-sales-agent,
   /inbound-sales-agent, /compare/*), a few a day.

## Bing Webmaster Tools and IndexNow

1. https://www.bing.com/webmasters > Import from Google Search Console (fastest) or add the site and verify.
2. Submit `https://adxlead.com/sitemap.xml`.
3. IndexNow is already wired: the key file is served at `https://adxlead.com/<key>.txt` (key in
   `salesagent/indexnow.py`), and every deploy runs `python -m salesagent.indexnow`, which submits only URLs that are
   new in the sitemap. Bing, Yandex, Seznam and other IndexNow engines receive them.
