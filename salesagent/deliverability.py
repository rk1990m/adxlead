"""Is a mailbox safe to send cold email from? Checks its domain's DNS (SPF, DKIM, DMARC, MX).

Without SPF and DMARC, Gmail and Outlook push cold email to spam or reject it, and the domain's reputation
suffers for months. A mailbox whose domain fails those checks is held to LIMITED_CAP cold emails a day until
it's fixed (replies and proposals are never held). DKIM can only be found when we guess the selector, so a
missing DKIM is reported as "not found", not as a failure.
"""
import logging
from datetime import datetime, timezone

log = logging.getLogger(__name__)

LIMITED_CAP = 10
FREE = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "live.com", "msn.com",
        "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "yandex.com", "gmx.com", "mail.com", "rediffmail.com"}
DKIM_SELECTORS = ["google", "selector1", "selector2", "default", "k1", "zoho", "zmail", "s1", "s2", "dkim", "mail", "smtp",
                  "protonmail", "mandrill", "sendgrid", "mxvault"]
# SMTP host fragment -> (SPF include it needs, provider name, where DKIM is turned on)
PROVIDERS = [
    ("google", "_spf.google.com", "Google Workspace", "Google Admin > Apps > Google Workspace > Gmail > Authenticate email"),
    ("gmail", "_spf.google.com", "Google Workspace", "Google Admin > Apps > Google Workspace > Gmail > Authenticate email"),
    ("office365", "spf.protection.outlook.com", "Microsoft 365", "Microsoft 365 Defender > Email authentication > DKIM"),
    ("outlook", "spf.protection.outlook.com", "Microsoft 365", "Microsoft 365 Defender > Email authentication > DKIM"),
    ("zoho", "zoho", "Zoho Mail", "Zoho Mail Admin > Domains > Email configuration > DKIM"),
    ("sendgrid", "sendgrid.net", "SendGrid", "SendGrid > Settings > Sender authentication"),
    ("mailgun", "mailgun.org", "Mailgun", "Mailgun > Sending > Domains > DNS records"),
    ("amazonaws", "amazonses.com", "Amazon SES", "Amazon SES > Verified identities > DKIM"),
    ("hostinger", "_spf.mail.hostinger.com", "Hostinger", "Hostinger hPanel > Emails > DNS settings"),
]


class LookupFailed(Exception):
    pass


def _txt(name):
    """TXT records for a name ([] when there are none). Raises LookupFailed when DNS itself fails."""
    try:
        import dns.exception
        import dns.resolver
    except ImportError:
        raise LookupFailed("dnspython is not installed")
    try:
        answers = dns.resolver.resolve(name, "TXT", lifetime=5)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        return []
    except dns.exception.DNSException as exc:
        raise LookupFailed(str(exc))
    return ["".join(s.decode("utf-8", "replace") for s in r.strings) for r in answers]


def provider_for(smtp_host):
    h = (smtp_host or "").lower()
    return next((p for p in PROVIDERS if p[0] in h), None)


