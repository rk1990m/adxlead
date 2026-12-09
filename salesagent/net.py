"""Shared HTTP helpers.

Two kinds of requests:
- `get` / `post`: calls to known APIs we chose (Claude, Razorpay, job boards, Nominatim...).
- `fetch_page`: ANY URL that comes from lead data, CSV imports, users or redirects (prospect
  websites, contact pages, feeds). These go through the SSRF guard: only http/https on ports 80/443,
  and never to private, loopback, link-local, cloud-metadata or other internal addresses. The address
  is checked after DNS resolution AND again on the actual socket (blocks DNS-rebinding), on every
  redirect hop, with a response-size cap.
"""
import functools
import imaplib
import ipaddress
import re
import smtplib
import socket
import ssl
import threading
from urllib.parse import urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

UA = "Mozilla/5.0 (compatible; AdxLeadAuditor/1.0; +https://adxlead.com)"

session = requests.Session()
session.headers.update({"User-Agent": UA, "Accept-Language": "en"})


def get(url, timeout=15, **kw):
    return session.get(url, timeout=timeout, **kw)


def post(url, timeout=30, **kw):
    return session.post(url, timeout=timeout, **kw)


def patch(url, timeout=30, **kw):
    """Fixed, known API hosts only (Razorpay subscription update), like get/post."""
    return session.patch(url, timeout=timeout, **kw)


# ---------------------------------------------------------------- SSRF guard
class BlockedURL(requests.RequestException):
    """Raised when a URL points somewhere we must never fetch."""


EXTRA_BLOCKED = [ipaddress.ip_network(n) for n in (
    "100.64.0.0/10",      # carrier-grade NAT / some cloud internals
    "192.0.0.0/24",       # IETF protocol assignments
    "198.18.0.0/15",      # benchmarking
    "fd00:ec2::/32",      # AWS IPv6 metadata
)]
ALLOWED_PORTS = {80, 443}
MAX_REDIRECTS = 5
MAX_BYTES = 3 * 1024 * 1024


def ip_allowed(ip):
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    if (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast
            or addr.is_reserved or addr.is_unspecified or not addr.is_global):
        return False
    return not any(addr in net for net in EXTRA_BLOCKED)


def resolve(host):
    """All IPs a host resolves to (separate function so tests can replace it)."""
    return {info[4][0] for info in socket.getaddrinfo(host, None)}


