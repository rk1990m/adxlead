"""A campaign's logo in its emails.

The logo is uploaded through the vault (`vault.receive(..., "logo")`), which redraws it as a small PNG without
metadata. It goes inside the email itself (an inline image, `cid:`), not as a link to a server, so it shows without
"load images" in most mail apps and tells nobody when the email is opened.

Where it shows (`show_in`):
- replies (default): replies, proposals and payment emails - people who are already talking to you.
- all: cold emails too. Images in a first email to a stranger make spam filters more suspicious, so the app says so.
- off: kept but not used.
"""
import hashlib

from . import db

SHOW_IN = ("replies", "all", "off")


def get(conn, campaign_id):
    if not campaign_id:
        return None
    row = conn.execute("SELECT * FROM brand_logos WHERE campaign_id=?", (int(campaign_id),)).fetchone()
    return dict(row) if row else None


def info(conn, campaign_id):
    row = get(conn, campaign_id)
    if not row:
        return {"has_logo": False, "show_in": "replies"}
    return {"has_logo": True, "show_in": row["show_in"], "width": row["width"], "height": row["height"],
            "version": (row["sha256"] or "")[:12], "updated_at": row["updated_at"]}


def save(conn, campaign_id, png, width, height):
    conn.execute("INSERT INTO brand_logos (campaign_id, png, width, height, sha256, updated_at) VALUES (?,?,?,?,?,?) "
                 "ON CONFLICT(campaign_id) DO UPDATE SET png=excluded.png, width=excluded.width, height=excluded.height, "
                 "sha256=excluded.sha256, updated_at=excluded.updated_at",
                 (int(campaign_id), png, width, height, hashlib.sha256(png).hexdigest(), db.now()))
    conn.commit()


def set_show_in(conn, campaign_id, show_in):
    if show_in not in SHOW_IN:
        raise ValueError(show_in)
    conn.execute("UPDATE brand_logos SET show_in=?, updated_at=? WHERE campaign_id=?", (show_in, db.now(), int(campaign_id)))
    conn.commit()


def delete(conn, campaign_id):
    conn.execute("DELETE FROM brand_logos WHERE campaign_id=?", (int(campaign_id),))
    conn.commit()


def for_email(conn, campaign_id, cold, alt):
    """What mailer.send needs to add the logo to this email, or None."""
    row = get(conn, campaign_id)
    if not row or row["show_in"] == "off" or (cold and row["show_in"] != "all"):
        return None
    return {"png": row["png"], "width": row["width"], "height": row["height"], "alt": (alt or "Logo")[:80]}
