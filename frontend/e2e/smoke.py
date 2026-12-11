"""Browser smoke test: every page loads with real API data, no console errors, works on mobile.

Run:  python frontend/e2e/server.py 43199 &   then   python frontend/e2e/smoke.py [out_dir]
"""
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:43199"
SITE_PAGES = ["/features", "/pricing", "/agencies", "/safety", "/security", "/help", "/help/spf-dkim-dmarc", "/about", "/contact",
              "/terms", "/acceptable-use", "/trial", "/dpa", "/cookies", "/refunds", "/solutions/developers-it-services", "/solutions/b2b-outreach",
              "/tools", "/tools/dmarc-checker", "/tools/blacklist-checker", "/tools/email-spam-checker", "/tools/website-audit",
              "/blog", "/blog/cold-email-follow-up", "/blog/what-is-dmarc", "/blog/google-postmaster-tools"]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/adx-shots")
OUT.mkdir(parents=True, exist_ok=True)
PAGES = [("/overview", "Overview"), ("/today", "Today"), ("/hunter", "Lead Hunter"), ("/auditor", "Website Auditor"),
         ("/leads", "Leads"), ("/leads/view?id=4", "Test SaaS Startup"), ("/emails", "Emails"), ("/campaigns", "Campaigns"), ("/campaigns/edit?id=2", "Test SEO Studio"), ("/campaigns/new", "Create a campaign"),  ("/mailboxes", "Mailboxes"),
         ("/inbox", "Inbox"), ("/inbound", "Inbound leads"), ("/settings?tab=crm", "Settings"), ("/pipeline", "Sales Pipeline"), ("/calendar", "Calendar"), ("/bulk", "Bulk email"), ("/proposals", "Proposals"), ("/billing", "Account and plan"),
         ("/proposals/edit?id=1", "Proposal for"), ("/reports", "Reports"), ("/settings?tab=integrations", "Settings"),
         ("/settings?tab=general", "Settings"), ("/settings?tab=security", "Settings"), ("/admin", "Admin")]
problems = []


EXPECTED_400 = ("/api/v1/auth/signup",)      # the smoke test checks that a Gmail sign-up is refused


def watch(page, tag):
    page.on("console", lambda m: m.type == "error" and not ("400" in m.text and any(x in (m.location or {}).get("url", "") for x in EXPECTED_400))
            and problems.append(f"{tag} console: {m.text[:200]}"))
    page.on("pageerror", lambda e: problems.append(f"{tag} pageerror: {e}"))
    page.on("response", lambda r: "/api/" in r.url and r.status >= 500 and problems.append(f"{tag} {r.status} {r.url}"))


