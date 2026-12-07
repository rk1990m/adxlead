"""Amazon SES (v2 API) for AdxLead Bulk: the platform's own SES account sends customers' newsletters.

Only https://email.<region>.amazonaws.com is called, signed with AWS Signature V4 by hand (no boto3). Platform keys
come from Admin, group "Bulk email (Amazon SES)": SES_REGION, SES_ACCESS_KEY_ID, SES_SECRET_ACCESS_KEY (an IAM user
that may only use SES), SES_AWS_ACCOUNT_ID, SES_CONFIGURATION_SET (event publishing to SNS), SES_SNS_TOPIC_ARN
(checked on every webhook) and SES_TENANTS (on = one SES tenant per customer account).

Customers never get AWS keys: each verifies their own sending domain (DKIM CNAMEs + a custom MAIL FROM subdomain)
inside our account, and mail goes out From their domain.
"""
import base64
import hashlib
import hmac
import json
import re
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from .config import env

DOMAIN_RE = re.compile(r"^(?=.{4,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$")
REGION_RE = re.compile(r"^[a-z]{2}-[a-z]+-\d$")
TENANT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,62}[A-Za-z0-9]$")
MAIL_FROM_SUB = "bounce"


class SesError(Exception):
    """A clear message for the user or the owner; never contains a key."""


def region():
    r = (env("SES_REGION") or "ap-south-1").strip()
    return r if REGION_RE.match(r) else "ap-south-1"


def configured():
    return bool(env("SES_ACCESS_KEY_ID") and env("SES_SECRET_ACCESS_KEY"))


def tenants_on():
    return env("SES_TENANTS").lower() in ("1", "on", "yes", "true")


def tenant_name(account_id):
    return f"adxlead-acct-{int(account_id)}"


def clean_domain(value):
    d = (value or "").strip().lower().rstrip(".")
    d = re.sub(r"^https?://", "", d).split("/")[0]
    if not DOMAIN_RE.match(d):
        raise SesError("Type a domain like news.yourbusiness.com (no https://, no email address).")
    if d == "adxlead.com" or d.endswith(".adxlead.com"):
        raise SesError("Use your own domain, not adxlead.com.")
    return d


