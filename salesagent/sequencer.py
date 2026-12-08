"""Agent 5 - Sequencer: moves every lead through the email sequence on autopilot.

ready         -> step 1 scheduled in the prospect's next send window
in_sequence   -> step 2 (follow-up), then step 4 (last follow-up) after the configured gaps, if no reply.
                 Owner 2026-12-08: two follow-ups, three cold emails per lead; step 3 is no longer queued (a lead
                 already sent step 3 still gets step 4).
after step 4  -> nurture (one check-in after ~90 days), then lost
Replies, bounces and unsubscribes stop the sequence (handled by the inbox/closer).
"""
import logging
from datetime import datetime, timedelta, timezone

from . import campaigns, db, plans, quality, writer
from .schedule import iso, lead_tz, next_send_time, parse

log = logging.getLogger(__name__)

SEQ_KINDS = ("first", "followup", "nurture")
DEFAULT_GAPS = [3, 7]          # days: email 1 -> follow-up, follow-up -> last follow-up


def gaps_of(days):
    """[to follow-up, to last follow-up]. Old campaigns saved three gaps (3 follow-ups): first and last are used."""
    d = [int(x) for x in (days or []) if str(x).strip()]
    if len(d) >= 3:
        return [d[0], d[-1]]
    if len(d) == 2:
        return d
    return list(DEFAULT_GAPS)


def _last_seq_message(conn, lead_id):
    return conn.execute(
        "SELECT * FROM messages WHERE lead_id=? AND kind IN ('first','followup','nurture') "
        "AND status NOT IN ('skipped') ORDER BY id DESC LIMIT 1", (lead_id,)).fetchone()


def _previous_text(conn, lead_id):
    rows = conn.execute("SELECT body FROM messages WHERE lead_id=? AND kind IN ('first','followup','nurture') "
                        "AND status='sent' ORDER BY id", (lead_id,)).fetchall()
    return "\n---\n".join((r["body"] or "")[:600] for r in rows)


def _first_sent(conn, lead_id):
    return conn.execute("SELECT * FROM messages WHERE lead_id=? AND kind='first' AND status='sent' "
                        "ORDER BY id LIMIT 1", (lead_id,)).fetchone()


def queue_step(conn, lead, step, cfg, now):
    cfg = campaigns.for_lead(conn, cfg, lead)
    account = db.account_of(conn, lead)
    if step == 1 and plans.room(conn, "contacted_per_month", account, cfg) == 0:
        return False          # the plan's new leads for this month are used up; the lead waits for next month
    rules = cfg.get("_plan") or {}
    if rules.get("expired"):
        return False          # the trial is over: nothing new goes out until they upgrade
    done = plans.cold_sent(conn, account) if ("ai_emails" in rules or "auto_send" in rules) else 0
    if "ai_emails" in rules and done >= rules["ai_emails"]:
        cfg = {**cfg, "_no_ai": True}          # trial: after the first AI emails, the plain template
    subject, body, review = writer.write_reviewed(conn, lead, step, cfg, _previous_text(conn, lead["id"]))
    first = _first_sent(conn, lead["id"])
    kind = "first" if step == 1 else ("nurture" if step == 5 else "followup")
    in_reply_to = None
    if step in (2, 3, 4) and first:
        subject = first["subject"] if (first["subject"] or "").lower().startswith("re:") else f"Re: {first['subject']}"
        in_reply_to = first["message_id"]
    status = "approved" if cfg.get("autopilot", True) else "draft"
    note = quality.note(review) if review else None
    qs = quality.settings(cfg)
    fid = (review or {}).get("format")
    if fid:
        note = f"Approved format {fid}."     # the user approved these words already: no first-emails check
    if status == "approved" and step == 1 and lead["campaign_id"] and qs["approve_first"] > 0 and not fid:
        done = conn.execute("SELECT COUNT(*) FROM messages m JOIN leads l ON l.id=m.lead_id WHERE l.campaign_id=? "
                            "AND m.kind='first' AND m.status IN ('approved','sent')", (lead["campaign_id"],)).fetchone()[0]
        if done < qs["approve_first"]:
            status = "draft"         # the first emails of a new campaign wait for you to read them
            note = f"First emails of this campaign ({done + 1} of {qs['approve_first']}): please check. " + (note or "")
    if status == "approved" and review and not review["ok"] and not fid:
        status = "draft"
        note = "Low quality score, please check. " + (note or "")
    if db.is_tenant(conn):
        from . import abuse
        why = abuse.prohibited(subject, body)
        spam = None if why else abuse.spammy(subject, body)
        if why or spam:
            status = "draft"
            note = (f"Not allowed by the acceptable use policy ({why}); it can't be sent. " if why
                    else f"Looks like spam ({spam}); please rewrite before approving. ") + (note or "")
    if status == "approved" and "auto_send" in rules and done >= rules["auto_send"]:
        status = "draft"
        note = f"Trial: the first {rules['auto_send']} emails went out automatically; approve each one from here. " + (note or "")
    when = next_send_time(cfg, lead_tz(cfg, lead), now)
    db.add_message(conn, lead["id"], kind, subject, body, status=status, step=step,
                   in_reply_to=in_reply_to, scheduled_at=iso(when), note=note,
                   quality=review["score"] if review else None, format_id=fid)
    db.update_lead(conn, lead["id"], seq_step=step, status="in_sequence", next_action_at=None)
    db.log_event(conn, lead["id"], f"email_queued:{step}", f"{subject} (send {iso(when)})")


