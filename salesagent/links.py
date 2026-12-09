"""The address the public links in a campaign's emails use (unsubscribe, report, proposal, payment, booking).

One account can run several businesses, each on its own domain, so a campaign may set its own link domain
(campaign settings `sending.link_domain`, e.g. https://link.secondbusiness.com). Empty = the account's
Settings > Integrations > Website "Public address" (PUBLIC_BASE_URL). Never the app's own domain.
"""
import contextvars
import re
from urllib.parse import urlparse

from . import config
from .config import env

HOST_RE = re.compile(r"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
APP_DOMAINS = ("adxlead.com",)          # the platform's own domain is never a user's link address


def clean(url):
    """A link domain as the user typed it -> "https://host" or "". Raises ValueError when it can't be one."""
    u = str(url or "").strip().rstrip("/")
    if not u:
        return ""
    if "://" not in u:
        u = "https://" + u
    p = urlparse(u)
    host = (p.hostname or "").lower()
    if p.scheme != "https" or not HOST_RE.match(host) or p.port or p.username or p.path not in ("", "/") \
            or p.query or p.fragment:
        raise ValueError("The link domain must be a plain address like https://link.yourbusiness.com")
    if any(host == d or host.endswith("." + d) for d in APP_DOMAINS):
        raise ValueError("Use an address on your own domain, e.g. https://link.yourbusiness.com")
    return f"https://{host}"


def account_base():
    return (env("PUBLIC_BASE_URL") or "").strip().rstrip("/")


def of_campaign_settings(settings):
    """The campaign's own link domain from its saved settings, or ""."""
    try:
        return clean(((settings or {}).get("sending") or {}).get("link_domain"))
    except ValueError:
        return ""


# The campaign being worked on (set by campaigns.for_lead), for code deep inside the writer that only has the lead.
# Stored with the account scope it was set under, so it is never read while another account runs.
_current = contextvars.ContextVar("link_campaign", default=None)


def remember(cfg):
    _current.set((config._account_env.get(), (cfg or {}).get("link_base") or ""))


def base(cfg=None):
    """The link address for this campaign's emails: its own link domain, else the account's Public address."""
    if cfg is not None:
        own = cfg.get("link_base") or ""
    else:
        cur = _current.get()
        own = cur[1] if cur and cur[0] is config._account_env.get() else ""
    return (own or account_base()).rstrip("/")


def all_bases(conn):
    """Every link address this account uses: its Public address and each campaign's own link domain."""
    import json
    out = [account_base()] if account_base() else []
    for row in conn.execute("SELECT settings FROM campaigns"):
        try:
            own = of_campaign_settings(json.loads(row[0] or "{}"))
        except ValueError:
            own = ""
        if own and own not in out:
            out.append(own)
    return out


def host(url):
    return (urlparse(url or "").hostname or "").lower()