def check_url(url):
    """Raise BlockedURL if the URL may not be fetched. DNS failures are left to the request."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise BlockedURL(f"only http/https URLs are allowed: {url[:100]}")
    if p.username or p.password:
        raise BlockedURL("URLs with credentials are not allowed")
    try:
        port = p.port or (443 if p.scheme == "https" else 80)
    except ValueError:
        raise BlockedURL("invalid port")
    if port not in ALLOWED_PORTS:
        raise BlockedURL(f"port {port} is not allowed")
    host = p.hostname.strip("[]").lower()
    if host in ("localhost", "metadata", "metadata.google.internal") or host.endswith((".local", ".internal", ".localhost")):
        raise BlockedURL(f"internal host {host}")
    try:
        ipaddress.ip_address(host)
        ips = {host}
    except ValueError:
        try:
            ips = resolve(host)
        except OSError:
            return  # unresolvable: the request will fail on its own
    bad = [ip for ip in ips if not ip_allowed(ip)]
    if bad:
        raise BlockedURL(f"{host} points to a blocked address")


_watch = threading.local()     # sockets opened by the fetch_page call running in this thread (for its deadline)


class _GuardedConnMixin:
    def _new_conn(self):
        sock = super()._new_conn()
        try:
            peer = sock.getpeername()[0]
        except OSError:
            peer = None
        if peer is not None and not ip_allowed(peer):
            sock.close()
            raise BlockedURL(f"connection to blocked address {peer}")
        socks = getattr(_watch, "socks", None)
        if socks is not None:
            try:
                socks.append(sock.dup())     # a dup: TLS wrapping detaches the original object, shutdown() still works
            except OSError:
                pass
        return sock


class _SafeHTTPConnection(_GuardedConnMixin, HTTPConnection):
    pass


class _SafeHTTPSConnection(_GuardedConnMixin, HTTPSConnection):
    pass


class _SafeHTTPPool(HTTPConnectionPool):
    ConnectionCls = _SafeHTTPConnection


class _SafeHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _SafeHTTPSConnection


class _SafeAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"http": _SafeHTTPPool, "https": _SafeHTTPSPool}


def _safe_session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en"})
    s.trust_env = False  # never route prospect URLs through env proxies
    s.mount("http://", _SafeAdapter())
    s.mount("https://", _SafeAdapter())
    return s


safe_session = _safe_session()


def fetch_page(url, timeout=15, max_bytes=MAX_BYTES, max_seconds=None):
    """GET an untrusted URL safely. Follows up to 5 redirects, checking every hop.

    `timeout` is per socket read, so a hostile server sending one byte every few seconds (headers or body) could hold
    the calling thread for hours - the public website-audit tool would let anyone tie up every web worker that way.
    The whole call therefore has a deadline (max_seconds, default 2 x timeout + 5): when it passes, every socket this
    call opened is shut down and requests.Timeout is raised. Each call uses its own session (no pooled sockets from
    an earlier call escape the deadline)."""
    url = normalize_url(url)
    total = float(max_seconds or (2 * float(timeout) + 5))
    socks, expired = [], threading.Event()

    def kill():
        expired.set()
        for sk in list(socks):
            try:
                sk.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    timer = threading.Timer(total, kill)
    timer.daemon = True
    prev = getattr(_watch, "socks", None)
    _watch.socks = socks
    sess = _safe_session()
    timer.start()
    try:
        for _ in range(MAX_REDIRECTS + 1):
            check_url(url)
            try:
                r = sess.get(url, timeout=timeout, allow_redirects=False, stream=True)
            except requests.ConnectionError as exc:
                if "BlockedURL" in repr(exc) or "blocked address" in str(exc):
                    raise BlockedURL("connection to a blocked address") from exc
                if expired.is_set():
                    raise requests.Timeout(f"the site took longer than {total:.0f} seconds") from exc
                raise
            if r.is_redirect and r.headers.get("location"):
                url = urljoin(url, r.headers["location"])
                r.close()
                continue
            chunks, size = [], 0
            try:
                for chunk in r.iter_content(65536):
                    room = max_bytes - size
                    if len(chunk) >= room:
                        chunks.append(chunk[:room])  # keep the first max_bytes, drop the rest
                        break
                    chunks.append(chunk)
                    size += len(chunk)
            except (requests.RequestException, OSError) as exc:
                if expired.is_set():
                    raise requests.Timeout(f"the site took longer than {total:.0f} seconds") from exc
                raise
            if expired.is_set():
                raise requests.Timeout(f"the site took longer than {total:.0f} seconds")
            r._content = b"".join(chunks)
            r._content_consumed = True
            r.url = url
            r.close()
            return r
        raise BlockedURL("too many redirects")
    finally:
        timer.cancel()
        _watch.socks = prev
        for sk in socks:
            try:
                sk.close()
            except OSError:
                pass
        sess.close()


SMTP_PORTS, IMAP_PORTS = {25, 465, 587, 2525}, {993, 143}


def check_mail_host(host, port, kind="smtp"):
    """A mail server a user typed in must be a public server on a mail port - never an address inside our
    network (otherwise a mailbox setting could be used to probe the server's internal services)."""
    host = (host or "").strip().lower()
    if not host or not re.fullmatch(r"[a-z0-9.-]{1,253}", host):
        raise BlockedURL("Enter the mail server's name, for example smtp.gmail.com.")
    if int(port) not in (SMTP_PORTS if kind == "smtp" else IMAP_PORTS):
        raise BlockedURL(f"Port {port} is not a {kind.upper()} port.")
    if host in ("localhost",) or host.endswith((".local", ".internal", ".localhost")):
        raise BlockedURL("That mail server is not reachable from the internet.")
    try:
        ips = {host} if re.fullmatch(r"[0-9.]+", host) else resolve(host)
    except OSError:
        raise BlockedURL(f"{host} could not be found.")
    if not ips or any(not ip_allowed(ip) for ip in ips):
        raise BlockedURL("That mail server is not reachable from the internet.")


def mail_socket(host, port, timeout=None, source_address=None):
    """socket.create_connection for a mail server a user typed in. The address actually connected to is checked
    too: check_mail_host resolves the name once, smtplib/imaplib resolve it again, so a DNS answer that changes in
    between (DNS rebinding) could otherwise reach 127.0.0.1:25 or another internal service."""
    sock = socket.create_connection((host, port), timeout, source_address)
    try:
        peer = sock.getpeername()[0]
    except OSError:
        peer = None
    if peer is None or not ip_allowed(peer):
        sock.close()
        raise BlockedURL("That mail server is not reachable from the internet.")
    return sock


class _MailGuard:
    """Mixed into smtplib.SMTP/SMTP_SSL and imaplib.IMAP4/IMAP4_SSL: connect through mail_socket (TLS starts only
    after the address passed)."""

    def _get_socket(self, host, port, timeout):              # smtplib
        if timeout is not None and not timeout:
            raise ValueError("Non-blocking socket (timeout=0) is not supported")
        sock = mail_socket(host, port, timeout, getattr(self, "source_address", None))
        if isinstance(self, smtplib.SMTP_SSL):
            sock = self.context.wrap_socket(sock, server_hostname=self._host)
        return sock

    def _create_socket(self, timeout=None):                   # imaplib
        if timeout is not None and not timeout:
            raise ValueError("Non-blocking socket (timeout=0) is not supported")
        sock = mail_socket(self.host, self.port, timeout)
        if isinstance(self, imaplib.IMAP4_SSL):
            sock = self.ssl_context.wrap_socket(sock, server_hostname=self.host)
        return sock


def mail_tls():
    """TLS context for every SMTP/IMAP connection: the server's certificate and host name are verified (Python's
    smtplib/imaplib defaults don't verify, so a man-in-the-middle could read the mailbox login)."""
    return ssl.create_default_context()


@functools.lru_cache(maxsize=None)
def guarded_mail(cls):
    """cls (smtplib.SMTP, smtplib.SMTP_SSL, imaplib.IMAP4_SSL...) with its socket checked like fetch_page's. Use it
    for every mail server a user typed in (after check_mail_host)."""
    return type(f"Guarded{cls.__name__}", (_MailGuard, cls), {})


def safe_href(url):
    """Only http(s) and mailto links are put in pages; anything else (javascript:, data:) becomes '#'."""
    u = (url or "").strip()
    return u if re.match(r"(?i)^(https?://|mailto:)", u) else "#"


# ---------------------------------------------------------------- URL helpers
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
    host = (urlparse(normalize_url(url)).hostname or "").lower()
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
