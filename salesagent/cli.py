"""Command line: python -m salesagent <command>"""
import argparse
import csv
import fcntl
import json
import logging
import sys
from pathlib import Path
from contextlib import contextmanager

from . import campaigns, mailboxes, auditor, closer, db, deals, hunter, mailer, qualifier, report, sequencer, settings_store
from .config import ROOT, load_config

log = logging.getLogger(__name__)
SOURCES = ["maps", "job_boards", "hiring", "funding", "agency_reviews"]


@contextmanager
def lock(name):
    """Stops two cron runs from sending the same emails at once."""
    path = ROOT / "data" / f".{name}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            logging.info("%s already running, skipping", name)
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def find_and_prepare(conn, cfg, sources=None):
    """Agents 1-3: Hunter -> Auditor -> Qualifier."""
    db.set_setting(conn, "last_run:find", db.now())     # shown in the admin panel
    found = hunter.run(conn, cfg, only=sources)
    limit = max(300, found + 100)          # campaigns with a daily goal can bring in hundreds a day
    return {"new_leads": found, "audited": auditor.run(conn, cfg, limit=limit), "ready": qualifier.run(conn, cfg, limit=limit)}


def work(conn, cfg, send=True):
    """Agents 4-7: Closer (inbox) -> Deals -> Sequencer -> Sender. Safe to run every 15 minutes."""
    db.set_setting(conn, "last_run:work", db.now())     # shown in the admin panel
    out = {"inbox": closer.run(conn, cfg)}
    try:   # deliverability: DNS once a day, bounce rate every run (pauses a mailbox before it hurts the domain)
        mailboxes.check_stale(conn)
        out["mailboxes_paused"] = len(mailboxes.auto_pause(conn, cfg))
    except Exception as exc:
        log.warning("Mailbox checks failed: %s", exc)
    out["paid"], out["proposal_followups"] = deals.tick(conn, cfg)
    try:   # busy times from the user's own calendar, at most every 15 minutes (bookcal.py)
        from . import bookcal
        bookcal.refresh_busy(conn)
    except Exception as exc:
        log.warning("Calendar refresh failed: %s", exc)
    try:   # call reminders: the lead 24 hours before, the user 1 hour before (booking.py)
        from . import booking
        out["call_reminders"] = booking.tick(conn, cfg)
    except Exception as exc:
        log.warning("Booking reminders failed: %s", exc)
    try:   # Calendly meetings of campaigns that use Calendly as their calendar: brief, reminder, no-show (calendly.py)
        from . import calendly
        out["calendly"] = calendly.sync(conn, cfg)
    except Exception as exc:
        log.warning("Calendly sync failed: %s", exc)
    try:   # the user's own CRM: send queued changes, stop leads they closed there (crm.py)
        from . import crm
        out["crm"] = crm.tick(conn)
    except Exception as exc:
        log.warning("CRM sync failed: %s", exc)
    try:   # AdxLead Bulk: consented contacts from the user's CRM, once a day when switched on (crm_list.py)
        from . import crm_list
        out["crm_contacts"] = crm_list.daily(conn)
    except Exception as exc:
        log.warning("CRM contacts sync failed: %s", exc)
    try:   # new clients to the user's Mailchimp / Brevo list, when turned on
        from . import bulk
        out["bulk_added"] = bulk.sync_clients(conn)
    except Exception as exc:
        log.warning("Bulk email sync failed: %s", exc)
    try:   # weekly summary for the account owner: what happened, what works, who to target (insights.py)
        from . import insights
        out["weekly_report"] = insights.send_weekly(conn, cfg)
    except Exception as exc:
        log.warning("Weekly report failed: %s", exc)
    try:   # each campaign's "Never email these" (leadrules.py)
        from . import leadrules
        out["rejected"] = leadrules.sweep(conn, cfg)
    except Exception as exc:
        log.warning("Lead rules sweep failed: %s", exc)
    out["queued"] = sequencer.tick(conn, cfg)
    if send:
        out["sent"] = mailer.send_due(conn, cfg)
    return out