def check_domain(domain, smtp_host="", lookup=None, has_mx=None, selectors=()):
    """Returns {domain, level: ok|warning|bad|unknown, limited, free, spf, dkim, dmarc, mx, fixes, summary, checked_at}."""
    domain = (domain or "").lower().strip().rstrip(".")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not domain or "." not in domain:
        return {"domain": domain, "level": "unknown", "limited": False, "free": False, "summary": "No address to check yet.", "checked_at": now}
    if domain in FREE:
        return {"domain": domain, "level": "bad", "limited": True, "free": True, "checked_at": now, "fixes": [],
                "summary": f"Free {domain} addresses can't be set up for cold email and get flagged quickly. "
                           "Use an address on your own domain (for example you@yourbusiness.com)."}
    look = lookup or _txt
    prov = provider_for(smtp_host)
    try:
        spf_records = [t for t in look(domain) if t.lower().startswith("v=spf1")]
        dmarc_records = [t for t in look(f"_dmarc.{domain}") if t.lower().startswith("v=dmarc1")]
        selectors = (list(selectors) + [s for s in ("google",) if prov and prov[2] == "Google Workspace"] + DKIM_SELECTORS)
        dkim = next((s for s in dict.fromkeys(selectors) if any("p=" in t for t in look(f"{s}._domainkey.{domain}"))), None)
    except LookupFailed as exc:
        return {"domain": domain, "level": "unknown", "limited": False, "free": False, "checked_at": now,
                "summary": f"Couldn't check DNS right now ({str(exc)[:80]}). We'll try again later."}
    if has_mx is None:
        from .auditor import has_mx as _has_mx
        has_mx = _has_mx
    mx = has_mx(domain)

    fixes, problems = [], []
    spf = {"ok": len(spf_records) == 1, "record": spf_records[0] if spf_records else ""}
    if not spf_records:
        problems.append("no SPF record")
        fixes.append({"what": "SPF", "type": "TXT", "host": "@", "value": f"v=spf1 include:{prov[1] if prov else 'YOUR-PROVIDER'} ~all",
                      "note": "Tells inboxes which servers may send for your domain."})
    elif len(spf_records) > 1:
        spf["ok"] = False
        problems.append("two SPF records (inboxes ignore both)")
        fixes.append({"what": "SPF", "type": "TXT", "host": "@", "value": "Merge them into one v=spf1 record", "note": "A domain may have only one SPF record."})
    else:
        rec = spf_records[0].lower()
        if "+all" in rec:
            spf["ok"] = False
            problems.append("SPF allows anyone to send (+all)")
            fixes.append({"what": "SPF", "type": "TXT", "host": "@", "value": spf_records[0].replace("+all", "~all"), "note": "Replace +all with ~all."})
        elif prov and prov[1] not in rec:
            spf["warning"] = f"Doesn't include {prov[1]} for {prov[2]}"
            fixes.append({"what": "SPF", "type": "TXT", "host": "@", "value": rec.replace("v=spf1", f"v=spf1 include:{prov[1]}", 1),
                          "note": f"Add {prov[2]} so emails sent through it pass SPF."})
    dmarc = {"ok": len(dmarc_records) == 1, "record": dmarc_records[0] if dmarc_records else ""}
    if not dmarc_records:
        problems.append("no DMARC record")
        fixes.append({"what": "DMARC", "type": "TXT", "host": "_dmarc", "value": f"v=DMARC1; p=none; rua=mailto:dmarc@{domain}",
                      "note": "Gmail and Yahoo require DMARC for bulk senders. p=none only monitors; nothing gets blocked."})
    elif "p=none" in dmarc_records[0].lower().replace(" ", ""):
        dmarc["note"] = "Monitoring only (p=none). Fine to start."
    dkim_out = {"ok": bool(dkim), "selector": dkim or ""}
    if not dkim:
        fixes.append({"what": "DKIM", "type": "TXT", "host": "(from your provider)", "value": "Turn on DKIM and add the record it gives you",
                      "note": ((f"Turn it on in {prov[3]}." if prov else "In your email provider's admin, find DKIM / email authentication.")) +
                              " If DKIM is already on with a custom selector, you can ignore this."})
    if not mx:
        problems.append("no MX record (replies can't arrive)")

    limited = not spf["ok"] or not dmarc["ok"]
    level = "bad" if limited or not mx else ("ok" if dkim and not spf.get("warning") else "warning")
    if level == "ok":
        summary = "SPF, DKIM and DMARC are set up. Good to send."
    elif level == "warning":
        summary = ("SPF and DMARC are fine. " + ("DKIM wasn't found with common selectors. " if not dkim else "") +
                   (spf.get("warning", "") + "." if spf.get("warning") else "")).strip()
    else:
        summary = "Fix before sending at volume: " + ", ".join(problems) + "." + \
                  (f" Cold emails from this mailbox are held to {LIMITED_CAP} a day until it's fixed." if limited else "")
    return {"domain": domain, "level": level, "limited": limited, "free": False, "spf": spf, "dkim": dkim_out, "dmarc": dmarc,
            "mx": bool(mx), "provider": prov[2] if prov else "", "fixes": fixes, "summary": summary, "checked_at": now}
