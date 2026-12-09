"""Sends due emails (SMTP, with warm-up limits and send windows) and reads the inbox (IMAP)."""
import email
import html
import imaplib
import logging
import random
import re
import smtplib
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr

from . import brand, campaigns, db, mailboxes, mailsafety, master, net, notify, optout, plans
from .config import customer_scope, env
from .schedule import in_window, iso, lead_tz, next_send_time, parse

log = logging.getLogger(__name__)

# Higher number = sent first
PRIORITY = {"reply": 5, "welcome": 4, "proposal": 4, "followup": 2, "first": 1, "nurture": 1}
WINDOWED = ("first", "followup", "nurture")  # only these wait for the prospect's morning


def _smtp(mailbox):
    """(host, port, user, password) - the campaign's own server if it has one, else the main mailbox."""
    if mailbox and mailbox.get("own_server"):
        host, port = mailbox["smtp_host"], int(mailbox.get("smtp_port") or 587)
        net.check_mail_host(host, port, "smtp")
        return host, port, mailbox["smtp_user"], mailbox.get("smtp_password", "")
    host, port = env("SMTP_HOST"), int(env("SMTP_PORT", "587"))
    if customer_scope():      # a customer typed its main mailbox's server in Settings: same rule as any mailbox
        net.check_mail_host(host, port, "smtp")
    return host, port, env("SMTP_USER"), env("SMTP_PASSWORD")


def _user_typed(mailbox):
    """The mail server was typed in by a user (own mailbox or a customer's main mailbox): connect with the socket
    check (net.guarded_mail). The owner's own .env server is trusted (it may be a local relay)."""
    return bool(mailbox and mailbox.get("own_server")) or customer_scope()


_URL = re.compile(r"https?://[^\s<>\"')]+")


def brand_link(offer):
    """(business name, https link): Settings / campaign "Link your business name to", else the business's main website."""
    offer = offer or {}
    name, url = (offer.get("company") or "").strip(), (offer.get("brand_link") or "").strip()
    if not url:                          # by default the business's own main website (campaign / Settings "website")
        site = (offer.get("website") or "").strip()
        if site and "://" not in site:
            site = "https://" + site
        url = re.sub(r"^http://", "https://", site).rstrip("/")
    if len(name) < 3 or not re.match(r"^https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}(/[^\s<>\"']*)?$", url):
        return None
    return name, url


def linked_html(text, brand=None):
    """Escaped HTML of the text: links already in it clickable, and the business name (brand) a link to its site."""
    def piece(t):
        t = html.escape(t)
        if brand:
            name, url = brand
            t = re.sub(re.escape(html.escape(name)), lambda _m: f'<a href="{html.escape(url, quote=True)}">{html.escape(name)}</a>', t,
                       flags=re.I)
        return t
    out, last = [], 0
    for m in _URL.finditer(text):
        out.append(piece(text[last:m.start()]))
        url = m.group(0).rstrip(".,;:")
        out.append(f'<a href="{html.escape(url, quote=True)}">{html.escape(url)}</a>{html.escape(m.group(0)[len(url):])}')
        last = m.end()
    out.append(piece(text[last:]))
    return "".join(out).replace("\r\n", "\n").replace("\n", "<br>\n")


def has_brand(text, brand):
    return bool(brand) and brand[0].lower() in (text or "").lower()