def fast_inbound(conn, cfg):
    """From `send` (every 3 minutes): people who contacted the user first get answered fast - inbound mailboxes,
    Google Sheet rows, HubSpot form submissions (inbound.py)."""
    out = {}
    for name, step in (("inbound_mail", lambda: closer.run(conn, cfg, only_inbound=True)),
                       ("sheet_rows", lambda: __import__("salesagent.sheets", fromlist=["poll"]).poll(conn, cfg)),
                       ("hubspot_forms", lambda: __import__("salesagent.crm", fromlist=["pull_forms"]).pull_forms(conn, cfg))):
        try:
            out[name] = step()
        except Exception as exc:
            log.warning("Fast inbound (%s) failed: %s", name, exc)
    return out


def newsletter_pass(conn, cfg):
    """AdxLead Bulk: queued newsletter emails through Amazon SES (never breaks the rest of `send`)."""
    try:
        from . import subscribe
        subscribe.send_confirmations(conn, cfg)     # website sign-ups: the confirm-your-email message
    except Exception as exc:
        log.warning("Newsletter confirmations failed: %s", exc)
    try:
        from . import newsletter
        return newsletter.tick(conn, cfg)
    except Exception as exc:
        log.warning("Newsletter sending failed: %s", exc)
        return 0


def run_accounts(platform_conn, owner_cfg, fn, load_config=load_config):
    """Run fn(conn, cfg) for the owner and then for each active customer account, each with its own database
    and its own settings. One account failing never stops the others."""
    from .config import account_env
    results = {}
    for acct in db.accounts_to_run(platform_conn):
        try:
            if acct == 1:
                results["owner"] = fn(platform_conn, owner_cfg)
                if fn is work:                      # AdxLead's own support inbox (support@), platform only
                    try:                            # Telegram: connect users who pressed Start in the bot
                        from . import telegram
                        if telegram.configured():
                            results["telegram_linked"] = len(telegram.poll(platform_conn))
                    except Exception as exc:
                        log.warning("Telegram check failed: %s", exc)
                    try:
                        from . import support
                        results["support"] = support.run(platform_conn)
                    except Exception as exc:
                        log.warning("support inbox failed: %s", exc)
                        results["support"] = f"failed: {exc}"
                continue
            tc = db.connect_tenant(acct, db.platform_file(platform_conn))
            try:
                with account_env(settings_store.account_values(tc)):
                    tcfg = settings_store.config_for(tc, load_config)
                    campaigns.ensure_default(tc, tcfg)
                    results[f"account {acct}"] = fn(tc, tcfg)
                    if fn is work:
                        from . import abuse
                        reason = abuse.check_account(platform_conn, acct, tc)
                        if reason:
                            results[f"account {acct} paused"] = reason
            finally:
                tc.close()
        except Exception as exc:
            log.exception("account %s failed", acct)
            results[f"account {acct}"] = f"failed: {exc}"
    return results


def stats(conn):
    counts = report.pipeline_counts(conn)
    counts["escalated_replies"] = conn.execute("SELECT COUNT(*) FROM messages WHERE status='escalated'").fetchone()[0]
    counts["scheduled_emails"] = conn.execute("SELECT COUNT(*) FROM messages WHERE status='approved'").fetchone()[0]
    return counts


def export(conn, path):
    rows = conn.execute("SELECT id, source, company, contact_name, email, website, phone, city, country, niche, "
                        "signal, status, score, seq_step FROM leads ORDER BY score DESC").fetchall()
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(rows[0].keys() if rows else ["id"])
        from .account_data import _cell
        for r in rows:          # company names come from the web: a spreadsheet must not run them as formulas
            w.writerow([_cell(v) if isinstance(v, str) else v for v in tuple(r)])
    return len(rows)