with sync_playwright() as p:
    browser = p.chromium.launch()
    # public home page, logged out, desktop + mobile
    for vp, size in (("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})):
        ctx = browser.new_context(viewport=size, reduced_motion="reduce")
        ctx.route(re.compile(r"https://[^/]*(googletagmanager|google-analytics)\.com/.*"), lambda r: r.fulfill(body="", content_type="application/javascript"))  # no outside calls in tests
        page = ctx.new_page()
        watch(page, f"home-{vp}")
        page.goto(BASE + "/")
        expect(page.get_by_role("heading", level=1)).to_contain_text("Your AI sales agent")
        page.get_by_role("radio", name="US dollars").click()
        expect(page.get_by_text("$149").first).to_be_visible()
        page.get_by_role("radio", name="Indian rupees").click()
        expect(page.get_by_text("₹5,999").first).to_be_visible()
        if page.evaluate("!(window.dataLayer || []).some(e => e && e.event === 'gtm.js')"):
            problems.append(f"home {vp}: Google Tag Manager didn't start")
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        if overflow > 1:
            problems.append(f"home {vp}: page overflows horizontally by {overflow}px")
        page.screenshot(path=str(OUT / f"{vp}-home.png"), full_page=True)
        # every public page loads, with one h1, no console errors and no sideways scroll
        for path in SITE_PAGES:
            page.goto(BASE + path)
            if page.get_by_role("heading", level=1).count() != 1:
                problems.append(f"site {vp} {path}: needs exactly one h1")
            ov = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            if ov > 1:
                problems.append(f"site {vp} {path}: overflows by {ov}px")
        if vp == "desktop":
            page.goto(BASE + "/pricing")
            page.get_by_role("link", name="Start with Growth").click()
            page.wait_for_url(lambda u: "/signup" in u)
            page.wait_for_timeout(3200)                      # the form refuses sign-ups filled in under 3 seconds
            page.get_by_label("Your name").fill("E2E Tester")
            page.get_by_label("Company").fill("E2E Agency")
            page.get_by_label("Work email").fill("e2e@gmail.com")
            page.get_by_role("textbox", name="Password").fill("a long e2e password phrase")
            page.get_by_role("checkbox").check()
            page.get_by_role("button", name="Create account").click()
            expect(page.get_by_text("free mailboxes like Gmail")).to_be_visible()
            page.goto(BASE + "/contact")
            page.get_by_label("Work email").fill(f"e2e{int(time.time())}@agency.example")
            page.get_by_role("button", name="Send message").click()
            expect(page.get_by_text("Thanks, we have your message")).to_be_visible()
            page.goto(BASE + "/")
            page.get_by_role("button", name="Solutions").click()
            page.get_by_role("link", name="Web design agencies").first.click()
            expect(page.get_by_role("heading", level=1)).to_contain_text("slow or broken website")
        ctx.close()
    for vp, size in (("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})):
        ctx = browser.new_context(viewport=size)
        ctx.route(re.compile(r"https://[^/]*(googletagmanager|google-analytics)\.com/.*"), lambda r: r.fulfill(body="", content_type="application/javascript"))  # no outside calls in tests
        page = ctx.new_page()
        watch(page, vp)
        page.goto(BASE + "/login")
        page.get_by_label("Email").fill("admin")
        page.get_by_role("textbox", name="Password").fill("e2e-test-password")
        page.get_by_role("button", name="Log in").click()
        page.wait_for_url(lambda u: "/login" not in u)
        for path, heading in PAGES:
            page.goto(BASE + path)
            try:
                expect(page.get_by_role("heading", level=1).first).to_contain_text(heading, timeout=8000)
            except AssertionError as exc:
                problems.append(f"{vp} {path}: heading missing ({exc})")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(300)
            overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            if overflow > 1:
                problems.append(f"{vp} {path}: page overflows horizontally by {overflow}px")
            name = (path.strip("/").replace("/", "_").replace("?", "_").replace("=", "-") or "overview")
            page.screenshot(path=str(OUT / f"{vp}-{name}.png"), full_page=vp == "desktop")
        ctx.close()

    # functional checks on desktop
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.route(re.compile(r"https://[^/]*(googletagmanager|google-analytics)\.com/.*"), lambda r: r.fulfill(body="", content_type="application/javascript"))  # no outside calls in tests
    page = ctx.new_page()
    watch(page, "flow")
    page.goto(BASE + "/login")
    page.get_by_label("Email").fill("admin")
    page.get_by_role("textbox", name="Password").fill("e2e-test-password")
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(lambda u: "/login" not in u)

    page.goto(BASE + "/leads")
    page.get_by_placeholder("Search company").fill("Bakery")
    expect(page.get_by_text("Test Bakery").first).to_be_visible()
    expect(page.get_by_text("Test Law Group").filter(visible=True)).to_have_count(0)

    page.goto(BASE + "/proposals/edit?id=3")      # draft deal
    expect(page.get_by_text("First payment").first).to_be_visible()
    before = page.locator("section[aria-label='Proposal preview']").inner_text()
    page.get_by_role("button", name="weekly").click()
    page.wait_for_timeout(900)
    after = page.locator("section[aria-label='Proposal preview']").inner_text()
    if before == after:
        problems.append("flow: switching to weekly did not change the live quote")
    if "New Year" in after:
        problems.append("flow: weekly quote still shows the New Year discount")
    page.get_by_role("button", name="monthly").click()
    page.wait_for_timeout(900)
    if "20% OFF New Year Discount" not in page.locator("section[aria-label='Proposal preview']").inner_text():
        problems.append("flow: monthly quote is missing the 20% OFF New Year Discount line")
    page.get_by_role("button", name="Save draft").click()
    expect(page.get_by_text("Draft saved.")).to_be_visible()
    page.get_by_role("button", name="Send proposal").click()
    expect(page.get_by_role("dialog")).to_contain_text("Send proposal to")
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()   # never actually send in tests

    page.goto(BASE + "/settings?tab=general")
    links = page.get_by_role("button", name="Links and the next step")       # sections open and close on their heading
    if links.get_attribute("aria-expanded") != "true":
        links.click()
    link = f"https://calendly.com/test/{int(time.time())}"
    page.get_by_label("Calendly link").fill(link)
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text("Settings saved.")).to_be_visible()
    page.reload()
    expect(page.get_by_label("Calendly link")).to_have_value(link)
    expect(page.get_by_role("tab", name="Lead sources")).to_have_count(0)        # targets live in campaigns
    page.goto(BASE + "/settings?tab=hunter")
    expect(page).to_have_url(BASE + "/campaigns")

    # admin panel: owner only, AI keys live here (not in Integrations)
    if page.evaluate("typeof window.dataLayer !== 'undefined'"):
        problems.append("Google Tag Manager runs inside the app")
    page.goto(BASE + "/admin")
    expect(page.get_by_role("heading", name="AI for all accounts")).to_be_visible()
    expect(page.get_by_role("cell", name="You", exact=False).first).to_be_visible()
    page.screenshot(path=str(OUT / "desktop-admin.png"), full_page=True)
    page.goto(BASE + "/settings?tab=integrations")
    expect(page.get_by_text("The AI writes emails", exact=False)).to_have_count(0)

    page.goto(BASE + "/inbox")
    expect(page.get_by_text("Test Shopify Store").first).to_be_visible()

    # campaigns: the 5-step wizard, start / pause / stop, filter leads
    page.goto(BASE + "/campaigns/new")
    name = f"E2E Campaign {int(time.time())}"
    page.get_by_label("Campaign name").fill(name)
    page.get_by_label("Offer in one or two lines").fill("Bookkeeping for small dental practices.")
    page.get_by_role("button", name="Next: Prices and who buys").click()
    page.get_by_role("button", name="My price list").click()
    page.get_by_role("button", name="Add item").click()
    page.get_by_label("Item 1 name").fill("Monthly bookkeeping")
    page.get_by_label("Item 1 price").fill("250")
    page.get_by_label("Item 1 billing").select_option("monthly")
    page.get_by_role("button", name="Bank transfer").click()
    page.get_by_label("How to pay").fill("Bank: Test Bank")
    page.get_by_label("Business types").fill("dentist, orthodontist")      # a comma makes chips
    page.get_by_label("Cities").fill("Leeds, UK")
    page.get_by_label("Cities").press("Enter")
    expect(page.get_by_role("button", name="Remove orthodontist")).to_be_visible()
    expect(page.get_by_role("button", name="Remove Leeds, UK")).to_be_visible()
    expect(page.get_by_role("complementary", name="Campaign summary")).to_contain_text("2 business types, 1 city")
    page.get_by_role("button", name="Next: Sending").click()
    expect(page.get_by_text("Main mailbox").first).to_be_visible()
    expect(page.get_by_role("complementary", name="Campaign summary")).to_contain_text("1 item in USD")
    page.get_by_role("button", name="Create campaign", exact=True).click()
    expect(page.get_by_text("Start it from the list")).to_be_visible()
    row = page.locator("section", has_text=name).first
    expect(row.get_by_text("Not started")).to_be_visible()
    row.get_by_role("button", name="Start sending").click()
    page.get_by_role("dialog").get_by_role("button", name="Start campaign").click()
    page.get_by_role("dialog").get_by_role("button", name="Done").click()
    expect(row.get_by_text("Running")).to_be_visible()
    row.get_by_role("button", name="Pause").click()
    page.get_by_role("dialog").get_by_role("button", name="Pause").click()
    expect(row.get_by_text("Paused", exact=True)).to_be_visible()
    row.get_by_role("button", name="Stop").click()
    page.get_by_role("dialog").get_by_role("button", name="Stop campaign").click()
    expect(row.get_by_text("Stopped")).to_be_visible()

    # deliverability: a mailbox with missing DNS shows the fixes; a bounced one shows why it paused
    page.goto(BASE + "/mailboxes")
    row = page.locator("li", has_text="asha@seo-studio.example").first
    expect(row.get_by_text("held to 10 a day")).to_be_visible()
    row.get_by_role("button", name="How to fix").click()
    expect(row.get_by_text("v=spf1 include:_spf.google.com ~all")).to_be_visible()
    expect(row.get_by_text("v=DMARC1; p=none; rua=mailto:dmarc@seo-studio.example")).to_be_visible()
    expect(page.get_by_text("Paused automatically: 3 of 25 cold emails bounced")).to_be_visible()
    page.screenshot(path=str(OUT / "desktop-mailbox-health.png"), full_page=True)

    # a shared mailbox from Settings
    page.goto(BASE + "/mailboxes")
    page.get_by_role("button", name="Add cold mailbox").click()
    page.get_by_label("Login (email address)").fill(f"e2e{int(time.time())}@rank.example")
    page.get_by_role("textbox", name="App password").fill("app-pass-123")
    page.get_by_label("SMTP server").fill("smtp.rank.example")
    page.get_by_role("dialog").get_by_role("button", name="Add mailbox").click()
    expect(page.get_by_text("Any campaign can use it now.")).to_be_visible()

    # the hot leads email: replies, proposals and payments come from it, never cold emails
    page.get_by_role("button", name="Add hot leads email").click()
    expect(page.get_by_role("radio", name="Hot leads", exact=False)).to_be_checked()
    expect(page.get_by_label("Cold emails per day")).to_have_count(0)
    page.get_by_label("Login (email address)").fill(f"hot{int(time.time())}@rank.example")
    page.get_by_role("textbox", name="App password").fill("app-pass-123")
    page.get_by_label("SMTP server").fill("smtp.rank.example")
    page.get_by_role("dialog").get_by_role("button", name="Add mailbox").click()
    expect(page.get_by_text("Hot leads get answers from it now.")).to_be_visible()
    expect(page.get_by_text("answers hot leads for campaigns", exact=False)).to_be_visible()
    page.screenshot(path=str(OUT / "desktop-mailbox-roles.png"), full_page=True)
    page.goto(BASE + "/campaigns/edit?id=2")
    page.get_by_role("button", name="Sending", exact=False).first.click()
    expect(page.get_by_role("group", name="Hot leads emails")).to_contain_text("hot")
    expect(page.get_by_role("button", name="Add a new mailbox")).to_have_count(0)        # mailboxes are set up in the left menu only
    # an agency with several people: tick a second hot leads email for this campaign
    page.goto(BASE + "/mailboxes")
    page.get_by_role("button", name="Use for hot leads").nth(1).click()
    expect(page.get_by_text("now answers hot leads", exact=False)).to_be_visible()
    page.goto(BASE + "/campaigns/edit?id=2")
    page.get_by_role("button", name="Sending", exact=False).first.click()
    hot = page.get_by_role("group", name="Hot leads emails")
    expect(hot.get_by_role("checkbox")).to_have_count(2)
    expect(hot).to_contain_text("2 picked")
    hot.get_by_role("checkbox").first.uncheck()
    expect(hot).to_contain_text("1 picked")
    page.goto(BASE + "/settings?tab=mailboxes")
    expect(page).to_have_url(BASE + "/mailboxes")
    page.goto(BASE + "/settings?tab=integrations")
    expect(page.get_by_role("heading", name="Add this to your website's DNS")).to_be_visible()
    page.get_by_role("heading", name="Add this to your website's DNS").scroll_into_view_if_needed()
    page.screenshot(path=str(OUT / "desktop-link-dns.png"), full_page=True)
    expect(page.locator("main").get_by_text("Bulk email").filter(visible=True)).to_have_count(1)   # only the tab, no Integrations card (sidebar link is outside main)

    # bulk email: its own tab, step-by-step, cold emails never go through it
    page.goto(BASE + "/settings?tab=bulk")
    expect(page.get_by_text("Not set up").first).to_be_visible()
    page.get_by_text("Mailchimp", exact=True).click()
    expect(page.get_by_text("Saved.")).to_be_visible()
    expect(page.get_by_text("Open Extras, then API keys.")).to_be_visible()
    expect(page.get_by_label("Mailchimp API key")).to_be_visible()
    page.get_by_text("Brevo", exact=True).click()
    expect(page.get_by_text("Open the API keys tab", exact=False)).to_be_visible()
    page.screenshot(path=str(OUT / "desktop-bulk-email.png"), full_page=True)

    page.goto(BASE + "/leads")
    page.get_by_role("combobox", name="Campaign").select_option(label="Test SEO Studio")
    expect(page.get_by_text("Test Physio Leeds").filter(visible=True).first).to_be_visible()
    expect(page.get_by_text("Test Bakery").filter(visible=True)).to_have_count(0)
    page.get_by_role("combobox", name="Campaign").select_option(label="All campaigns")

    # a proposal from the campaign's own price list
    page.goto(BASE + "/proposals/edit?lead=12")
    page.get_by_label("Include SEO setup").check()
    page.get_by_label("Include Monthly SEO").check()
    expect(page.locator("section[aria-label='Proposal preview']")).to_contain_text("£800.00")
    expect(page.locator("section[aria-label='Proposal preview']")).to_contain_text("Then £300.00 per month, with a reminder email before each payment")
    page.get_by_role("button", name="Save draft").click()
    expect(page.get_by_text("Draft saved.")).to_be_visible()
    page.wait_for_url(lambda u: "id=" in u)
    page.get_by_role("button", name="Send proposal").click()
    expect(page.get_by_role("dialog")).to_contain_text("£800.00")
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()   # never actually send in tests
    page.screenshot(path=str(OUT / "desktop-list-proposal.png"), full_page=True)
    ctx.close()
    browser.close()

print("\n".join(problems) if problems else "ALL CLEAN")
print(f"screenshots: {OUT}")
sys.exit(1 if problems else 0)