class Client:
    def __init__(self, session=None, now=None):
        if not configured():
            raise SesError("AdxLead Bulk is not set up yet (Amazon SES keys missing in Admin).")
        self.region = region()
        self.host = f"email.{self.region}.amazonaws.com"
        self.access, self.secret = env("SES_ACCESS_KEY_ID").strip(), env("SES_SECRET_ACCESS_KEY").strip()
        self.http = session or requests.Session()
        self._now = now

    def _headers(self, method, path, query, body):
        now = self._now or datetime.now(timezone.utc)
        amz, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
        payload = hashlib.sha256(body).hexdigest()
        h = {"content-type": "application/json", "host": self.host, "x-amz-content-sha256": payload, "x-amz-date": amz}
        signed = ";".join(sorted(h))
        canonical = "\n".join([method, path, query, "".join(f"{k}:{h[k]}\n" for k in sorted(h)), signed, payload])
        scope = f"{day}/{self.region}/ses/aws4_request"
        to_sign = "\n".join(["AWS4-HMAC-SHA256", amz, scope, hashlib.sha256(canonical.encode()).hexdigest()])
        k = hmac.new(f"AWS4{self.secret}".encode(), day.encode(), hashlib.sha256).digest()
        for part in (self.region, "ses", "aws4_request"):
            k = hmac.new(k, part.encode(), hashlib.sha256).digest()
        sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
        h["authorization"] = f"AWS4-HMAC-SHA256 Credential={self.access}/{scope}, SignedHeaders={signed}, Signature={sig}"
        del h["host"]
        return h

    def call(self, method, path, payload=None, ok_missing=False):
        body = json.dumps(payload).encode() if payload is not None else b""
        headers = self._headers(method, path, "", body)
        try:
            r = self.http.request(method, f"https://{self.host}{path}", data=body or None, headers=headers,
                                  timeout=30, allow_redirects=False)
        except requests.RequestException as exc:
            raise SesError(f"Amazon SES could not be reached ({type(exc).__name__}).") from None
        if ok_missing and r.status_code == 404:
            return None
        if r.status_code >= 300:
            try:
                msg = r.json().get("message") or r.json().get("Message") or ""
            except ValueError:
                msg = ""
            raise SesError(f"Amazon SES answered {r.status_code}: {str(msg)[:200] or 'error'}")
        try:
            return r.json() if r.content else {}
        except ValueError:
            return {}

    # ------------------------------------------------------------ domains
    def create_domain(self, domain):
        """Add the customer's domain (Easy DKIM, 2048-bit) and its MAIL FROM subdomain. Returns get_domain()."""
        path = "/v2/email/identities"
        try:
            self.call("POST", path, {"EmailIdentity": domain, "DkimSigningAttributes": {"NextSigningKeyLength": "RSA_2048_BIT"}})
        except SesError as exc:
            if "409" not in str(exc) and "already exists" not in str(exc).lower():
                raise
        self.call("PUT", f"{path}/{quote(domain, safe='')}/mail-from",
                  {"MailFromDomain": f"{MAIL_FROM_SUB}.{domain}", "BehaviorOnMxFailure": "USE_DEFAULT_VALUE"})
        if env("SES_CONFIGURATION_SET"):
            self.call("PUT", f"{path}/{quote(domain, safe='')}/configuration-set",
                      {"ConfigurationSetName": env("SES_CONFIGURATION_SET")})
        return self.get_domain(domain)

    def get_domain(self, domain):
        data = self.call("GET", f"/v2/email/identities/{quote(domain, safe='')}", ok_missing=True)
        if data is None:
            return {"exists": False}
        dkim = data.get("DkimAttributes") or {}
        mf = data.get("MailFromAttributes") or {}
        return {"exists": True, "verified": bool(data.get("VerifiedForSendingStatus")),
                "dkim_status": dkim.get("Status") or "PENDING", "tokens": list(dkim.get("Tokens") or []),
                "mail_from": mf.get("MailFromDomain") or f"{MAIL_FROM_SUB}.{domain}",
                "mail_from_status": mf.get("MailFromDomainStatus") or "PENDING"}

    def delete_domain(self, domain):
        self.call("DELETE", f"/v2/email/identities/{quote(domain, safe='')}", ok_missing=True)

    # ------------------------------------------------------------ tenants (one per customer account)
    def ensure_tenant(self, account_id, domain):
        if not tenants_on():
            return None
        name = tenant_name(account_id)
        try:
            self.call("POST", "/v2/email/tenants", {"TenantName": name})
        except SesError as exc:
            if "409" not in str(exc) and "already exists" not in str(exc).lower():
                raise
        acct = env("SES_AWS_ACCOUNT_ID").strip()
        if acct.isdigit():
            arn = f"arn:aws:ses:{self.region}:{acct}:identity/{domain}"
            try:
                self.call("POST", "/v2/email/tenants/resources", {"TenantName": name, "ResourceArn": arn})
            except SesError as exc:
                if "409" not in str(exc) and "already" not in str(exc).lower():
                    raise
        return name

    # ------------------------------------------------------------ sending
    def send_raw(self, raw, from_addr, to, tags=None, tenant=None):
        payload = {"FromEmailAddress": from_addr, "Destination": {"ToAddresses": [to]},
                   "Content": {"Raw": {"Data": base64.b64encode(raw).decode()}},
                   "EmailTags": [{"Name": k, "Value": str(v)} for k, v in (tags or {}).items()]}
        if env("SES_CONFIGURATION_SET"):
            payload["ConfigurationSetName"] = env("SES_CONFIGURATION_SET")
        if tenant:
            payload["TenantName"] = tenant
        return (self.call("POST", "/v2/email/outbound-emails", payload) or {}).get("MessageId", "")

    def quota(self):
        data = self.call("GET", "/v2/email/account") or {}
        q = data.get("SendQuota") or {}
        return {"production": bool(data.get("ProductionAccessEnabled")), "max_24h": q.get("Max24HourSend"),
                "per_second": q.get("MaxSendRate"), "sent_24h": q.get("SentLast24Hours"),
                "enforcement": data.get("EnforcementStatus")}


def dns_records(domain, info):
    """What the customer adds to their DNS (shown with copy buttons)."""
    recs = [{"type": "CNAME", "name": f"{t}._domainkey.{domain}", "value": f"{t}.dkim.amazonses.com", "for": "DKIM"}
            for t in info.get("tokens", [])]
    mf = info.get("mail_from") or f"{MAIL_FROM_SUB}.{domain}"
    recs.append({"type": "MX", "name": mf, "value": f"feedback-smtp.{region()}.amazonses.com", "priority": 10, "for": "Bounces"})
    recs.append({"type": "TXT", "name": mf, "value": "v=spf1 include:amazonses.com ~all", "for": "SPF"})
    recs.append({"type": "TXT", "name": f"_dmarc.{domain}", "value": "v=DMARC1; p=none;", "for": "DMARC (only if you have none)"})
    return recs