ACTIVE = ("in_sequence", "replied", "interested", "meeting_booked", "proposal_sent")


def busy_elsewhere(conn, lead):
    """True while another campaign has an open conversation with the same company, so one company never
    gets two cold sequences at once."""
    if not lead["company_id"]:
        return False
    return bool(conn.execute(f"SELECT 1 FROM leads WHERE company_id=? AND id!=? AND status IN ({','.join('?' * len(ACTIVE))})",
                             (lead["company_id"], lead["id"], *ACTIVE)).fetchone())


def held_for_everyone(conn, cfg, lead):
    """True when the shared signals say this business shouldn't get this campaign's cold email now. Logged once a day."""
    from . import master
    lcfg = campaigns.for_lead(conn, cfg, lead)
    why = master.blocked(conn, lead["email"], lead["company_id"], master.offer_category(lcfg), db.account_of(conn, lead))
    if why:
        today = datetime.now(timezone.utc).date().isoformat()
        if not conn.execute("SELECT 1 FROM events WHERE lead_id=? AND type='held_shared' AND created_at>=?", (lead["id"], today)).fetchone():
            db.log_event(conn, lead["id"], "held_shared", f"Waiting: this business {why}.")
    return bool(why)


def _first_email(conn, cfg, lead, now):
    """Write step 1 for one ready lead after every check. True when an email was queued."""
    if db.is_suppressed(conn, lead["email"], db.account_of(conn, lead)):
        db.set_status(conn, lead["id"], "unsubscribed")
        return False
    if busy_elsewhere(conn, lead):
        return False   # another campaign is talking to this company right now; start when it's done
    if held_for_everyone(conn, cfg, lead):
        return False   # what any user learned says not now (spam, a recent "no", another user's conversation)
    from . import verify
    if not verify.gate(conn, campaigns.for_lead(conn, cfg, lead), lead, now):
        return False   # the address check said no (and no other address of the company passed)
    lead = db.get_lead(conn, lead["id"])
    return queue_step(conn, lead, 1, cfg, now) is not False      # False = plan limit for this month reached


