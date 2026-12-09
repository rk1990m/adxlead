"""Amazon SES events (bounces, complaints, deliveries) for AdxLead Bulk, delivered by Amazon SNS to /webhooks/ses.

Every message is checked before anything happens:
- the TopicArn must be the one set in Admin (SES_SNS_TOPIC_ARN), so nobody else's topic is accepted;
- the SNS signature (SignatureVersion 1 = SHA1, 2 = SHA256) is verified with the certificate from
  SigningCertURL, which must be https://sns.<region>.amazonaws.com/...pem (nothing else is fetched);
- each MessageId is handled once (platform table news_events).
A SubscriptionConfirmation is confirmed by fetching its SubscribeURL (same host rule). Notifications carry the SES
event; the email tags we set when sending (adxl_account, adxl_send) say which account and which recipient.
"""
import base64
import json
import logging
import re
from urllib.parse import urlparse

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from . import db, net
from .config import env

log = logging.getLogger(__name__)

SNS_HOST = re.compile(r"^sns\.[a-z0-9-]+\.amazonaws\.com$")
_CERTS = {}
MAX_BODY = 256 * 1024


class SnsRejected(Exception):
    pass


def _aws_url(url, pem=False):
    p = urlparse(url or "")
    if p.scheme != "https" or not SNS_HOST.match(p.hostname or "") or p.port not in (None, 443):
        return False
    return not pem or p.path.endswith(".pem")


def _string_to_sign(m):
    if m.get("Type") == "Notification":
        keys = ["Message", "MessageId", "Subject", "Timestamp", "TopicArn", "Type"]
    else:
        keys = ["Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type"]
    return "".join(f"{k}\n{m[k]}\n" for k in keys if k in m and m[k] is not None).encode()


def _cert(url, fetch=None):
    if url not in _CERTS:
        r = (fetch or net.get)(url, timeout=10)
        if getattr(r, "status_code", 200) != 200:
            raise SnsRejected("certificate not available")
        _CERTS[url] = x509.load_pem_x509_certificate(r.content if hasattr(r, "content") else r)
    return _CERTS[url]


def verify(m, fetch=None):
    """Raise SnsRejected unless the message really comes from our SNS topic."""
    topic = env("SES_SNS_TOPIC_ARN").strip()
    if not topic or m.get("TopicArn") != topic:
        raise SnsRejected("unknown topic")
    if m.get("Type") not in ("Notification", "SubscriptionConfirmation", "UnsubscribeConfirmation"):
        raise SnsRejected("unknown type")
    if not _aws_url(m.get("SigningCertURL"), pem=True):
        raise SnsRejected("bad certificate address")
    algo = {"1": hashes.SHA1(), "2": hashes.SHA256()}.get(str(m.get("SignatureVersion")))
    if algo is None:
        raise SnsRejected("unknown signature version")
    try:
        sig = base64.b64decode(m.get("Signature") or "", validate=True)
        _cert(m["SigningCertURL"], fetch).public_key().verify(sig, _string_to_sign(m), padding.PKCS1v15(), algo)
    except (InvalidSignature, ValueError, TypeError) as exc:
        raise SnsRejected("bad signature") from exc


def handle(body, platform_conn, run_for, fetch=None):
    """body = the raw POST. run_for(account_id, fn) runs fn(conn) as that account (False if there is no such
    account). Returns a short result."""
    if len(body) > MAX_BODY:
        raise SnsRejected("too big")
    try:
        m = json.loads(body)
    except ValueError as exc:
        raise SnsRejected("not json") from exc
    if not isinstance(m, dict):                    # "[]" or "1" from a stranger: a 403, never a 500
        raise SnsRejected("not an SNS message")
    verify(m, fetch)
    mid = str(m.get("MessageId") or "")[:100]
    if not mid:
        raise SnsRejected("no message id")
    if platform_conn.execute("SELECT 1 FROM news_events WHERE message_id=?", (mid,)).fetchone():
        return "duplicate"
    if m["Type"] == "SubscriptionConfirmation":
        if not _aws_url(m.get("SubscribeURL")):
            raise SnsRejected("bad subscribe address")
        (fetch or net.get)(m["SubscribeURL"], timeout=10)
        _seen(platform_conn, mid, None, "subscribed")
        return "subscribed"
    if m["Type"] != "Notification":
        _seen(platform_conn, mid, None, m["Type"])
        return "ignored"
    try:
        ev = json.loads(m.get("Message") or "{}")
    except ValueError:
        _seen(platform_conn, mid, None, "bad event")
        return "ignored"
    kind_raw = ev.get("eventType") or ev.get("notificationType") or ""
    kind = {"Bounce": "bounced", "Complaint": "complained", "Delivery": "delivered"}.get(kind_raw)
    tags = (ev.get("mail") or {}).get("tags") or {}

    def tag(name):
        v = tags.get(name)
        return str(v[0]) if isinstance(v, list) and v else None
    acct, send_id = tag("adxl_account"), tag("adxl_send")
    confirm_id = tag("adxl_confirm")               # a website sign-up's confirmation email (subscribe.py)
    if kind and (acct or "").isdigit() and (confirm_id or "").isdigit() and not send_id:
        from . import subscribe
        permanent = (ev.get("bounce") or {}).get("bounceType") == "Permanent"
        done = run_for(int(acct), lambda c: subscribe.record_event(c, int(confirm_id), kind, permanent=permanent))
        _seen(platform_conn, mid, int(acct), kind if done is not False else "no account")
        return kind if done is not False else "ignored"
    if not kind or not (acct or "").isdigit() or not (send_id or "").isdigit():
        _seen(platform_conn, mid, int(acct) if (acct or "").isdigit() else None, kind_raw or "other")
        return "ignored"
    permanent = (ev.get("bounce") or {}).get("bounceType") == "Permanent"
    from . import newsletter
    done = run_for(int(acct), lambda c: newsletter.record_event(c, int(send_id), kind, permanent=permanent))
    if done is False:
        _seen(platform_conn, mid, int(acct), "no account")
        return "ignored"
    _seen(platform_conn, mid, int(acct), kind)
    return kind


def _seen(conn, mid, acct, kind):
    conn.execute("INSERT OR IGNORE INTO news_events (message_id, account_id, kind, created_at) VALUES (?,?,?,?)",
                 (mid, acct, kind, db.now()))
    conn.commit()
