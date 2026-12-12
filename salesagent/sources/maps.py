"""Local businesses: Google Places (if key) or free OpenStreetMap."""
import logging
import time

from .. import keyusage, net
from . import gmaps_scraper
from ..config import env, key_source

log = logging.getLogger(__name__)

PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# niche -> OpenStreetMap tag filter
OSM_TAGS = {
    "dentist": '["amenity"="dentist"]',
    "doctor": '["amenity"="doctors"]',
    "clinic": '["amenity"="clinic"]',
    "law firm": '["office"="lawyer"]',
    "lawyer": '["office"="lawyer"]',
    "real estate agency": '["office"="estate_agent"]',
    "accountant": '["office"="accountant"]',
    "plumber": '["craft"="plumber"]',
    "electrician": '["craft"="electrician"]',
    "gym": '["leisure"="fitness_centre"]',
    "restaurant": '["amenity"="restaurant"]',
    "salon": '["shop"="hairdresser"]',
    "hotel": '["tourism"="hotel"]',
    "car dealer": '["shop"="car"]',
}

COUNTRY_HINTS = {"uk": "GB", "united kingdom": "GB", "england": "GB", "australia": "AU",
                 "usa": "US", "united states": "US"}

# Country names a Sales Plan market may use -> ISO code. Only used for plan searches (`country_code`), so the
# guess for a campaign's own cities stays as it always was.
COUNTRY_CODES = {
    "india": "IN", "uae": "AE", "united arab emirates": "AE", "bangladesh": "BD", "nepal": "NP", "sri lanka": "LK",
    "pakistan": "PK", "saudi arabia": "SA", "ksa": "SA", "qatar": "QA", "oman": "OM", "kuwait": "KW",
    "bahrain": "BH", "singapore": "SG", "malaysia": "MY", "indonesia": "ID", "thailand": "TH", "vietnam": "VN",
    "philippines": "PH", "hong kong": "HK", "china": "CN", "japan": "JP", "south korea": "KR", "taiwan": "TW",
    "egypt": "EG", "nigeria": "NG", "kenya": "KE", "south africa": "ZA", "morocco": "MA", "turkey": "TR",
    "turkiye": "TR", "russia": "RU", "germany": "DE", "france": "FR", "netherlands": "NL", "belgium": "BE",
    "spain": "ES", "italy": "IT", "portugal": "PT", "ireland": "IE", "poland": "PL", "sweden": "SE",
    "norway": "NO", "denmark": "DK", "finland": "FI", "switzerland": "CH", "austria": "AT", "greece": "GR",
    "canada": "CA", "mexico": "MX", "brazil": "BR", "argentina": "AR", "chile": "CL", "colombia": "CO",
    "new zealand": "NZ", "israel": "IL", "uk": "GB", "united kingdom": "GB", "england": "GB", "australia": "AU",
    "usa": "US", "us": "US", "united states": "US", "united states of america": "US",
}


def country_code(place):
    """ISO code for a Sales Plan place ("Bangladesh", "Dubai, UAE", "Austin, TX"), or None."""
    text = (place or "").strip()
    last = text.split(",")[-1].strip().lower()
    return COUNTRY_CODES.get(text.lower()) or COUNTRY_CODES.get(last) or guess_country(text)


def guess_country(city):
    c = city.lower()
    for hint, code in COUNTRY_HINTS.items():
        if hint in c:
            return code
    # "Austin, TX" style -> US
    parts = [p.strip() for p in city.split(",")]
    if len(parts) > 1 and len(parts[-1]) == 2 and parts[-1].isupper():
        return "US"
    return None


def search_google(niche, city, limit):
    key = env("GOOGLE_PLACES_API_KEY")
    source = key_source("GOOGLE_PLACES_API_KEY")
    try:
        r = _places_post(key, niche, city, limit)
        r.raise_for_status()
    except Exception:
        keyusage.record("places", source, failed=True)
        raise
    keyusage.record("places", source)
    out = []
    for p in r.json().get("places", []):
        out.append({
            "company": (p.get("displayName") or {}).get("text"),
            "website": p.get("websiteUri"),
            "phone": p.get("nationalPhoneNumber"),
            "signal": f"{niche} in {city}; rating {p.get('rating', '?')} "
                      f"({p.get('userRatingCount', 0)} reviews); {p.get('formattedAddress', '')}",
        })
    return out


