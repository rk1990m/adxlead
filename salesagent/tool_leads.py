"""Free-tool report emails: "Email me this report and the deliverability checklist".

The visitor asked for it, so this is a requested email, sent from AdxLead's own platform mailbox (never a customer's).
Nothing the visitor typed except the checked domain goes into the email: the report is rebuilt on the server from the
tool's own (cached) answer, so the form can't be used to send someone else arbitrary text.

When the owner has picked a campaign for these leads (platform setting `tool_leads_campaign_id`), the visitor also
becomes an inbound lead there, with the tool and domain as form answers; the form says AdxLead may follow up.
"""
import logging
import re
import threading
import time

from . import db, tools

log = logging.getLogger(__name__)

TOOLS = {
    "dmarc-checker": ("SPF, DKIM and DMARC check", "domain"),
    "blacklist-checker": ("blacklist check", "q"),
    "website-audit": ("website audit", "url"),
    "email-spam-checker": ("email spam check", None),
}
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-zA-Z]{2,24}$")
PER_IP_HOUR, PER_EMAIL_DAY = 3, 1
_hits: dict = {}
_lock = threading.Lock()

CHECKLIST = """10-point deliverability checklist

1. SPF: one TXT record on the sending domain listing every service that sends as you.
2. DKIM: signing turned on in your email provider, with the key published in DNS.
3. DMARC: start with p=none and a report address; tighten after a few clean weeks.
4. MX: the sending domain can receive replies.
5. A separate domain for cold email; keep your main domain for clients.
6. Warm up new mailboxes slowly over a few weeks; a few dozen cold emails a day per mailbox at most.
7. Only email addresses the company publishes; never guessed or bought lists.
8. Plain text, short, one link at most, no images or attachments in a first email.
9. Your postal address and a one-line way to opt out in every cold email.
10. Watch bounces: pause a mailbox when more than a few percent bounce, and never email a bounced address again."""


class Refused(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _limit(key, window, cap, t):
    with _lock:
        hits = [h for h in _hits.get(key, []) if t - h < window]
        if len(hits) >= cap:
            return False
        _hits[key] = hits + [t]
        if len(_hits) > 5000:
            for k in [k for k, hs in _hits.items() if not hs or t - hs[-1] > 86400]:
                _hits.pop(k, None)
        return True


def report_text(tool, target):
    """The report body, built from the tool's own answer (never from text the visitor sent)."""
    name, _ = TOOLS[tool]
    if tool == "email-spam-checker":
        return "You checked a cold email with our spam checker. Run it again on every new email before you send it:\nhttps://adxlead.com/tools/email-spam-checker"
    if tool == "dmarc-checker":
        d = tools.cached(("dns", f"{target.lower()}|"), lambda: tools.dns_check(target, ""))
        lines = [f"Domain: {d.get('domain')}", f"Result: {d.get('summary')}"]
        for f in d.get("fixes") or []:
            lines.append(f"- Add a {f.get('type')} record for {f.get('what')} at {f.get('host')}: {f.get('value')}")
        link = f"https://adxlead.com/tools/dmarc-checker?domain={d.get('domain')}"
    elif tool == "blacklist-checker":
        d = tools.cached(("blacklist", target.lower()), lambda: tools.blacklist_check(target))
        listed = [c for c in d.get("checks") or [] if c.get("status") == "listed"]
        lines = [f"Checked: {d.get('query')}", f"Result: {d.get('summary')}"]
        lines += [f"- Listed on {c.get('list')} ({c.get('what')} {c.get('target')}): {c.get('link')}" for c in listed]
        link = f"https://adxlead.com/tools/blacklist-checker?q={d.get('query')}"
    else:
        d = tools.cached(("audit", target.lower()), lambda: tools.website_audit(target))
        lines = [f"Website: {d.get('url')}", f"Passed {d.get('passed')} of {d.get('total')} checks."]
        for g in d.get("groups") or []:
            lines += [f"- {g['title']}: {i['text']}" for i in g["items"] if not i["ok"]]
        link = f"https://adxlead.com/tools/website-audit?url={target}"
    return "\n".join(lines) + f"\n\nOpen the full {name} again any time: {link}"


def request(conn, tool, target, email, ip, honeypot="", now=None, sender=None, lead_sink=None, cfg=None):
    """Validate, rate-limit, send the report email and (optionally) add the visitor as an inbound lead.
    Returns {"ok": True}. Raises Refused."""
    if honeypot:
        return {"ok": True}                       # bots get the same answer and nothing happens
    if tool not in TOOLS:
        raise Refused("bad_tool", "Unknown tool.")
    email = str(email or "").strip().lower()[:254]
    if not EMAIL_RE.match(email):
        raise Refused("bad_email", "Enter a valid email address.")
    target = str(target or "").strip()[:300]
    if TOOLS[tool][1] and not target:
        raise Refused("bad_input", "Run the check first.")
    t = now or time.time()
    if not _limit(f"ip:{ip}", 3600, PER_IP_HOUR, t) or not _limit(f"em:{email}", 86400, PER_EMAIL_DAY, t):
        raise Refused("rate_limited", "You've asked for a few reports already. Try again later.", 429)
    try:
        report = report_text(tool, target)
    except tools.ToolError as exc:
        raise Refused("bad_input", str(exc))
    name = TOOLS[tool][0]
    body = (f"Hi,\n\nHere is the {name} you asked for on adxlead.com.\n\n{report}\n\n{CHECKLIST}\n\n"
            "AdxLead checks these on every mailbox you connect, every day, and finds and emails your next clients from "
            "your own mailbox: https://adxlead.com\n\nYou're getting this because you asked for this report. If you didn't, "
            "ignore this email; reply STOP and we won't write again.\n\nAdxLead")
    subject = f"Your {name}" + (f" for {target[:80]}" if TOOLS[tool][1] else "")
    if sender is None:
        from . import platform_mail
        sender = platform_mail.send
    sender(email, subject, body)
    camp = db.get_setting(conn, "tool_leads_campaign_id")
    if camp and str(camp).isdigit():
        data = {"email": email, "message": f"Asked for the {name} report{' for ' + target if TOOLS[tool][1] else ''} on adxlead.com.",
                "website": target if tool in ("website-audit", "dmarc-checker") else "", "tool": tool, "checked": target,
                "platform": "adxlead_tools"}
        (lead_sink or _to_inbound)(conn, int(camp), data, ip, cfg)
    return {"ok": True}


def _to_inbound(conn, campaign_id, data, ip, cfg=None):
    from . import campaigns, inbound
    try:
        if campaigns.get(conn, campaign_id) is None:
            return
        shape = inbound.from_json(data)
        shape["source"] = "tools"
        inbound.receive(conn, cfg or {}, campaign_id, data, channel="form", lead_shape=shape, ip=ip)
    except Exception as exc:                      # the report already went; the lead is a bonus
        log.warning("tool lead not added: %s", exc)