def preview(conn, cfg, campaign_id, want=3, now=None):
    """Start sending's preview: make sure a few first emails of this campaign are written (as drafts, so nothing
    goes out) and return the cold emails waiting to go, with how many ready leads still get one on Start."""
    now = now or datetime.now(timezone.utc)
    cold = ("first", "followup", "nurture")
    marks = ",".join("?" * len(cold))
    q = (f"SELECT m.*, l.company, l.contact_name, l.email AS lead_email FROM messages m JOIN leads l ON l.id=m.lead_id WHERE l.campaign_id=? "
         f"AND m.kind IN ({marks}) AND m.status IN ('draft','escalated','approved') ORDER BY m.id LIMIT ?")
    have = conn.execute(q, (campaign_id, *cold, want)).fetchall()
    if len(have) < want:
        draft_cfg = {**cfg, "autopilot": False}           # written as drafts: Start sending approves them
        for lead in conn.execute("SELECT * FROM leads WHERE status='ready' AND campaign_id=? "
                                 "ORDER BY fits IS NULL, fits DESC, score DESC LIMIT ?", (campaign_id, want * 3)).fetchall():
            if _first_email(conn, draft_cfg, lead, now):
                have = conn.execute(q, (campaign_id, *cold, want)).fetchall()
                if len(have) >= want:
                    break
    waiting = conn.execute(f"SELECT COUNT(*) FROM messages m JOIN leads l ON l.id=m.lead_id WHERE l.campaign_id=? "
                           f"AND m.kind IN ({marks}) AND m.status IN ('draft','escalated','approved')", (campaign_id, *cold)).fetchone()[0]
    ready = conn.execute("SELECT COUNT(*) FROM leads WHERE status='ready' AND campaign_id=?", (campaign_id,)).fetchone()[0]
    return {"emails": [{"id": m["id"], "to": m["lead_email"], "company": m["company"], "name": m["contact_name"] or "",
                        "subject": m["subject"], "body": m["body"], "status": m["status"]} for m in have],
            "waiting": waiting, "ready_leads": ready}


def tick(conn, cfg, now=None, write_when_paused=False):
    """Queue every email that is due. Returns number queued. The global pause stops this too, except for the
    Start sending button (write_when_paused): writing emails is harmless, the sender still waits for the switch."""
    if db.autopilot_paused(conn) and not write_when_paused:
        log.info("Sequencer: autopilot paused")
        return 0
    now = now or datetime.now(timezone.utc)
    paused = {r["id"] for r in conn.execute("SELECT id FROM campaigns WHERE status!='active'")}   # draft, paused, stopped
    queued = 0

    def settings(lead):
        c = campaigns.for_lead(conn, cfg, lead)
        return (gaps_of(c.get("sequence", {}).get("followup_days")),
                int(c.get("sequence", {}).get("nurture_after_days", 90)))

    for lead in conn.execute("SELECT * FROM leads WHERE status='ready' "
                             "ORDER BY fits IS NULL, fits DESC, score DESC").fetchall():
        if lead["campaign_id"] in paused:
            continue
        if _first_email(conn, cfg, lead, now):
            queued += 1

    for lead in conn.execute("SELECT * FROM leads WHERE status='in_sequence'").fetchall():
        if lead["campaign_id"] in paused:
            continue
        last = _last_seq_message(conn, lead["id"])
        if not last or last["status"] != "sent":
            continue  # waiting to be sent (or waiting for approval)
        gaps, nurture_days = settings(lead)
        sent = parse(last["sent_at"])
        step = last["step"]
        if step in (1, 2, 3):
            if now >= sent + timedelta(days=gaps[0] if step == 1 else gaps[1]):
                queue_step(conn, lead, 2 if step == 1 else 4, cfg, now)
                queued += 1
        elif step == 4 and now >= sent + timedelta(days=7):
            db.update_lead(conn, lead["id"], next_action_at=iso(sent + timedelta(days=nurture_days)))
            db.set_status(conn, lead["id"], "nurture", "no reply after the follow-ups")
        elif step == 5 and now >= sent + timedelta(days=14):
            db.update_lead(conn, lead["id"], lost_reason="no_reply")
            db.set_status(conn, lead["id"], "lost", "no reply after nurture check-in")

    for lead in conn.execute("SELECT * FROM leads WHERE status='nurture' AND next_action_at IS NOT NULL").fetchall():
        if lead["campaign_id"] in paused:
            continue
        if now >= parse(lead["next_action_at"]) and not db.is_suppressed(conn, lead["email"], db.account_of(conn, lead)) \
                and not held_for_everyone(conn, cfg, lead):
            queue_step(conn, lead, 5, cfg, now)
            queued += 1

    log.info("Sequencer: queued %d emails", queued)
    return queued
