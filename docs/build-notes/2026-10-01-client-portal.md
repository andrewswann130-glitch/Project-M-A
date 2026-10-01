# Client portal (Oct 1, 2026, branch `client-portal`)

**What it is:** a client-facing side for the data room. Business owners sign in, see what we need,
send documents, answer our questions, fill in a short questionnaire, propose personal expenses
(add-backs), and read the reports we choose to release. They never see our workspace. Built on the
`client-portal` branch; `main` (and the hosted demo) were not touched.

## The role model

| Role | Who | Can use |
|---|---|---|
| `staff` | the Tieout team | everything: every room, every page, the portal pages below |
| `owner` | one business owner | only `/portal`, and only for **their own** room (`users.client_id`) |
| public | anyone | landing page, request form, sign-in, invitation links, health check, icon |

- **Every route declares its audience** with `@access("public" | "staff" | "owner")`
  (`tools/intake/auth.py`). A request hook checks it before the view runs. A route with no
  declaration is refused (**default deny**), so a forgotten decorator fails closed. 72 routes today:
  10 public, 45 staff, 17 owner.
- **The owner's room never comes from the URL.** Portal routes take the room from the signed-in
  owner. File, question and report ids from another room return 404.
- **Room ids in URLs are UUIDs** (`/demo/c/1dfcd448…`), via a URL converter; views still get the
  numeric id internally.
- **Accounts:** staff are created with `flask create-staff` (no public sign-up). Owners join through
  a one-time invitation link that staff create on the room's Client page: valid 7 days, and only a
  SHA-256 of the token is stored. An invitation for an email that already has an account is refused,
  so an invite can't take over a login.
- **Passwords** are hashed with scrypt (Werkzeug), at least 10 characters.
- **Sessions:** Flask-Login, session protection "strong" (a session is dropped if the browser changes),
  new session id at sign-in, HttpOnly + SameSite=Lax cookies, Secure on the hosted site.
- **CSRF:** every POST needs the session's token. It's added to every POST form automatically
  (`auth.inject_csrf`), so no template can forget it; JSON calls send it in a header.
- **Login rate limit:** 5 failures per email or 20 per IP address per 15 minutes, then 429.
- **No static files at all** (`Flask(static_folder=None)`). Originals are only readable through the
  auth-checked download routes, which log every download.
- **Staff "View as client"** shows the owner's portal exactly as they see it, read-only (any POST is
  refused while viewing as the client).

## What owners see (`/portal`)

Home (progress bar, what we need next, questions waiting, a four-step "how this works", recent
activity, our contact), Documents (the checklist in our folders 2.1-2.8 with statuses Requested ->
Uploaded -> Received -> Needs replacement -> Accepted, and the reason we wrote when we need a new
copy), Send documents (drag-and-drop or phone picker; each file tagged with its item and year,
pre-filled from the file name), Questions (only requests staff sent, only client-visible messages),
About your business (six questions, saved automatically as they type), Personal expenses (propose an
add-back with amount, year, explanation and receipt; shows "Submitted, under review" until we release
results), Reports (only what we released, with the date).

**Separate templates and serializers.** Owner pages live in `templates/portal/` and never extend the
staff templates. They are built only from `portal.owner_*` functions that pick named, owner-safe fields,
and they never call `analysis.run()`, so tie-outs, issues, valuation and SDE can't leak by accident.

## What stays staff-only (enforced, and tested)

Sections 3, 5, 6 and 9 workpapers; add-back decisions and SDE (until results are released, and even
then only Accepted / Not included, never our reasoning); unreleased buyer summary drafts; internal
notes on checklist items and messages; redaction details; time & economics; the test scorecard;
other clients' rooms; every staff page.

## Staff additions

- **Client portal** page per room: new uploads since *you* last looked, questions waiting (with days),
  owner replies waiting for us, owner-proposed add-backs; owner accounts and invitations; the outbox;
  every owner file including withdrawn and replaced ones, with **Purge** (staff only, type PURGE).
- **Owner checklist** page: add, edit, remove items; set status; the reason the owner sees; an internal
  note that never reaches the portal.
- **Releases** page: release the Sell-Ready Report, a buyer summary draft, or expense results. The
  exact file is saved at release; un-release removes it at once.
- **Section 8** requests: "Send to owner" in plain words you write, and a thread under each one. The
  toggle defaults to **Internal note** (amber, "owner can't see this"); replies to the owner are blue.