def html_body(text, logo, cid, brand=None):
    """The same words as the plain text, as simple HTML (logo under them when there is one). Text is escaped; links
    already in the text become clickable, and so does the business name when a brand link is set."""
    body = linked_html(text, brand)
    if not logo:
        return ('<!doctype html><html><body style="margin:0;padding:0">'
                '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.5;color:#222">'
                f'{body}</div></body></html>')
    w, h = max(1, (logo.get("width") or 200) // 2), max(1, (logo.get("height") or 60) // 2)
    img = (f'<img src="cid:{cid}" alt="{html.escape(logo.get("alt") or "Logo", quote=True)}" width="{w}" height="{h}" '
           f'style="display:block;border:0;max-width:{w}px;height:auto">')
    return ('<!doctype html><html><body style="margin:0;padding:0">'
            '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.5;color:#222">'
            f'{body}<div style="margin-top:16px">{img}</div></div></body></html>')


_ONE_ADDRESS = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\.[A-Za-z]{2,24}$")


def one_line(value):
    """A header value on one line: folded subjects from incoming mail ('...\r\n more') and CR/LF typed into names
    become spaces, so no header can be added and EmailMessage doesn't refuse (and strand) the email."""
    return " ".join(str(value or "").split())


def single_recipient(to):
    """`to` must be exactly one plain address. A list ('a@x, b@y') would slip past the suppression check, which looks
    at the whole string, and mail people who unsubscribed or asked to be forgotten."""
    to = str(to or "").strip()
    if not _ONE_ADDRESS.match(to):
        raise ValueError("not a single email address")
    return to


def send(to, subject, body, in_reply_to=None, mailbox=None, unsubscribe_url=None, logo=None, reply_to=None, attachments=None,
         brand=None):
    to = single_recipient(to)
    msg = EmailMessage()
    host, port, user, password = _smtp(mailbox)
    mb = mailbox or {}
    from_addr = mb.get("from_email") or (user if mb.get("own_server") else "") or env("FROM_EMAIL") or env("SMTP_USER")
    from_name = one_line(mb.get("from_name") or env("FROM_NAME"))
    msg["From"] = formataddr((from_name, from_addr)) if from_name else from_addr
    msg["To"] = to
    msg["Subject"] = one_line(subject)
    msg_id = make_msgid(domain=from_addr.split("@")[-1] or "localhost")
    msg["Message-ID"] = msg_id
    reply_to, in_reply_to = one_line(reply_to), one_line(in_reply_to)
    if reply_to:
        msg["Reply-To"] = reply_to
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    if unsubscribe_url:
        # RFC 8058 one-click: Gmail/Yahoo show an Unsubscribe button that POSTs to this URL
        msg["List-Unsubscribe"] = f"<{unsubscribe_url}>, <mailto:{from_addr}?subject=unsubscribe>"
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    else:
        msg["List-Unsubscribe"] = f"<mailto:{from_addr}?subject=unsubscribe>"
    msg.set_content(body)
    if logo and logo.get("png"):      # the logo travels inside the email (cid:), never as a link to a server
        cid = make_msgid(domain=from_addr.split("@")[-1] or "localhost")[1:-1]
        msg.add_alternative(html_body(body, logo, cid, brand), subtype="html")
        msg.get_payload()[1].add_related(logo["png"], "image", "png", cid=f"<{cid}>", filename="logo.png")
    elif has_brand(body, brand):      # the business name as a link to its site (plain text stays the same words)
        msg.add_alternative(html_body(body, None, None, brand), subtype="html")
    for data, maintype, subtype, filename in (attachments or []):     # e.g. a calendar invite (.ics) we made
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    wrap = net.guarded_mail if _user_typed(mailbox) else (lambda cls: cls)
    if int(port) == 465:          # SSL from the start (Hostinger, Zoho and others recommend 465)
        with wrap(smtplib.SMTP_SSL)(host, port, timeout=30, context=net.mail_tls()) as s:   # certificate verified
            s.login(user, password)
            s.send_message(msg)
    else:                          # 587 / 25 / 2525: plain connection upgraded with STARTTLS
        with wrap(smtplib.SMTP)(host, port, timeout=30) as s:
            s.starttls(context=net.mail_tls())     # certificate verified
            s.login(user, password)
            s.send_message(msg)
    return msg_id


def sent_today(conn, now=None):
    """Emails sent today from every mailbox."""
    now = now or datetime.now(timezone.utc)
    return conn.execute("SELECT COUNT(*) FROM messages WHERE status='sent' AND sent_at LIKE ?",
                        (now.date().isoformat() + "%",)).fetchone()[0]


def daily_cap(conn, cfg, now=None):
    """Warm-up for the main limit: start low and grow every few days until daily_limit."""
    scfg = cfg.get("sending", {})
    limit = int(scfg.get("daily_limit", 40))
    w = scfg.get("warmup") or {}
    if not w:
        return limit
    first = conn.execute("SELECT MIN(sent_at) FROM messages WHERE status='sent'").fetchone()[0]
    if not first:
        return min(limit, int(w.get("start", 10)))
    days = ((now or datetime.now(timezone.utc)) - parse(first)).days
    return min(limit, int(w.get("start", 10)) + int(w.get("step", 5)) * (days // max(1, int(w.get("every_days", 3)))))


def send_due(conn, cfg, now=None, sender=send, sleep=time.sleep):
    """Send approved emails whose time has come, pacing cold emails: one per mailbox every few minutes
    (campaign `sending.gap_minutes`, default 3) until each mailbox's daily limit. The `send` cron runs every
    3 minutes, so each run sends at most one cold email per mailbox."""
    return _send_pass(conn, cfg, now or datetime.now(timezone.utc), sender, sleep)[0]


def _gap(lead_cfg, cfg):
    g = (lead_cfg.get("sending") or {}).get("gap_minutes", (cfg.get("sending") or {}).get("gap_minutes", campaigns.GAP_MINUTES))
    return timedelta(minutes=max(0, int(g or 0)))


def send_now(conn, cfg, message_id, sender=send):
    """Send one approved reply at once (the user pressed Send). True if it went out; otherwise it stays queued
    for the next run."""
    _send_pass(conn, cfg, datetime.now(timezone.utc), sender, lambda *_: None, only_id=message_id)
    row = conn.execute("SELECT status FROM messages WHERE id=?", (message_id,)).fetchone()
    return bool(row and row["status"] == "sent")


def _send_pass(conn, cfg, now, sender, sleep, only_id=None):
    """One pass over due emails. Returns (sent, when the next paced cold email could go or None).

    Cold emails (first, follow-ups, check-in) only go for running campaigns, inside the prospect's morning,
    and within each mailbox's daily limit. A lead's first cold email picks the campaign mailbox with the most
    room left; everything after that comes from the same mailbox."""
    if db.autopilot_paused(conn):
        log.info("Sender: autopilot paused")
        return 0, None
    last = {r[0]: parse(r[1]) for r in conn.execute(
        f"SELECT mailbox_id, MAX(sent_at) FROM messages WHERE status='sent' AND kind IN ({','.join('?' * len(WINDOWED))}) "
        "AND sent_at IS NOT NULL GROUP BY mailbox_id", tuple(WINDOWED))}
    pending = {"next": None}

    def ready(box_id, gap):
        """This mailbox may send its next cold email now; otherwise remember when it can."""
        t = last.get(box_id)
        if not gap or t is None or now - t >= gap:
            return True
        pending["next"] = min(pending["next"] or t + gap, t + gap)
        return False
    camps = {c["id"]: c for c in campaigns.all_campaigns(conn)}
    use_boxes = bool(mailboxes.all_mailboxes(conn))
    rooms = {}
    legacy = {"room": None, "used": 0}
    logos = {}
    firsts = {"left": False}         # new leads this account may still contact this month (False = not read yet)
    trial = {"left": False}          # trial: cold emails it may still send in total (None = no cap)

    def room(mb):
        if mb["id"] not in rooms:
            rooms[mb["id"]] = mailboxes.daily_cap(conn, mb, cfg, now) - mailboxes.sent_today(conn, mb, now)
        return rooms[mb["id"]]

    rows = conn.execute(
        "SELECT m.*, l.email AS to_email FROM messages m JOIN leads l ON l.id=m.lead_id "
        "WHERE m.status='approved' AND (m.scheduled_at IS NULL OR m.scheduled_at <= ?)", (iso(now),)).fetchall()
    if only_id is not None:
        rows = [m for m in rows if m["id"] == only_id and m["kind"] not in WINDOWED]
    rows = sorted(rows, key=lambda m: (-PRIORITY.get(m["kind"], 0), m["id"]))
    n = 0
    for m in rows:
        lead = db.get_lead(conn, m["lead_id"])
        if not m["to_email"] or (m["kind"] in WINDOWED and db.is_suppressed(conn, m["to_email"], db.account_of(conn, lead))):
            conn.execute("UPDATE messages SET status='skipped', note='suppressed or no email' WHERE id=?", (m["id"],))
            conn.commit()
            continue
        if db.is_tenant(conn):
            from . import abuse
            why = abuse.prohibited(m["subject"], m["body"])
            if why:
                conn.execute("UPDATE messages SET status='held', note=? WHERE id=?",
                             (f"Held: not allowed by the acceptable use policy ({why}).", m["id"]))
                conn.commit()
                db.log_event(conn, m["lead_id"], "message_held", why)
                notify.owner(f"Email held for account #{db.account_id_of(conn)}", f"Category: {why}. Message #{m['id']}: {m['subject'][:120]}")
                continue
        lead_cfg = campaigns.for_lead(conn, cfg, lead)
        camp = camps.get(lead["campaign_id"] or campaigns.default_id(conn))
        cold = m["kind"] in WINDOWED
        if cold:
            from . import leadrules
            if leadrules.applies(lead_cfg):
                why = leadrules.reject_reason(lead, (db.latest_audit(conn, lead["id"]) or {}).get("facts") or {},
                                              leadrules.rules_of(lead_cfg))
                if why:          # last check: the campaign's "Never email these" rules
                    leadrules.stop(conn, lead["id"], why)
                    continue
        if cold and (lead_cfg.get("_plan") or {}).get("expired"):
            continue          # trial over: queued cold emails wait; replies and proposals still go
        if cold:
            if trial["left"] is False:
                trial["left"] = plans.trial_emails_left(conn, db.account_of(conn, lead), cfg)
            if trial["left"] is not None and trial["left"] <= 0:
                continue      # the trial's cold emails are used up, however many leads were added
        if m["kind"] == "first":
            if firsts["left"] is False:
                firsts["left"] = plans.first_emails_left(conn, db.account_of(conn, lead), cfg)
            if firsts["left"] is not None and firsts["left"] <= 0:
                continue      # the plan's new leads for this month are used up: the email waits for next month
        if cold:
            if camp is not None and camp["status"] != "active":
                continue  # paused, stopped or not started: cold emails wait, replies and proposals still go
            tz = lead_tz(lead_cfg, lead)
            if not in_window(lead_cfg, tz, now):
                conn.execute("UPDATE messages SET scheduled_at=? WHERE id=?", (iso(next_send_time(lead_cfg, tz, now)), m["id"]))
                conn.commit()
                continue
        box = None
        reply_ids = (lead_cfg.get("sending") or {}).get("reply_mailbox_ids") or []
        warm = mailboxes.pick_reply(conn, lead, reply_ids) if (use_boxes and not cold) else None
        hot_ids = {int(i) for i in reply_ids}       # a campaign's hot leads mailboxes never send its cold emails
        if warm is not None:
            box = warm      # a person answered: the conversation continues from the hot leads mailbox
        elif use_boxes:
            box = mailboxes.get(conn, lead["mailbox_id"]) if lead["mailbox_id"] else None
            if box is not None and not mailboxes.in_plan(conn, box):
                box = None      # over the plan's mailbox limit: another mailbox in the plan takes over
            if box is not None and cold and (not mailboxes.is_cold(box) or box["id"] in hot_ids):
                box = None      # that mailbox became the hot-leads mailbox: cold emails pick another one
            if box is not None:
                if cold and (box["status"] != "active" or room(box) <= 0 or not ready(box["id"], _gap(lead_cfg, cfg))):
                    continue
            if box is None:
                pool = mailboxes.for_campaign(conn, camp) if camp is not None else [mailboxes.get(conn, mailboxes.main_id(conn))]
                pool = [b for b in pool if b is not None and (not cold or room(b) > 0)
                        and not (cold and b["id"] in hot_ids)]
                if cold:
                    pool = [b for b in pool if ready(b["id"], _gap(lead_cfg, cfg))]
                if not pool:
                    continue  # every mailbox of this campaign is at today's limit
                box = max(pool, key=room) if cold else pool[0]
        elif cold:
            if legacy["room"] is None:
                legacy["room"] = daily_cap(conn, cfg, now) - sent_today(conn, now)
            if legacy["used"] >= legacy["room"] or not ready(None, _gap(lead_cfg, cfg)):
                continue
        details = mailboxes.creds(box, lead_cfg.get("sending", {}).get("from_name")) if box is not None else None
        extra = {}
        if details:
            extra["mailbox"] = details
        if camp is not None:
            if camp["id"] not in logos:
                logos[camp["id"]] = brand.get(conn, camp["id"])
            row = logos[camp["id"]]
            if row and row["show_in"] != "off" and (not cold or row["show_in"] == "all"):
                extra["logo"] = {"png": row["png"], "width": row["width"], "height": row["height"],
                                 "alt": (lead_cfg.get("offer") or {}).get("company") or "Logo"}
        brand_pair = brand_link(lead_cfg.get("offer"))
        if brand_pair and has_brand(m["body"], brand_pair):
            extra["brand"] = brand_pair
        unsub = optout.url(lead, lead_cfg) if cold else None
        if unsub:
            extra["unsubscribe_url"] = unsub
        try:
            msg_id = sender(m["to_email"], m["subject"], m["body"], m["in_reply_to"], **extra)
        except Exception as exc:
            log.error("send failed to %s: %s", m["to_email"], exc)
            continue
        conn.execute("UPDATE messages SET status='sent', sent_at=?, message_id=?, mailbox_id=? WHERE id=?",
                     (iso(now), msg_id, box["id"] if box is not None else None, m["id"]))
        if box is not None and not lead["mailbox_id"] and box is not warm:
            conn.execute("UPDATE leads SET mailbox_id=? WHERE id=?", (box["id"], lead["id"]))
        conn.commit()
        master.email_event(conn, m["to_email"], "delivered")
        if cold and trial["left"] not in (False, None):
            trial["left"] -= 1
        if m["kind"] == "first":
            if firsts["left"] not in (False, None):
                firsts["left"] -= 1
            master.signal(conn, m["to_email"], "pitched", master.offer_category(lead_cfg), lead["company_id"])
        db.log_event(conn, m["lead_id"], f"sent:{m['kind']}", m["subject"])
        n += 1
        if cold:
            last[box["id"] if box is not None else None] = now
            if box is not None:
                rooms[box["id"]] = room(box) - 1
            else:
                legacy["used"] += 1
        sleep(int(cfg.get("sending", {}).get("min_seconds_between", 10)) + random.randint(0, 5))   # mailboxes take turns
    log.info("Sender: sent %d emails", n)
    return n, pending["next"]


def _text_of(msg):
    from . import mailsafety
    return mailsafety.text_of(msg)


def strip_quoted(text):
    lines = []
    for line in text.splitlines():
        if line.startswith(">") or (line.startswith("On ") and line.rstrip().endswith("wrote:")):
            break
        lines.append(line)
    return "\n".join(lines).strip()


def fetch_inbox(days=14, mailbox=None):
    """Yields dicts {from, subject, message_id, in_reply_to, body, raw_body} from the inbox
    (the campaign's own mailbox if given, else the main one)."""
    since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
    if mailbox and mailbox.get("own_server"):
        host, port = mailbox.get("imap_host") or mailbox["smtp_host"].replace("smtp.", "imap.", 1), int(mailbox.get("imap_port") or 993)
        user, password = mailbox["smtp_user"], mailbox.get("smtp_password", "")
        net.check_mail_host(host, port, "imap")
    else:
        host, port, user, password = env("IMAP_HOST"), int(env("IMAP_PORT", "993")), env("SMTP_USER"), env("SMTP_PASSWORD")
        if customer_scope():      # a customer's main mailbox: typed in by the customer
            net.check_mail_host(host, port, "imap")
    imap = net.guarded_mail(imaplib.IMAP4_SSL) if _user_typed(mailbox) else imaplib.IMAP4_SSL
    with imap(host, port, ssl_context=net.mail_tls()) as im:      # certificate verified
        im.login(user, password)
        im.select("INBOX", readonly=True)
        _, data = im.search(None, f'(SINCE "{since}")')
        for num in data[0].split():
            raw, partial = mailsafety.fetch_message(im, num)
            if not raw:
                continue
            msg = email.message_from_bytes(raw)
            text = _text_of(msg)
            atts = mailsafety.attachments(msg, partial=partial)
            yield {
                "from": parseaddr(msg.get("From", ""))[1].lower(),
                "subject": msg.get("Subject", ""),
                "message_id": msg.get("Message-ID", ""),
                "in_reply_to": msg.get("In-Reply-To", ""),
                "body": strip_quoted(text)[:4000],
                "raw_body": text[:8000],
                "attachments": atts,
                "risky_links": mailsafety.risky_links(mailsafety.link_text(msg)),   # hrefs in the HTML too
            }
