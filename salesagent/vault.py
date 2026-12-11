"""Upload vault: every uploaded file waits in quarantine and is checked before anything reaches the database.

Flow for each upload (`receive`):
1. The purpose decides which file types are allowed (`PURPOSES`): leads import = CSV only, price list = CSV or
   Excel .xlsx. The extension AND the file's real content (magic bytes) must both match; a renamed .exe is refused.
2. The bytes are written to data/vault/quarantine/<random name> (owner-only file mode, outside every folder the
   web server serves, never executed).
3. Checks: size cap; a file that failed before (same SHA-256) is refused at once; the EICAR test signature;
   CSV = plain text only (no binary bytes, no HTML/script document, no executable header); XLSX = a real Excel
   workbook with no macros (vbaProject), embedded objects, ActiveX, external links, encrypted parts, path tricks
   or zip-bomb compression; then ClamAV when it is installed on the server (`deploy/install-clamav.sh`).
4. Clean: the bytes are handed back to the caller (which parses them into rows) and the quarantine copy is
   deleted. Refused: the copy is deleted, the hash and reason are kept in `vault_files`, and a file that looks
   like malware alerts the owner.
Nothing uploaded is ever stored as a file, served back, or opened by anything but our own parsers.
"""
import hashlib
import io
import logging
import os
import re
import secrets
import time
import shutil
import subprocess
import zipfile
from pathlib import Path

from . import db

log = logging.getLogger(__name__)

PURPOSES = {
    "leads_csv": {"types": {".csv"}, "max_bytes": 5 * 1024 * 1024, "label": "a CSV file (.csv)"},
    "price_list": {"types": {".csv", ".xlsx"}, "max_bytes": 2 * 1024 * 1024, "label": "an Excel (.xlsx) or CSV file"},
    # Admin > Business database: a list of businesses for the master (owner only)
    "master_csv": {"types": {".csv"}, "max_bytes": 5 * 1024 * 1024, "label": "a CSV file (.csv)"},
    "newsletter_csv": {"types": {".csv"}, "max_bytes": 5 * 1024 * 1024, "label": "a CSV file (.csv)"},
    "logo": {"types": {".png", ".jpg", ".jpeg", ".webp"}, "max_bytes": 1024 * 1024, "label": "a PNG, JPG or WebP image"},
    # a screenshot for the help assistant: redrawn smaller, read by the AI once, never saved or served
    "help_screenshot": {"types": {".png", ".jpg", ".jpeg", ".webp"}, "max_bytes": 6 * 1024 * 1024,
                        "label": "a PNG, JPG or WebP image", "box": (1600, 1600), "max_pixels": 16_000_000,
                        "out": "jpeg"},
}
# no SVG (it can carry scripts) and no GIF; images are decoded and drawn again, so nothing hidden in the file survives
IMAGE_MAGIC = {".png": (b"\x89PNG\r\n\x1a\n",), ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",), ".webp": (b"RIFF",)}
IMAGE_MAX_PIXELS = 25_000_000                 # 5000 x 5000: anything bigger is a decompression bomb, not a logo
LOGO_BOX = (400, 120)                         # stored size at most; emails show it at half (200 x 60)

EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"

# file headers of things that must never come in as a "CSV"
BINARY_HEADERS = (b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa", b"%PDF", b"PK\x03\x04",
                  b"\xd0\xcf\x11\xe0", b"Rar!", b"7z\xbc\xaf", b"\x1f\x8b", b"#!", b"{\\rtf", b"\x00asm")
HTML_START = re.compile(rb"^\s*(<!doctype|<html|<script|<\?xml|<svg|<\?php)", re.I)

XLSX_MAX_ENTRIES = 1000
XLSX_MAX_UNPACKED = 40 * 1024 * 1024         # 40 MB unpacked at most
XLSX_MAX_RATIO = 100                         # compressed 1 KB may unpack to 100 KB, no more (zip bombs)
XLSX_FORBIDDEN = ("vbaproject", "xl/embeddings/", "xl/activex/", "xl/externallinks/", "customui/", "xl/macrosheets/",
                  "xl/dialogsheets/", "oleobject", ".bin", ".exe", ".dll", ".js", ".vbs", ".ps1", ".bat", ".cmd", ".scr")


class Rejected(Exception):
    def __init__(self, message, malware=False):
        super().__init__(message)
        self.message, self.malware = message, malware


_swept = set()


def _sweep(d):
    """Delete quarantine files left behind by a crash (once per folder per process)."""
    if str(d) in _swept:
        return
    _swept.add(str(d))
    cutoff = time.time() - 3600
    for f in d.iterdir():
        try:
            if f.is_file() and f.stat().st_mtime < cutoff:
                f.unlink()
        except OSError:
            pass


def vault_dir(conn=None):
    """data/vault/quarantine next to the platform database (customer databases live in data/accounts/)."""
    main = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "") if conn is not None else ""
    base = Path(main).parent if main else db.db_path().parent
    if base.name == "accounts":
        base = base.parent
    d = base / "vault" / "quarantine"
    d.mkdir(parents=True, exist_ok=True)
    _sweep(d)
    try:
        d.parent.chmod(0o700)
        d.chmod(0o700)
    except OSError:
        pass
    return d


