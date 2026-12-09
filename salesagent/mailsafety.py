"""Incoming email safety: replies from leads (closer.py) and emails to the support inbox (support.py).

What AdxLead does with an incoming email:
- Reads only its text. HTML is turned into plain text (scripts, styles and tags removed); the dashboard shows it
  as plain text, so nothing in it can run and links are not clickable.
- Attachments are never saved, opened, forwarded or shown for download. They are only listed (name, type, size)
  and checked in memory: dangerous file types, double extensions (invoice.pdf.exe), Office files with macros,
  password-protected archives, the EICAR test signature, and ClamAV when it is installed on the server
  (the bytes go to a random-named 0600 file in the vault's quarantine for the scan and are deleted at once).
- Links in the text are listed when they look like phishing (raw IP address, punycode look-alike domain,
  URL shortener, user@host trick).
- An email with a risky attachment or link never gets an automatic answer: it waits for a person, with a note
  saying what was found, so nobody opens it in their mail app by mistake.
- Very large emails are only partly downloaded (headers + the start of the body); their attachments count as
  risky because they could not be checked.
"""
import html as htmllib
import io
import logging
import os
import re
import secrets
import zipfile

log = logging.getLogger(__name__)

MAX_FETCH = 15 * 1024 * 1024          # download at most this much of one email
PARTIAL_BYTES = 300_000               # for bigger ones: headers + the first 300 KB of the body
SCAN_MAX = 10 * 1024 * 1024           # attachments bigger than this aren't scanned

DANGEROUS = {  # run code when opened on Windows/Mac/Linux, or hide something that does
    "exe", "com", "scr", "pif", "bat", "cmd", "msi", "msp", "dll", "cpl", "jar", "js", "jse", "vbs", "vbe", "wsf",
    "wsh", "ps1", "psm1", "hta", "lnk", "reg", "inf", "scf", "url", "iso", "img", "vhd", "vhdx", "apk", "app",
    "dmg", "pkg", "sh", "command", "elf", "bin", "run", "chm", "xll", "gadget", "appx", "msix", "one", "svg",
    "html", "htm", "xhtml", "shtml", "mht", "mhtml",
    "vb", "ws", "wsc", "msc", "msh", "mde", "ade", "adp", "accde", "application", "appref-ms", "diagcab", "library-ms",
    "settingcontent-ms", "xbap", "jnlp", "iqy", "slk", "sct", "ins", "isp", "pcd", "xlam", "xla", "ppa", "website",
}
MACRO = {"docm", "dotm", "xlsm", "xltm", "xlam", "pptm", "potm", "ppam", "sldm", "xlsb"}   # .xlsb can carry macros
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"     # old Office files (.doc, .xls, .ppt)
OLE_VBA = ("_VBA_PROJECT".encode("utf-16-le"), b"_VBA_PROJECT")   # their macro storage (Word and Excel)
ARCHIVE = {"zip", "rar", "7z", "gz", "tgz", "tar", "bz2", "xz", "cab", "arj", "ace", "lzh", "z"}
EXEC_MAGIC = (b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xce")
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly", "cutt.ly",
              "shorturl.at", "rb.gy", "tiny.cc", "t.ly", "s.id", "v.gd"}
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.I)


# ---------------------------------------------------------------- text
def html_to_text(markup):
    """Plain text of an HTML email: no scripts, styles, comments or tags; entities decoded."""
    s = re.sub(r"(?is)<(script|style|head|title|noscript|template)\b.*?</\1\s*>", " ", markup or "")
    s = re.sub(r"(?s)<!--.*?-->", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6])\s*>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = htmllib.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()


def text_of(msg):
    """The readable text of an email.message.Message: the plain-text part, else the HTML part made plain."""
    def decode(part):
        payload = part.get_payload(decode=True)
        if payload is None:
            return str(part.get_payload() or "")
        return payload.decode(part.get_content_charset() or "utf-8", "replace")
    if not msg.is_multipart():
        body = decode(msg)
        return html_to_text(body) if msg.get_content_type() == "text/html" else body
    for part in msg.walk():
        if part.get_content_type() == "text/plain" and not _is_attachment(part):
            return decode(part)
    for part in msg.walk():
        if part.get_content_type() == "text/html" and not _is_attachment(part):
            return html_to_text(decode(part))
    for part in msg.walk():
        if part.get_content_type() == "message/delivery-status":
            return decode(part)
    return ""