def main(argv=None):
    p = argparse.ArgumentParser(prog="salesagent", description="Cloudesk Work Sales Agent")
    p.add_argument("--config")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("hunt", help="Agent 1: find new leads")
    h.add_argument("--source", action="append", choices=SOURCES)
    h.add_argument("--campaign", type=int, help="only this campaign id")
    a = sub.add_parser("audit", help="Agent 2: audit websites (or one domain)")
    a.add_argument("domain", nargs="?")
    sub.add_parser("qualify", help="Agent 3: qualify audited leads")
    sub.add_parser("sequence", help="Agent 4/5: queue due emails")
    sub.add_parser("send", help="Send due emails now")
    sub.add_parser("inbox", help="Agent 6: read replies, bounces, bookings")
    sub.add_parser("deals", help="Agent 7: check payments, proposal follow-ups")
    f = sub.add_parser("find", help="Hunter + Auditor + Qualifier")
    f.add_argument("--source", action="append", choices=SOURCES)
    sub.add_parser("work", help="Inbox + deals + sequence + send (run every 15 min)")
    sub.add_parser("worker", help="Run queued long jobs (Find leads) in this process (systemd salesagent-worker)")
    pr = sub.add_parser("propose", help="Create a proposal for a lead")
    pr.add_argument("lead_id", type=int)
    pr.add_argument("--role", action="append", required=True, help="role-slug[:seats], e.g. full-stack-developer:2")
    pr.add_argument("--package", choices=["starter", "growth", "dedicated"])
    pr.add_argument("--billing", choices=["weekly", "monthly"])
    pr.add_argument("--notes", default="")
    pr.add_argument("--partner-code", action="store_true")
    pr.add_argument("--extra-discount", type=float, default=0)
    pr.add_argument("--send", action="store_true", help="send immediately")
    sub.add_parser("report", help="Email the daily report")
    lc = sub.add_parser("launch-check", help="Is the platform ready for paying customers? (prints ok/missing, never values)")
    lc.add_argument("--keys", action="store_true", help="Which keys are saved where (names only)")
    sub.add_parser("stats", help="Pipeline counts")
    sub.add_parser("pause", help="Pause all automatic sending")
    sub.add_parser("resume", help="Resume automatic sending")
    e = sub.add_parser("export", help="Export leads to CSV")
    e.add_argument("path", nargs="?", default="data/leads.csv")
    fg = sub.add_parser("forget", help="Delete everything about one email address (right to erasure)")
    fg.add_argument("email")
    b = sub.add_parser("backup", help="Copy the database to data/backups (safe while running)")
    b.add_argument("--tag", default="daily")
    b.add_argument("--keep", type=int, default=14)
    b.add_argument("--no-offsite", action="store_true", help="Only the local copy, even when a bucket is set")
    ro = sub.add_parser("restore-offsite", help="Download and decrypt one day's offsite backup into a folder")
    ro.add_argument("--date", required=True, help="YYYY-MM-DD")
    ro.add_argument("--to", required=True, help="An empty folder; the live database is never touched")
    args = p.parse_args(argv)
    if args.cmd == "backup":          # before db.connect(): never runs migrations
        copies = []
        dest = db.backup(tag=args.tag, keep=args.keep, copies=copies)
        print(f"Backup: {dest}" if dest else "No database yet - nothing to back up.")
        if dest and not args.no_offsite:
            from . import offsite
            try:
                n = offsite.upload(db.db_path(), dest, copies)
                if n is not None:
                    offsite.record(db.db_path(), f"ok {n} files")
                    print(f"Offsite: {n} encrypted files uploaded")
            except Exception as exc:
                offsite.record(db.db_path(), f"failed: {exc}")
                print(f"Offsite backup FAILED: {exc}")
                return 1
        return 0
    if args.cmd == "restore-offsite":
        import re
        from . import offsite
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
            print("Use --date YYYY-MM-DD")
            return 2
        to = Path(args.to)
        if to.exists() and any(to.iterdir()):
            print("Choose an empty folder: the restore never overwrites files.")
            return 2
        files = offsite.restore(db.db_path(), args.date, to)
        print("\n".join(str(f) for f in files) or "Nothing found for that day.")
        return 0

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    if args.cmd == "worker":
        from . import worker
        worker.run_forever(args.config)
        return 0
    conn = db.connect()
    settings_store.migrate_plaintext(conn)
    settings_store.apply_env(conn)
    if args.cmd == "launch-check":
        from . import launch_check
        return launch_check.keys_report(conn) if args.keys else launch_check.report(conn)
    cfg = settings_store.apply_config(conn, load_config(args.config))
    campaigns.ensure_default(conn, cfg)
    mailboxes.ensure_main(conn)
    out = None
    if args.cmd in ("find", "work"):          # every account: the owner, then each active customer account
        with lock("find" if args.cmd == "find" else "send") as ok:
            if not ok:
                out = "already running"
            else:
                out = run_accounts(conn, cfg, (lambda c, f: find_and_prepare(c, f, args.source)) if args.cmd == "find" else work,
                                   load_config=lambda: load_config(args.config))
        print(json.dumps(out, indent=2, default=str) if not isinstance(out, str) else out)
        return 0
    if args.cmd == "hunt":
        out = {"new_leads": hunter.run(conn, cfg, only=args.source, campaign_id=args.campaign)}
    elif args.cmd == "audit":
        if args.domain:
            from . import net
            dom = net.domain_of(args.domain)
            lead = conn.execute("SELECT * FROM leads WHERE domain=?", (dom,)).fetchone()
            if not lead:
                lid = db.add_lead(conn, source="manual", company=dom, website=net.normalize_url(args.domain), domain=dom)
                lead = db.get_lead(conn, lid)
            auditor.audit_lead(conn, lead, cfg)
            out = {"lead_id": lead["id"], "audit": db.latest_audit(conn, lead["id"])}
        else:
            out = {"audited": auditor.run(conn, cfg, limit=300)}
    elif args.cmd == "qualify":
        out = {"ready": qualifier.run(conn, cfg)}
    elif args.cmd == "sequence":
        out = {"queued": sequencer.tick(conn, cfg)}
    elif args.cmd == "send":          # cron every 3 minutes: paced cold emails and queued replies, every account
        with lock("send") as ok:
            out = run_accounts(conn, cfg, lambda c, f: {**fast_inbound(c, f), "sent": mailer.send_due(c, f),
                                                        "newsletter": newsletter_pass(c, f)},
                               load_config=lambda: load_config(args.config)) if ok else "already running"
    elif args.cmd == "inbox":
        out = {"processed": closer.run(conn, cfg)}
    elif args.cmd == "deals":
        paid, fu = deals.tick(conn, cfg)
        out = {"paid": paid, "followups": fu}
    elif args.cmd == "find":
        with lock("find") as ok:
            out = find_and_prepare(conn, cfg, args.source) if ok else "already running"
    elif args.cmd == "work":
        with lock("send") as ok:
            out = work(conn, cfg) if ok else "already running"
    elif args.cmd == "propose":
        roles = []
        for r in args.role:
            slug, _, seats = r.partition(":")
            roles.append({"role": slug, "seats": int(seats or 1)})
        did = deals.create_proposal(conn, args.lead_id, roles, cfg, args.package, args.billing, args.notes,
                                    args.partner_code, args.extra_discount)
        if args.send:
            deals.send_proposal(conn, did, cfg)
        d = deals.get_deal(conn, did)
        out = {"deal_id": did, "proposal": deals.proposal_url(d, campaigns.for_lead(conn, cfg, db.get_lead(conn, d["lead_id"]))), "first_payment": d["quote"]["first_payment"],
               "discounts": d["quote"]["discounts"], "sent": args.send}
    elif args.cmd == "report":
        print(report.build(conn))
        report.send(conn, cfg)
    elif args.cmd == "stats":
        out = stats(conn)
    elif args.cmd == "pause":
        db.set_setting(conn, "autopilot_paused", "1")
        out = "Autopilot paused - nothing will be sent until you run 'resume'."
    elif args.cmd == "resume":
        db.set_setting(conn, "autopilot_paused", "0")
        out = "Autopilot resumed."
    elif args.cmd == "forget":
        from . import master
        out = f"Deleted this person's data from {master.erase(conn, args.email)} lead(s) and the master database."
    elif args.cmd == "export":
        out = f"Exported {export(conn, args.path)} leads to {args.path}"
    if out is not None:
        print(json.dumps(out, indent=2, default=str) if not isinstance(out, str) else out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
