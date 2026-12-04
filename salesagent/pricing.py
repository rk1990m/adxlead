"""Cloudesk Work pricing, mirrored from the Cloudesk Work codebase (Nov 2026).

Source of truth: backend/prisma/service-roles.ts + frontend/src/lib/price-cut.ts
in rk1990m/cloudesk. If prices change there, change PREVIOUS_HOURLY here too.

Rules (owner):
- Every seat is "around 30% off" its previous price, hourly rate rounded to the
  nearest $5. Say "around 30% off", never a flat "30% off every seat".
- "20% OFF New Year Discount", applicable on Monthly Plans, first 12 months, new clients.
- Team discount: 3+ seats 10% off the total, 5+ seats 20%.
- Partner code: 10% off a new client's first payment.
- Never compare with US prices as a percentage.
"""

ROLE_NAMES = {
    "ui-ux-frontend-developer": "UI/UX & Frontend Developer",
    "backend-developer": "Backend Developer",
    "full-stack-developer": "Full Stack Developer",
    "android-app-developer": "Android App Developer",
    "database-data-engineer": "Database & Data Engineer",
    "ecommerce-cms-developer": "E-Commerce & CMS Developer",
    "devops-cloud-engineer": "DevOps & Cloud Engineer",
    "ai-llm-integration-developer": "AI & LLM Integration Developer",
    "webflow-developer": "Webflow Developer",
    "react-native-developer": "React Native Developer",
    "no-code-automation-developer": "No-Code Automation Developer",
    "technical-seo-engineer": "Technical SEO Engineer",
    "data-analyst-bi-developer": "Data Analyst & BI Developer",
    "qa-test-automation-engineer": "QA & Test Automation Engineer",
    "crm-revops-automation-specialist": "CRM & RevOps Automation Specialist",
    "ai-voice-agent-developer": "AI Voice Agent Developer",
    "shopify-plus-cro-developer": "Shopify Plus & CRO Developer",
    "cyber-security-auditor": "Cyber Security Auditor",
    "fractional-cto-architect": "Fractional CTO / Architect",
    "web-scraping-specialist": "Web Scraping Specialist",
    "chrome-extension-developer": "Chrome Extension Developer",
    "flutter-mobile-developer": "Flutter Mobile Developer",
    "workflow-automation-engineer": "Workflow Automation Engineer",
    "wordpress-woocommerce-developer": "WordPress & WooCommerce Developer",
    "ios-swift-developer": "iOS Swift Developer",
    "api-integration-specialist": "API Integration Specialist",
    "golang-backend-developer": "Golang Backend Developer",
}

# Previous list price per hour (struck through on the site)
PREVIOUS_HOURLY = {
    "ui-ux-frontend-developer": 70, "backend-developer": 77, "full-stack-developer": 84,
    "android-app-developer": 73.5, "database-data-engineer": 80.5, "ecommerce-cms-developer": 59.5,
    "devops-cloud-engineer": 87.5, "ai-llm-integration-developer": 105, "webflow-developer": 63,
    "react-native-developer": 77, "no-code-automation-developer": 52.5, "technical-seo-engineer": 37.375,
    "data-analyst-bi-developer": 66.5, "qa-test-automation-engineer": 59.5,
    "crm-revops-automation-specialist": 37.375, "ai-voice-agent-developer": 43.625,
    "shopify-plus-cro-developer": 43.625, "cyber-security-auditor": 49.875,
    "fractional-cto-architect": 74.875, "web-scraping-specialist": 37.375,
    "chrome-extension-developer": 43.625, "flutter-mobile-developer": 43.625,
    "workflow-automation-engineer": 49.875, "wordpress-woocommerce-developer": 37.375,
    "ios-swift-developer": 43.625, "api-integration-specialist": 37.375, "golang-backend-developer": 49.875,
}

# package -> hours per period
PACKAGES = {
    "starter": {"name": "Starter", "weekly": 10, "monthly": 40},
    "growth": {"name": "Growth", "weekly": 20, "monthly": 80},
    "dedicated": {"name": "Dedicated", "weekly": 40, "monthly": 160},
}

NEW_YEAR_PERCENT = 20
NEW_YEAR_MONTHS = 12
PARTNER_PERCENT = 10


def hourly_rate(role):
    """Rate charged today: previous rate minus 30%, rounded to the nearest $5."""
    return round(PREVIOUS_HOURLY[role] * 0.7 / 5) * 5