HREF_RE = re.compile(r"""(?i)\bhref\s*=\s*["']?\s*([^"'\s>]+)""")


def link_text(msg):
    """The text plus every link target hidden in the HTML part (<a href="http://1.2.3.4/...">Your invoice</a> shows
    only "Your invoice" in the plain text, so risky_links must also see the hrefs)."""
    text = text_of(msg)
    hrefs = []
    for part in (msg.walk() if msg.is_multipart() else [msg]):
        if part.get_content_type() == "text/html" and not _is_attachment(part):
            payload = part.get_payload(decode=True)
            markup = payload.decode(part.get_content_charset() or "utf-8", "replace") if payload is not None else str(part.get_payload() or "")
            hrefs += [htmllib.unescape(h) for h in HREF_RE.findall(markup[:2_000_000])][:200]
    return text + ("\n" + "\n".join(hrefs) if hrefs else "")


# ---------------------------------------------------------------- attachments
def _is_attachment(part):
    disp = str(part.get("Content-Disposition") or "").lower()
    return "attachment" in disp or (bool(part.get_filename()) and not part.get_content_type().startswith("text/plain"))


def _exts(name):
    parts = (name or "").lower().rsplit("/", 1)[-1].split(".")
    return [p.strip() for p in parts[1:] if p.strip()]