def _places_post(key, niche, city, limit):
    return net.post(
        PLACES_URL,
        headers={
            "X-Goog-Api-Key": key,
            "X-Goog-FieldMask": "places.displayName,places.websiteUri,places.nationalPhoneNumber,"
                                "places.formattedAddress,places.rating,places.userRatingCount",
        },
        json={"textQuery": f"{niche} in {city}" if city else niche, "pageSize": min(limit, 20)},
    )


def search_osm(niche, city, limit):
    geo = net.get(NOMINATIM_URL, params={"q": city, "format": "json", "limit": 1}).json()
    if not geo:
        log.warning("Could not find city %s", city)
        return []
    s, n, w, e = geo[0]["boundingbox"]
    tag = OSM_TAGS.get(niche.lower(), f'["name"~"{niche}",i]')
    query = f"""[out:json][timeout:60];
nwr{tag}["website"]({s},{w},{n},{e});
out tags center {limit};"""
    time.sleep(1)  # be polite to free services
    data = net.post(OVERPASS_URL, data={"data": query}, timeout=90).json()
    out = []
    for el in data.get("elements", []):
        t = el.get("tags", {})
        if not t.get("name"):
            continue
        out.append({
            "company": t["name"],
            "website": t.get("website") or t.get("contact:website"),
            "phone": t.get("phone") or t.get("contact:phone"),
            "email": t.get("email") or t.get("contact:email"),
            "signal": f"{niche} in {city} (OpenStreetMap)",
        })
    return out[:limit]


def pick_engine(mcfg):
    """scraper (free gosom Google Maps scraper) > google_places (API key) > osm (free). A customer account that saved
    its own Places key searches with it first (its searches then run on its own Google account, not this server)."""
    engine = mcfg.get("engine", "auto")
    if engine in ("auto", "scraper") and key_source("GOOGLE_PLACES_API_KEY") == "own":
        return "google_places"
    if engine in ("auto", "scraper") and gmaps_scraper.available(mcfg.get("scraper", {})):
        return "scraper"
    if engine == "scraper":
        log.warning("Google Maps scraper not found (install Docker); falling back")
    if engine in ("auto", "scraper", "google_places") and env("GOOGLE_PLACES_API_KEY"):
        return "google_places"
    return "osm"


def all_searches(mcfg):
    """The campaign's own niche x city searches, then the Sales Plan's (keyword, place) pairs, each once."""
    out = [(n, c) for c in mcfg.get("cities", []) for n in mcfg.get("niches", [])]
    seen = {(n.lower(), c.lower()) for n, c in out}
    for kw, place in mcfg.get("plan_searches") or []:
        if kw and place and (kw.lower(), place.lower()) not in seen:
            seen.add((kw.lower(), place.lower()))
            out.append((kw, place))
    return out


def hunt(cfg):
    mcfg = cfg.get("hunter", {}).get("maps", {})
    limit = int(mcfg.get("per_search", 20))
    engine = pick_engine(mcfg)
    log.info("Maps engine: %s", engine)
    # "searches" ([niche, city] pairs) is set by the Hunter to skip searches the master database already has.
    # "plan_searches" ([keyword, place] pairs from an approved Sales Plan) come after the campaign's own.
    searches = [tuple(s) for s in mcfg["searches"]] if "searches" in mcfg else \
        all_searches(mcfg)
    if engine == "scraper":
        try:
            for row in gmaps_scraper.scrape(searches, mcfg.get("scraper", {})):
                row.update(source="maps", country=guess_country(row.get("city") or ""))
                yield row
            return
        except Exception as exc:
            log.warning("Google Maps scraper failed (%s); using OpenStreetMap instead", exc)
            engine = "osm"
    use_google = engine == "google_places"
    for niche, city in searches:
        try:
            rows = search_google(niche, city, limit) if use_google else search_osm(niche, city, limit)
        except Exception as exc:  # one bad search should not stop the run
            log.warning("maps search failed for %s / %s: %s", niche, city, exc)
            continue
        for row in rows:
            row.update(source="maps", niche=niche, city=city, country=guess_country(city))
            yield row