- **Notifications** (new upload, new question, report released, invitation) go to an `outbox` table,
  shown on the Client page. No email is sent yet; `notify.py` has a slot for a real provider.
- **Activity log** gains logins, failed logins, invitations, downloads, releases, purges, view-as.

## Uploads

PDF, JPG/PNG/HEIC, XLSX/XLS/CSV, DOCX/DOC, checked by the file's first bytes (a renamed .exe is refused);
25 MB per file; duplicates caught by SHA-256; replacing keeps every earlier version; owners can withdraw
(soft delete), only staff purge. Each upload still runs the redact -> auto-file pipeline, so the room's
analysis sees only redacted text. The NDA gate holds: a real room refuses owner uploads, with a plain
explanation, until staff record the NDA date. On the public demo a practice room accepts at most 60 files.

**This changes a promise.** Before, original files were never kept. Owners now need to see what they
sent, so **originals uploaded through the portal are kept** on the server's disk, unencrypted, readable
only through the signed-in download routes. Files staff upload in the data room are still not kept. The
landing page, the data room's footer and the viewer were reworded to say this accurately.

## Demo data

The SYNTHETIC Hollins Creek room has a demo owner and a demo staff login (credentials in the README,
never on a page). Its checklist is partly done: 5 accepted, 2 received, one **needs replacement** (the two
"FINAL" 2024 P&Ls), 4 still requested; **two questions** waiting for the owner (2025 return, lease); one
**owner-proposed add-back** (family trip on the company Amex, $6,400); two questionnaire answers. Every
page shows "Demo: synthetic company and data."

## What broke, and the fixes

1. **Login rate limit locked out a whole office.** The first version counted failures per IP and per
   email with the same limit of 5. One person mistyping five times behind a shared office connection
   would have blocked everyone there. Caught when the cookie test couldn't sign staff in after testing
   the limit. Now 5 per email, 20 per IP. Test 7a/7d cover it.
2. **Replaced files listed in a random order.** Four uploads in the same second sorted unpredictably,
   so "newest first" wasn't. Ties now break by insertion order.
3. **The leak scan flagged room UUIDs** (hex ids contain digit runs that look like account numbers).
   The scan skips the `uid` column, as it already skipped file fingerprints.
4. **Wording that was no longer true** ("original files are not kept") on the landing page, room footer,
   rooms list and viewer. Corrected.
5. The old data-room tests posted forms without signing in or tokens and used `/demo/c/1`; they now sign
   in as a test staff account and use room UUIDs (CSRF is off for those older tests only; test_portal 8
   tests it on).

## Tests

`tools/tests/test_portal.py`, 46 checks: the **permission matrix** walks every registered route for
anonymous / owner of room A / owner of room B / staff (and fails if any route lacks a declaration); the
**leak test** seeds unique `LEAK-MARK` strings into internal notes, internal messages, issue notes,
add-back reasons and time notes, then checks every owner page and JSON response for those, every issue
title, valuation and SDE figure, and redaction details; **releases**; **uploads** (types, size,
duplicates, versions, withdraw, purge, NDA gate, cross-room download, no static serving); **invites**
(hash only, weak password, one-time, expiry, no takeover, no sign-up route); **rate limit, cookie flags,
sign-out, CSRF, view-as**, and the `create-staff` command. Full suite: 79 pass, 3 Pruitt tests skip.

## Known gaps: must be done before any real owner uses this

1. **Encryption at rest.** Originals sit unencrypted on the server disk and in backups. Use an encrypted
   volume or object store (e.g. S3 with SSE-KMS) and encrypt the database.
2. **Real email.** Nothing is emailed yet; invitations have to be copied from the Client page. Plug a
   provider into `notify.py` (SPF/DKIM, a sending domain we own).
3. **MFA** for staff at least (TOTP), and ideally for owners.
4. **Virus / malware scanning** of uploads (ClamAV or a provider's scanner) before anyone opens them.
5. **Retention and deletion policy.** Decide how long originals, redacted text and logs are kept after an
   engagement, write it into the engagement letter, and automate the purge.
6. **Persistent storage on the host.** Render's free disk is wiped on every restart: fine for the
   synthetic demo, wrong for real files. A paid disk or object storage is required.
7. **Rate limiting is in memory**, per process. Fine for one gunicorn worker; use a shared store if we scale.
8. **Password reset** is "ask Tieout for a new invitation" for now.
9. **Legal review** of the NDA and engagement letter, and of the landing page's "2% of the sale price"
   (Sept 24 brief: a fee tied to a closed sale is broker activity; may need a licensed partner).