def clean_name(name):
    base = os.path.basename(str(name or "").replace("\\", "/"))
    return re.sub(r"[^\w .()-]", "_", base)[:120] or "upload"


def extension(name):
    return Path(clean_name(name)).suffix.lower()


def check_csv(data):
    if data.startswith(BINARY_HEADERS) or b"\x00" in data[:65536]:
        raise Rejected("This isn't a plain CSV file. Export your sheet as CSV (comma separated) and try again.")
    if HTML_START.match(data[:512]):
        raise Rejected("This file is a web page or script, not a CSV. Export your sheet as CSV and try again.")
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            data.decode("cp1252")
        except UnicodeDecodeError:
            raise Rejected("This CSV has text the app can't read. Save it as CSV UTF-8 and try again.")


def check_xlsx(data):
    if not data.startswith(b"PK\x03\x04"):
        raise Rejected("This isn't a real Excel .xlsx file. Open it in Excel and save as .xlsx, or upload a CSV.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise Rejected("This Excel file is damaged. Open it in Excel and save it again, or upload a CSV.")
    with zf:
        infos = zf.infolist()
        if len(infos) > XLSX_MAX_ENTRIES:
            raise Rejected("This Excel file has too many parts to be a price list.")
        names = {i.filename.lower() for i in infos}
        if "[content_types].xml" not in names or "xl/workbook.xml" not in names:
            raise Rejected("This isn't a real Excel workbook. Save it as .xlsx, or upload a CSV.")
        unpacked = 0
        for i in infos:
            n = i.filename.replace("\\", "/").lower()
            if n.startswith("/") or ".." in n.split("/") or ":" in n:
                raise Rejected("This Excel file has unsafe paths inside it.", malware=True)
            if i.flag_bits & 0x1:
                raise Rejected("This Excel file is password protected. Remove the password and try again.")
            if any(bad in n for bad in XLSX_FORBIDDEN):
                raise Rejected("This Excel file has macros, embedded objects or links to other files. Save a plain "
                               "copy (File, Save as, Excel Workbook .xlsx) or upload a CSV.", malware="vbaproject" in n or n.endswith((".exe", ".dll", ".js", ".vbs", ".ps1", ".bat", ".cmd", ".scr")))
            unpacked += i.file_size
            if unpacked > XLSX_MAX_UNPACKED or (i.compress_size and i.file_size / i.compress_size > XLSX_MAX_RATIO and i.file_size > 1024 * 1024):
                raise Rejected("This Excel file unpacks to far more data than a price list.", malware=True)
        types = zf.read("[Content_Types].xml")[:200_000].lower()
        if b"macroenabled" in types or b"vbaproject" in types:
            raise Rejected("This Excel file has macros. Save it as a plain .xlsx workbook, or upload a CSV.", malware=True)
        for i in infos:                                  # EICAR or executables hidden in a part
            if i.file_size <= 2 * 1024 * 1024:
                part = zf.read(i)
                if EICAR in part or part.startswith((b"MZ", b"\x7fELF")):
                    raise Rejected("This file contains a virus signature.", malware=True)


def clean_image(data, ext, box=None, max_pixels=None, out_format="png"):
    """Check an image by its content and draw it again, smaller, without any metadata. Returns (bytes, width, height).
    The original bytes are never kept, so anything hidden in them is gone. Logos come back as PNG; screenshots as JPEG
    (`out_format`), shrunk before converting so a big picture never sits in memory at full size in RGBA."""
    from PIL import Image, ImageOps
    limit = max_pixels or IMAGE_MAX_PIXELS
    if not data.startswith(IMAGE_MAGIC[ext]) or (ext == ".webp" and data[8:12] != b"WEBP"):
        raise Rejected("This isn't a real PNG, JPG or WebP image. Export it again as PNG and try again.")
    try:
        with Image.open(io.BytesIO(data)) as probe:
            w, h = probe.size
            side = 8000 if out_format == "jpeg" else 6000          # wide screens yes, absurd logo sizes no
            if w * h > limit or w > side or h > side:
                raise Rejected("This image is far too large. Take a smaller screenshot or export it smaller.",
                               malware=w * h > 4 * IMAGE_MAX_PIXELS)
            if (probe.format or "").lower() not in ("png", "jpeg", "webp"):
                raise Rejected("Upload a PNG, JPG or WebP image.")
            probe.verify()
        target = box or LOGO_BOX
        with Image.open(io.BytesIO(data)) as im:
            if out_format == "jpeg" and (im.format or "").lower() == "jpeg":
                im.draft("RGB", target)                  # decode a JPEG straight at a smaller size
            im = ImageOps.exif_transpose(im)
            if out_format == "jpeg":
                im.thumbnail(target, Image.LANCZOS, reducing_gap=3.0)
                if im.mode in ("RGBA", "LA", "P"):
                    im = im.convert("RGBA")
                    bg = Image.new("RGB", im.size, (255, 255, 255))
                    bg.paste(im, mask=im.split()[-1])
                    im = bg
                else:
                    im = im.convert("RGB")
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=85, optimize=True)
                return buf.getvalue(), im.width, im.height
            im = im.convert("RGBA")
            im.thumbnail(target, Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "PNG", optimize=True)
            return buf.getvalue(), im.width, im.height
    except Rejected:
        raise
    except Image.DecompressionBombError:
        raise Rejected("This image is far too large.", malware=True)
    except Exception:
        raise Rejected("This image can't be read. Export it again as PNG and try again.")


