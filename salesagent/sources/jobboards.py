"""Companies hiring developers on LinkedIn, Indeed, Glassdoor and ZipRecruiter.

Uses JobSpy (https://github.com/speedyapply/JobSpy, MIT licence): free, no API key,
no login. LinkedIn is the strictest board and blocks after ~10 pages, so we keep
results per search small and run once a day.
"""
import logging
import time

from .. import net

log = logging.getLogger(__name__)

# country code -> (JobSpy country_indeed, location text)
COUNTRIES = {
    "US": ("USA", "United States"),
    "GB": ("UK", "United Kingdom"),
    "AU": ("Australia", "Australia"),
    "CA": ("Canada", "Canada"),
}

# Countries Indeed/Glassdoor know (JobSpy `country_indeed`), for Sales Plan markets outside COUNTRIES. A market
# Indeed doesn't cover is searched on LinkedIn only (LinkedIn uses the location text).
INDEED_COUNTRIES = {
    "IN": "India", "AE": "United Arab Emirates", "SA": "Saudi Arabia", "QA": "Qatar", "OM": "Oman", "KW": "Kuwait",
    "BH": "Bahrain", "SG": "Singapore", "MY": "Malaysia", "ID": "Indonesia", "TH": "Thailand", "VN": "Vietnam",
    "PH": "Philippines", "HK": "Hong Kong", "PK": "Pakistan", "EG": "Egypt", "NG": "Nigeria", "ZA": "South Africa",
    "MA": "Morocco", "DE": "Germany", "FR": "France", "NL": "Netherlands", "BE": "Belgium", "ES": "Spain",
    "IT": "Italy", "PT": "Portugal", "IE": "Ireland", "PL": "Poland", "SE": "Sweden", "NO": "Norway",
    "DK": "Denmark", "FI": "Finland", "CH": "Switzerland", "AT": "Austria", "NZ": "New Zealand", "MX": "Mexico",
    "BR": "Brazil", "JP": "Japan",
}

# Recruiters and staffing firms are not buyers - skip them
RECRUITER_WORDS = ("staffing", "recruit", "talent", "headhunt", "consulting group", "solutions inc",
                   "teksystems", "robert half", "randstad", "insight global", "dice", "hays",
                   "adecco", "manpower", "kforce", "apex systems", "cybercoders", "jobot",
                   "harnham", "turing", "toptal", "upwork", "crossover", "jobs via")


def is_recruiter(company, extra=()):
    c = (company or "").lower()
    return any(w in c for w in (*RECRUITER_WORDS, *[e.lower() for e in extra]))


def _val(row, key):
    v = row.get(key)
    if v is None:
        return None
    try:
        if v != v:  # NaN from pandas
            return None
    except Exception:
        pass
    s = str(v).strip()
    return s or None


def company_website(row):
    """Prefer the company's own site; job-board company pages are not useful."""
    for key in ("company_url_direct", "company_url"):
        url = _val(row, key)
        if url and not net.is_platform(net.domain_of(url)) \
                and not any(b in url for b in ("indeed.com", "glassdoor.", "ziprecruiter.com")):
            return url
    return None


def _targets(countries, sites):
    """(code, JobSpy country_indeed, location text, sites) for the configured country codes, as always."""
    for code in countries:
        if code not in COUNTRIES:
            continue
        country_indeed, location = COUNTRIES[code]
        # ZipRecruiter only covers US/Canada
        yield code, country_indeed, location, [s for s in sites if s != "zip_recruiter" or code in ("US", "CA")]


def plan_targets(names, sites):
    """Search targets for Sales Plan market countries (names like "UAE", "Bangladesh"). Glassdoor and ZipRecruiter
    only for the countries they always ran in; a country Indeed doesn't know gets LinkedIn only."""
    from .maps import country_code
    out, seen = [], set()
    for name in names or []:
        code = country_code(name)
        if code in COUNTRIES:
            item = next(_targets([code], sites))
        elif code in INDEED_COUNTRIES:
            item = (code, INDEED_COUNTRIES[code], name, [s for s in sites if s in ("indeed", "linkedin")])
        else:
            item = (code, "USA", name, [s for s in sites if s == "linkedin"])   # country_indeed unused by LinkedIn
        if item[3] and (code or name.lower()) not in seen:
            seen.add(code or name.lower())
            out.append(item)
    return out


def hunt(cfg, scrape=None):
    jcfg = cfg.get("hunter", {}).get("job_boards", {})
    if scrape is None:
        try:
            from jobspy import scrape_jobs as scrape
        except ImportError:
            log.warning("JobSpy not installed: pip install python-jobspy")
            return
    sites = jcfg.get("sites", ["indeed", "linkedin", "glassdoor", "zip_recruiter"])
    countries = jcfg.get("countries", cfg.get("target_countries", ["US", "GB", "AU"]))
    # The campaign's own search terms win; without them an approved Sales Plan's job roles (any role) are searched,
    # in the plan's market countries (`plan_countries`, set by the Hunter).
    terms = jcfg.get("search_terms", ["web developer"])
    from_plan = not jcfg.get("search_terms") and bool(jcfg.get("plan_terms"))
    if from_plan:
        terms = list(jcfg["plan_terms"])
    per_search = int(jcfg.get("results_per_search", 15))
    limit = int(jcfg.get("max_results", 60))
    exclude = jcfg.get("exclude_companies", [])
    seen, count = set(), 0
    targets = plan_targets(jcfg.get("plan_countries"), sites) if from_plan and jcfg.get("plan_countries") else None
    for term in terms:
        for code, country_indeed, location, use_sites in targets or _targets(countries, sites):
            try:
                df = scrape(site_name=use_sites, search_term=term, location=location,
                            results_wanted=per_search, hours_old=int(jcfg.get("hours_old", 72)),
                            country_indeed=country_indeed, verbose=0)
            except Exception as exc:
                log.warning("job boards search '%s' in %s failed: %s", term, code, exc)
                continue
            rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df or [])
            for row in rows:
                company = _val(row, "company")
                if not company or company.lower() in seen or is_recruiter(company, exclude):
                    continue
                seen.add(company.lower())
                emails = _val(row, "emails")
                yield {
                    "source": "hiring",
                    "company": company,
                    "website": company_website(row),
                    "email": emails.split(",")[0].strip() if emails else None,
                    "country": code,
                    "city": _val(row, "location"),
                    "niche": f"hiring {term}" if from_plan else "hiring developers",
                    "signal": f"Hiring on {_val(row, 'site') or 'job board'}: {_val(row, 'title')} "
                              f"({_val(row, 'location') or location})",
                    "signal_url": _val(row, "job_url"),
                    **({"_plan_role": term, "_plan_country": location} if from_plan else {}),
                }
                count += 1
                if count >= limit:
                    return
            time.sleep(float(jcfg.get("pause_seconds", 5)))  # go easy on LinkedIn
