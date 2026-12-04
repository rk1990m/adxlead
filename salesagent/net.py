"""Shared HTTP helpers."""
from urllib.parse import urlparse

import requests

UA = "Mozilla/5.0 (compatible; CloudeskLeadFinder/1.0; +https://cloudesk.work)"

session = requests.Session()
session.headers.update({"User-Agent": UA, "Accept-Language": "en"})


def get(url, timeout=15, **kw):
    return session.get(url, timeout=timeout, **kw)


def post(url, timeout=30, **kw):
    return session.post(url, timeout=timeout, **kw)


def normalize_url(url):
    if not url:
        return None
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = "http://" + url
    return url


def domain_of(url):
    if not url:
        return None
    host = urlparse(normalize_url(url)).netloc.lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host or None


# Domains that are platforms, not the company's own website
PLATFORM_DOMAINS = {
    "facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "yelp.com",
    "google.com", "goo.gl", "youtube.com", "tiktok.com", "wa.me", "linktr.ee",
    "remoteok.com", "remotive.com", "news.ycombinator.com", "techcrunch.com",
    "crunchbase.com", "clutch.co", "g2.com", "greenhouse.io", "lever.co", "workable.com",
}


def is_platform(domain):
    if not domain:
        return True
    return any(domain == d or domain.endswith("." + d) for d in PLATFORM_DOMAINS)