def clamav_command():
    """The ClamAV scanner on this server, if installed: the daemon client first (fast), else the one-shot scanner."""
    if os.environ.get("VAULT_CLAMAV") == "off":
        return None
    for exe, extra in (("clamdscan", ["--fdpass"]), ("clamscan", [])):
        path = shutil.which(exe)
        if path:
            return [path, "--no-summary", "--infected", *extra]
    return None


def clamav_scan(path):
    """'clean', 'infected: <name>' or None when no scanner is installed. A scanner error refuses the file."""
    cmd = clamav_command()
    if not cmd:
        return None
    try:
        r = subprocess.run([*cmd, str(path)], capture_output=True, text=True, timeout=120)
    except (subprocess.TimeoutExpired, OSError) as exc:
        log.warning("ClamAV failed: %s", exc)
        raise Rejected("The virus scanner didn't answer. Try again in a minute.")
    if r.returncode == 0:
        return "clean"
    if r.returncode == 1:
        found = (r.stdout.strip().splitlines() or ["virus"])[-1].split(":", 1)[-1].replace("FOUND", "").strip()
        return f"infected: {found[:80]}"
    log.warning("ClamAV error %s: %s", r.returncode, (r.stderr or r.stdout)[:300])
    raise Rejected("The virus scanner couldn't check this file. Try again in a minute.")


def _record(conn, purpose, name, size, digest, status, reason, scanner, user):
    conn.execute("INSERT INTO vault_files (purpose, name, size, sha256, status, reason, scanner, user_name, created_at) "
                 "VALUES (?,?,?,?,?,?,?,?,?)", (purpose, name, size, digest, status, reason, scanner, user, db.now()))
    conn.commit()


def receive(conn, upload, purpose, user=None, alert=None):
    """Take a Werkzeug FileStorage through the vault. Returns (clean bytes, cleaned file name); raises Rejected.
    For images the first value is (png bytes, width, height) of the redrawn image."""
    rule = PURPOSES[purpose]
    name = clean_name(getattr(upload, "filename", ""))
    ext = extension(name)
    if ext not in rule["types"]:
        raise Rejected(f"Upload {rule['label']}. Other file types aren't accepted.")
    data = upload.read(rule["max_bytes"] + 1)
    if not data:
        raise Rejected("The file is empty.")
    if len(data) > rule["max_bytes"]:
        raise Rejected(f"The file must be under {rule['max_bytes'] // (1024 * 1024)} MB.")
    digest = hashlib.sha256(data).hexdigest()
    spot = vault_dir(conn) / secrets.token_hex(16)              # random name, no extension: nothing can run it
    fd = os.open(spot, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    scanner = "built-in"
    try:
        if conn.execute("SELECT 1 FROM vault_files WHERE sha256=? AND status='rejected'", (digest,)).fetchone():
            raise Rejected("This file was refused before and can't be uploaded.")
        if EICAR in data:
            raise Rejected("This file contains a virus signature.", malware=True)
        image = None
        if ext == ".csv":
            check_csv(data)
        elif ext == ".xlsx":
            check_xlsx(data)
        else:
            image = clean_image(data, ext, rule.get("box"), rule.get("max_pixels"), rule.get("out", "png"))
        verdict = clamav_scan(spot)
        if verdict:
            scanner = "built-in+clamav"
            if verdict.startswith("infected"):
                raise Rejected("The virus scanner found something harmful in this file.", malware=verdict)
        _record(conn, purpose, name, len(data), digest, "clean", None, scanner, user)
        return (image if image else data), name
    except Rejected as exc:
        _record(conn, purpose, name, len(data), digest, "rejected", exc.message, scanner, user)
        if exc.malware:
            log.warning("Vault refused a harmful upload (%s, %s, account %s)", name, digest[:12], db.account_id_of(conn))
            if alert:
                try:
                    alert("Harmful file upload blocked",
                          f"Account #{db.account_id_of(conn)} ({user or 'unknown user'}) uploaded {name} "
                          f"(sha256 {digest[:16]}...). It was refused and deleted: {exc.message}"
                          + (f" Scanner: {exc.malware}." if isinstance(exc.malware, str) else ""))
                except Exception:
                    pass
        raise
    finally:
        try:
            spot.unlink()
        except FileNotFoundError:
            pass