def team_discount_percent(seats):
    if seats >= 5:
        return 20
    if seats >= 3:
        return 10
    return 0


def _money(x):
    return round(x + 1e-9, 2)


def quote(roles, package="growth", billing="monthly", new_client=True, partner_code=False,
          extra_discount_percent=0, max_extra_discount=0):
    """roles: [{"role": slug, "seats": n}]. Returns a dict with every line and discount.

    Order (same as the Cloudesk Work pricing engine): list -> team discount -> New Year
    discount -> partner code (first payment only) -> extra sales discount (owner-capped).
    """
    if package not in PACKAGES:
        raise ValueError(f"unknown package {package}")
    if billing not in ("weekly", "monthly"):
        raise ValueError("billing must be weekly or monthly")
    hours = PACKAGES[package][billing]
    lines, seats_total, previous_total, list_total = [], 0, 0.0, 0.0
    for item in roles:
        slug, seats = item["role"], int(item.get("seats", 1))
        if slug not in PREVIOUS_HOURLY:
            raise ValueError(f"unknown role {slug}")
        rate = hourly_rate(slug)
        line_total = rate * hours * seats
        prev_total = PREVIOUS_HOURLY[slug] * hours * seats
        lines.append({"role": slug, "name": ROLE_NAMES[slug], "seats": seats, "hours": hours,
                      "hourly": rate, "previous_hourly": PREVIOUS_HOURLY[slug],
                      "total": _money(line_total), "previous_total": _money(prev_total)})
        seats_total += seats
        previous_total += prev_total
        list_total += line_total

    discounts = []
    running = list_total
    team_pct = team_discount_percent(seats_total)
    if team_pct:
        amt = running * team_pct / 100
        discounts.append({"label": f"Team discount ({seats_total} seats)", "percent": team_pct,
                          "amount": _money(amt), "applies": "every cycle"})
        running -= amt
    recurring = running
    ny = billing == "monthly" and new_client
    if ny:
        amt = running * NEW_YEAR_PERCENT / 100
        discounts.append({"label": "20% OFF New Year Discount", "percent": NEW_YEAR_PERCENT,
                          "amount": _money(amt), "applies": f"first {NEW_YEAR_MONTHS} months"})
        running -= amt
    first_year_cycle = running  # price per cycle during the intro period
    first_payment = running
    if partner_code:
        amt = first_payment * PARTNER_PERCENT / 100
        discounts.append({"label": "Partner code", "percent": PARTNER_PERCENT, "amount": _money(amt),
                          "applies": "first payment"})
        first_payment -= amt
    extra = max(0, min(float(extra_discount_percent or 0), float(max_extra_discount or 0)))
    if extra:
        amt = first_payment * extra / 100
        discounts.append({"label": "Special discount", "percent": extra, "amount": _money(amt),
                          "applies": "first payment"})
        first_payment -= amt

    period = "week" if billing == "weekly" else "month"
    return {
        "package": package, "package_name": PACKAGES[package]["name"], "billing": billing, "period": period,
        "hours_per_period": hours, "seats": seats_total, "lines": lines,
        "previous_total": _money(previous_total),           # struck-through price
        "list_total": _money(list_total),                   # today's price, around 30% off
        "price_cut_savings": _money(previous_total - list_total),
        "discounts": discounts,
        "per_period_intro": _money(first_year_cycle),       # per cycle during first 12 months (monthly)
        "per_period_after": _money(recurring),              # per cycle after intro period
        "first_payment": _money(first_payment),
        "total_saving_first_payment": _money(previous_total - first_payment),
        "discount_percent_vs_previous": round((1 - first_payment / previous_total) * 100) if previous_total else 0,
    }


def price_summary_text():
    """Short facts the Writer/Closer may quote."""
    low = min(hourly_rate(r) for r in PREVIOUS_HOURLY)
    high = max(hourly_rate(r) for r in PREVIOUS_HOURLY)
    weekly_low = low * PACKAGES["starter"]["weekly"]
    return (f"Rates run ${low}-${high}/hour depending on role (around 30% off previous prices). "
            f"Weekly packages start at ${weekly_low}/week (Starter, 10 hours). "
            f"Packages: Starter 10h/week or 40h/month, Growth 20h/week or 80h/month, Dedicated 40h/week "
            f"or 160h/month. 20% OFF New Year Discount applicable on Monthly Plans for a new client's first "
            f"12 months. 3+ seats get 10% off the total, 5+ seats 20%.")
