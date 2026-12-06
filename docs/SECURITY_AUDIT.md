# Security audit, 6 December 2026

Scope: the code in this repository (Flask API, public pages, cron jobs, nginx configs, deploy scripts) after
customer accounts, sign-up and billing were added. Each finding below is fixed in code and covered by a test
unless it says otherwise.

## Fixed

| # | Severity | Finding | Fix | Test |
|---|---|---|---|---|
| 1 | High | Any customer could "erase" an email address everywhere: it wiped that person from every other account (including the owner's paid clients and their Mailchimp/Brevo lists) and blocked the address for everyone for good. | A customer's data request now deletes the person from its own account only and suppresses the address there (`master.erase_in_account`). Erasing everywhere stays with the owner (`master.erase`, CLI `forget`). | `test_isolation.py::test_customer_erase_stays_inside_its_own_account` |
| 2 | High (broken payments) | `/webhooks/saas/<provider>` was missing from the form-token exemptions, so Stripe and Razorpay calls for AdxLead plans were refused with 400 and plans never activated. | Added `saas_webhook` to `PUBLIC_ENDPOINTS`; the provider's signature stays the check. | `test_billing.py::test_saas_webhook_route_is_reachable_without_a_form_token` |
| 3 | Medium | The login lock table was cleared completely when it filled up, so flooding random user names unlocked an account that was being guessed. | When full, the entries with the fewest failures are dropped first; a name or IP under attack is kept. | `test_hardening.py::test_flooding_random_names_does_not_unlock_a_guessed_account` |
| 4 | Medium | Customer login answered faster for unknown emails, which told an attacker which emails have accounts. | Unknown emails still check a password hash, so both answers take as long. | covered by `test_signup.py` login tests |
| 5 | Medium | Backups copied only the owner's database; customer account databases had no backup. | `db.backup` also copies every `data/accounts/<id>.db` into `data/backups/accounts/<id>/`, same retention; `update.sh` sets file modes 4 levels deep. | `test_master.py::test_backup_copies_without_migrating` |
| 6 | Medium | Sign-up name and company were placed in the verification email, so a spammer could make our email carry their link to someone else's inbox. | Links and email addresses are refused in the name; links in the company name. | `test_signup.py::test_signup_refuses_bad_input` |
| 7 | Low | `/auth/me` told signed-out visitors whether the owner's first password was still unchanged, and the login page showed the path of that file. | Only answered for signed-in sessions; the hint is removed from the login page. | manual |
| 8 | Low | The secure-cookie flag depended on the link domain setting only. | Secure whenever `APP_URL`, `DASHBOARD_URL` or `PUBLIC_BASE_URL` is HTTPS. | manual |
| 9 | Low | Audit and proposal links used 72 and 80 random bits. | New links use 128 bits (old links keep working). | existing tests |
| 10 | Low | nginx rate-limited only the login endpoint, not sign-up, verify, resend, forgot and reset. | All of them share the strict login zone. | config |
| 11 | Low | `.gitignore` did not cover keys, database files or other env files. | Added `*.pem`, `*.key`, `.master_key`, `*.db*`, `.env.*`. | n/a |

## Added after the audit: upload vault

Every uploaded file (leads CSV, price list) now waits in a quarantine folder and is checked before anything is
read into the database: allowed types per upload, real content by magic bytes, no macros or embedded objects in
Excel, zip-bomb limits, the EICAR test signature, and ClamAV when installed (`deploy/install-clamav.sh`). Refused
files are deleted, their hash is remembered, and harmful ones alert the owner (`salesagent/vault.py`,
`tests/test_vault.py`).

## Added 6 December 2026: owner two-step sign-in, offsite backups, separate platform mailbox

The owner can require an authenticator-app code at sign-in (`twofa.py`), nightly backups also go encrypted to an
S3-compatible bucket (`offsite.py`), and AdxLead's own emails go from a separate platform mailbox (`platform_mail.py`).

## Added 6 December 2026: incoming email safety

Replies from leads and emails to the support inbox can carry malware or phishing links. `mailsafety.py` reads only
their text (HTML turned into plain text and shown as plain text, so nothing runs and links aren't clickable).
Attachments are never saved, opened, forwarded or offered for download: they are listed and checked in memory
(programs and scripts, double extensions like invoice.pdf.exe, Office macros, password-protected or disguised
archives, EICAR, ClamAV when installed). Phishing-looking links (raw IP, punycode, shorteners, user@host) are listed.
Such an email never gets an automatic answer; the person sees a warning, and a virus alerts the owner. Emails over
15 MB are only partly downloaded and their attachments count as unchecked. What AdxLead can't do: protect the
mailbox itself - the same email still sits in Gmail or Hostinger, whose own scanners apply there.

## Checked and fine

- No real keys in the repository or its history (only placeholders such as `sk_live_...`).
- Static files are served only from `frontend/out`, with a path check; nginx also refuses dot-files and `.db/.env/.pem/.key/.bak`.
- No source maps in the production build. nginx hides its version (`server_tokens off`).
- Every API write needs the `X-CSRF-Token` header; the login only accepts JSON.
- Every SQL statement with dynamic column names takes them from a fixed list (`EDITABLE`, mailbox fields, CSV alias map).
- No `|safe` in templates; the two raw scripts in the frontend are a fixed GTM snippet and JSON-LD with `<` escaped.
- Per-account databases: lists, ids, settings, jobs, public links, unsubscribe links and cron runs are isolated (`tests/test_isolation.py`).
- Webhooks: HMAC-checked, 5-minute replay window for Stripe, each event handled once, amount must match the plan.
- Password reset and change sign out every other session (`users.token_version`); tokens are single use, 256-bit, only hashed.
- gunicorn listens on 127.0.0.1 only, so the client IP from nginx can't be spoofed.

## Still open (owner's decision)

- Two-step sign-in for customers (the owner has it since 6 Dec 2026, `twofa.py`).
- A `/.well-known/security.txt` with a contact address, once the company email in `legal.json` is real.
- After deploying, install the new `deploy/nginx.conf` (it is not copied automatically) and run `sudo nginx -t`.
- Sign-up still says when an email or company domain already has an account (rate-limited to 3 per hour per IP);
  hiding it would need a "check your email" flow for every sign-up.