def _zip_findings(data):
    """Risk inside a zip: encrypted entries (scanners can't look in), executables or macro files."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for i in zf.infolist()[:500]:
                if i.flag_bits & 0x1:
                    return "password-protected archive (scanners can't look inside)"
                inner = _exts(i.filename)
                if inner and (inner[-1] in DANGEROUS or inner[-1] in MACRO):
                    return f"archive contains {i.filename.rsplit('/', 1)[-1][:60]}"
                if inner and inner[-1] in ARCHIVE:          # only one level is looked into
                    return "archive inside an archive (inner contents not checked)"
    except (zipfile.BadZipFile, RuntimeError, ValueError, OSError):
        return "damaged or disguised archive"
    return None


def scan_bytes(data, scanner=None):
    """'infected: name', 'clean' or None (no scanner installed). Writes the bytes to a random-named private file
    in the quarantine only for the scan, then deletes it."""
    from . import vault
    scan = scanner or vault.clamav_scan
    if scanner is None and not vault.clamav_command():
        return None
    spot = vault.vault_dir() / f"mail-{secrets.token_hex(16)}"
    try:
        fd = os.open(spot, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        return scan(spot)
    except Exception as exc:                      # a scanner error: treat the file as unchecked
        log.warning("attachment scan failed: %s", exc)
        return "error"
    finally:
        try:
            spot.unlink()
        except OSError:
            pass


def check_attachment(name, ctype, data, scanner=None):
    """One attachment -> {name, type, size, risk, reason}. risk: virus | dangerous | unchecked | ok."""
    name = re.sub(r"[\x00-\x1f]", "", name or "")[:120] or "(no name)"
    info = {"name": name, "type": (ctype or "")[:80], "size": len(data or b""), "risk": "ok", "reason": ""}
    exts = _exts(name)
    last = exts[-1] if exts else ""
    data = data or b""
    if EICAR in data:
        info.update(risk="virus", reason="virus test signature (EICAR)")
        return info
    if last in DANGEROUS:
        info.update(risk="dangerous", reason=f".{last} files can run code when opened")
    elif len(exts) >= 2 and exts[-2] in {"pdf", "doc", "docx", "xls", "xlsx", "jpg", "jpeg", "png", "txt", "csv"} \
            and last not in {"pdf", "doc", "docx", "xls", "xlsx", "jpg", "jpeg", "png", "txt", "csv", "zip"}:
        info.update(risk="dangerous", reason=f"double extension (.{exts[-2]}.{last}) hides the real file type")
    elif last in MACRO:
        info.update(risk="dangerous", reason="Office file with macros")
    elif data.startswith(OLE_MAGIC) and any(m in data for m in OLE_VBA):
        info.update(risk="dangerous", reason="old Office file with macros")
    elif data.startswith(EXEC_MAGIC):
        info.update(risk="dangerous", reason="a program disguised with another name")
    elif last in ARCHIVE or data.startswith(b"PK\x03\x04") and last not in {"docx", "xlsx", "pptx", "odt", "ods"}:
        found = _zip_findings(data) if data.startswith(b"PK\x03\x04") else "archive (contents not checked)"
        if found:
            info.update(risk="dangerous" if "contains" in found or "disguised" in found else "unchecked", reason=found)
    if info["risk"] in ("ok", "unchecked") and data and len(data) <= SCAN_MAX:
        result = scan_bytes(data, scanner)
        if result and result.startswith("infected"):
            info.update(risk="virus", reason=result.split(":", 1)[-1].strip() or "virus")
        elif result == "error" and info["risk"] == "ok":
            info.update(risk="unchecked", reason="the virus scanner couldn't check it")
    return info


def attachments(msg, scanner=None, partial=False):
    """All attachments of an email, each checked. `partial`: the email was too big to download whole."""
    out = []
    for part in msg.walk():
        if part.is_multipart() or not _is_attachment(part):
            continue
        try:
            data = part.get_payload(decode=True) or b""
        except Exception:
            data = b""
        a = check_attachment(part.get_filename() or "", part.get_content_type(), data, scanner)
        if partial and a["risk"] == "ok":
            a.update(risk="unchecked", reason="email too large to check completely")
        out.append(a)
        if len(out) >= 20:
            break
    return out


# ---------------------------------------------------------------- links
def risky_links(text):
    """Links that look like phishing: raw IP address, punycode look-alike, URL shortener, user@host trick."""
    found = []
    for url in URL_RE.findall(text or "")[:200]:
        host = re.sub(r"^https?://", "", url, flags=re.I).split("/", 1)[0].lower()
        why = None
        if "@" in host:
            why = "hides the real address after @"
        else:
            host = host.split(":", 1)[0]
            if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host) or host.startswith("["):
                why = "goes to a raw IP address"
            elif "xn--" in host:
                why = "look-alike domain (punycode)"
            elif host in SHORTENERS:
                why = "shortened link hides where it goes"
        if why:
            found.append({"url": url[:200], "reason": why})
        if len(found) >= 5:
            break
    return found


# ---------------------------------------------------------------- the verdict
def verdict(atts, links):
    """(hold, note): hold = never answer automatically; note = what the person should know, or ''."""
    bad = [a for a in atts if a["risk"] in ("virus", "dangerous")]
    unchecked = [a for a in atts if a["risk"] == "unchecked"]
    parts = []
    if any(a["risk"] == "virus" for a in atts):
        parts.append("VIRUS found in " + ", ".join(a["name"] for a in atts if a["risk"] == "virus") +
                     " - delete this email in your mail app, don't open the attachment")
    elif bad:
        parts.append("risky attachment: " + "; ".join(f"{a['name']} ({a['reason']})" for a in bad[:3]) +
                     " - don't open it")
    if unchecked:
        parts.append("attachment not checked: " + "; ".join(f"{a['name']} ({a['reason']})" for a in unchecked[:3]))
    if links:
        parts.append("suspicious link: " + "; ".join(f"{l['url'][:60]} ({l['reason']})" for l in links[:2]))
    if atts and not parts:
        parts.append(f"{len(atts)} attachment(s), not opened by AdxLead")
    hold = bool(bad or unchecked or links)
    return hold, "; ".join(parts)


def has_virus(atts):
    return any(a["risk"] == "virus" for a in atts)


def fetch_message(im, num):
    """Raw bytes of one email from an IMAP connection, read-only. Emails over MAX_FETCH: headers + the start of
    the body only. Returns (raw bytes, partial)."""
    _, meta = im.fetch(num, "(RFC822.SIZE)")
    m = re.search(rb"RFC822\.SIZE (\d+)", meta[0] if meta and isinstance(meta[0], bytes) else b"")
    size = int(m.group(1)) if m else 0
    if size and size > MAX_FETCH:
        _, head = im.fetch(num, "(BODY.PEEK[HEADER])")
        _, body = im.fetch(num, f"(BODY.PEEK[TEXT]<0.{PARTIAL_BYTES}>)")
        h = head[0][1] if head and isinstance(head[0], tuple) else b""
        b = body[0][1] if body and isinstance(body[0], tuple) else b""
        return h + b, True
    _, parts = im.fetch(num, "(BODY.PEEK[])")
    if parts and parts[0] and isinstance(parts[0], tuple):
        return parts[0][1], False
    return b"", False
