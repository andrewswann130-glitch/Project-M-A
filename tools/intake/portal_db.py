"""Data for the client portal: accounts, invites, the owner's checklist, uploaded originals,
message threads, the business questionnaire, released deliverables and the email outbox.

Lives in the same intake/intake.db as everything else (one home per record type,
docs/records-architecture.md). store.connect() calls migrate() so old databases upgrade in place.

What owners can see is decided in portal.py, never here: these functions return full rows,
and portal.py turns them into owner-safe dicts (separate serializers, by design).
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

PORTAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('staff', 'owner', 'pending')),  -- pending: registered, no access to anything yet
    client_id     INTEGER REFERENCES clients(id),      -- owners only: the one room they belong to
    password_hash TEXT NOT NULL,
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL,
    last_login    TEXT,
    email_verified_at   TEXT,
    session_version     INTEGER NOT NULL DEFAULT 0,    -- part of the session; raising it ends every session at once
    password_changed_at TEXT,
    acknowledged_at     TEXT,                          -- when they accepted the registration acknowledgments
    disabled_at         TEXT,
    disabled_by         TEXT,
    approved_at         TEXT,
    approved_by         TEXT,
    mfa_secret_sealed   TEXT,                          -- encrypted (notify.box); never a plain secret
    mfa_pending_sealed  TEXT,                          -- during enrollment, before the first code proves it
    mfa_enabled_at      TEXT,
    mfa_last_step       INTEGER,                       -- the last code's time step: a code can't be replayed
    notify_questions    INTEGER NOT NULL DEFAULT 1,
    notify_reports      INTEGER NOT NULL DEFAULT 1,
    notify_staff        INTEGER NOT NULL DEFAULT 1,
    CHECK ((role = 'owner') = (client_id IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS invites (
    id          INTEGER PRIMARY KEY,
    token_hash  TEXT NOT NULL UNIQUE,                  -- sha256 of the token; the token itself is never stored
    client_id   INTEGER NOT NULL REFERENCES clients(id),
    email       TEXT NOT NULL,
    name        TEXT NOT NULL,
    created_by  TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    used_at     TEXT,
    revoked_at  TEXT
);

CREATE TABLE IF NOT EXISTS checklist_items (
    id            INTEGER PRIMARY KEY,
    client_id     INTEGER NOT NULL REFERENCES clients(id),
    folder        TEXT NOT NULL,                       -- 2.1 .. 2.8, same folders as the data room
    label         TEXT NOT NULL,
    help          TEXT,                                -- owner-facing instructions
    status        TEXT NOT NULL DEFAULT 'requested'
                  CHECK (status IN ('requested', 'uploaded', 'received', 'needs_replacement', 'accepted')),
    client_reason TEXT,                                -- shown to the owner when status = needs_replacement
    internal_note TEXT,                                -- staff only, never rendered on the portal
    sort          INTEGER NOT NULL DEFAULT 0,
    updated_by    TEXT,
    updated_at    TEXT
);

CREATE TABLE IF NOT EXISTS owner_files (
    id            TEXT PRIMARY KEY,                    -- uuid: unguessable, used in download URLs
    client_id     INTEGER NOT NULL REFERENCES clients(id),
    item_id       INTEGER REFERENCES checklist_items(id),
    year          INTEGER,
    original_name TEXT NOT NULL,
    stored_path   TEXT,                                -- NULL once purged
    sha256        TEXT NOT NULL,
    bytes         INTEGER NOT NULL,
    mime          TEXT NOT NULL,
    version       INTEGER NOT NULL DEFAULT 1,
    replaces_id   TEXT REFERENCES owner_files(id),
    document_id   INTEGER REFERENCES documents(id),    -- the redacted copy the pipeline made
    uploaded_by   TEXT NOT NULL,
    uploaded_at   TEXT NOT NULL,
    superseded_at TEXT,
    withdrawn_at  TEXT,
    purged_at     TEXT,
    purged_by     TEXT
);

CREATE TABLE IF NOT EXISTS messages (
    id           INTEGER PRIMARY KEY,
    client_id    INTEGER NOT NULL REFERENCES clients(id),
    request_id   INTEGER REFERENCES requests(id),
    author       TEXT NOT NULL,
    author_role  TEXT NOT NULL CHECK (author_role IN ('staff', 'owner')),
    body         TEXT NOT NULL,
    visibility   TEXT NOT NULL CHECK (visibility IN ('internal', 'client')),
    file_id      TEXT REFERENCES owner_files(id),
    created_at   TEXT NOT NULL,
    CHECK (author_role = 'staff' OR visibility = 'client')
);

CREATE TABLE IF NOT EXISTS questionnaire (
    client_id  INTEGER NOT NULL REFERENCES clients(id),
    field      TEXT NOT NULL,
    value      TEXT,
    updated_by TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (client_id, field)
);

CREATE TABLE IF NOT EXISTS releases (
    id            INTEGER PRIMARY KEY,
    client_id     INTEGER NOT NULL REFERENCES clients(id),
    kind          TEXT NOT NULL,                       -- sell_ready_report | buyer_summary | addback_results
    version       INTEGER NOT NULL,
    title         TEXT NOT NULL,
    stored_path   TEXT,                                -- the exact file released (NULL for addback_results)
    released_by   TEXT NOT NULL,
    released_at   TEXT NOT NULL,
    unreleased_at TEXT,
    unreleased_by TEXT
);

CREATE TABLE IF NOT EXISTS outbox (
    id         INTEGER PRIMARY KEY,
    client_id  INTEGER REFERENCES clients(id),
    to_email   TEXT NOT NULL,
    subject    TEXT NOT NULL,
    body       TEXT NOT NULL,
    kind       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    provider   TEXT NOT NULL,
    sent_at    TEXT,                                   -- when the provider accepted it; not delivery
    status     TEXT NOT NULL DEFAULT 'queued',         -- notify.py lists the states
    attempts   INTEGER NOT NULL DEFAULT 0,
    next_attempt_at   TEXT,
    claimed_at        TEXT,
    accepted_at       TEXT,
    delivered_at      TEXT,
    failed_at         TEXT,
    last_error        TEXT,
    provider_ref      TEXT,
    dedupe_key        TEXT,                            -- the same event can't queue the same address twice
    action_sealed     TEXT,                            -- an encrypted secure link, erased once accepted
    action_expires_at TEXT
);

CREATE TABLE IF NOT EXISTS staff_seen (
    user_id   INTEGER NOT NULL REFERENCES users(id),
    client_id INTEGER NOT NULL REFERENCES clients(id),
    at        TEXT NOT NULL,
    PRIMARY KEY (user_id, client_id)
);

-- What an owner has typed into a template table (owner_templates.py) and not yet changed since.
-- A draft, not a record: once sent it becomes a document (owner_files + documents) or add-backs
-- (adjustments), and those are the authoritative copies.
CREATE TABLE IF NOT EXISTS template_drafts (
    client_id    INTEGER NOT NULL REFERENCES clients(id),
    kind         TEXT NOT NULL,                        -- owner_templates key, e.g. customer_revenue
    data         TEXT NOT NULL,                        -- JSON {section: [{column: text as typed}]}
    updated_by   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    sent_at      TEXT,
    sent_file_id TEXT REFERENCES owner_files(id),      -- the document the last send made
    PRIMARY KEY (client_id, kind)
);

-- Single-use tokens for verifying an email, resetting a password and changing an email. Only hashes are kept.
CREATE TABLE IF NOT EXISTS account_tokens (
    id          INTEGER PRIMARY KEY,
    token_hash  TEXT NOT NULL UNIQUE,
    purpose     TEXT NOT NULL CHECK (purpose IN ('verify_email', 'reset_password', 'change_email')),
    user_id     INTEGER NOT NULL REFERENCES users(id),
    new_email   TEXT,                                  -- change_email only
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    consumed_at TEXT,
    revoked_at  TEXT
);

CREATE TABLE IF NOT EXISTS recovery_codes (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    code_hash  TEXT NOT NULL,
    created_at TEXT NOT NULL,
    used_at    TEXT
);

-- Throttling that survives a restart. Keys are hashed: no email or IP address is kept here.
CREATE TABLE IF NOT EXISTS rate_events (
    key TEXT NOT NULL,
    at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS message_reads (
    user_id    INTEGER NOT NULL REFERENCES users(id),
    request_id INTEGER NOT NULL REFERENCES requests(id),
    read_at    TEXT NOT NULL,
    PRIMARY KEY (user_id, request_id)
);

CREATE INDEX IF NOT EXISTS idx_rate_key ON rate_events(key, at);
CREATE INDEX IF NOT EXISTS idx_tokens_user ON account_tokens(user_id, purpose);
CREATE INDEX IF NOT EXISTS idx_files_client ON owner_files(client_id);
CREATE INDEX IF NOT EXISTS idx_msgs_req ON messages(request_id);
"""

# Columns added to tables that existed before the portal (ALTER TABLE on old databases).
ADDED_COLUMNS = {
    "clients":   {"uid": "TEXT"},
    "documents": {"withdrawn_at": "TEXT", "owner_file_id": "TEXT"},
    "requests":  {"sent_at": "TEXT", "client_text": "TEXT", "sent_by": "TEXT"},
    # v5: what supports an add-back, why a person accepted it, and whether it repeats another record.
    "adjustments": {"evidence_doc_id": "INTEGER", "evidence_excerpt": "TEXT", "basis": "TEXT", "duplicate_of": "INTEGER"},
    # v6: the mail queue (notify.py), and why a file was replaced and whether it could be read.
    "outbox": {"status": "TEXT", "attempts": "INTEGER NOT NULL DEFAULT 0", "next_attempt_at": "TEXT", "claimed_at": "TEXT",
               "accepted_at": "TEXT", "delivered_at": "TEXT", "failed_at": "TEXT", "last_error": "TEXT", "provider_ref": "TEXT",
               "dedupe_key": "TEXT", "action_sealed": "TEXT", "action_expires_at": "TEXT"},
    "owner_files": {"replace_reason": "TEXT", "processing_error": "TEXT"},
}

# Default checklist for a new room: (folder, label, owner-facing help)
DEFAULT_CHECKLIST = [
    ("2.2", "Business tax returns, last 3 years", "The full federal return your CPA filed (Form 1120-S, 1065 or Schedule C), with all pages."),
    ("2.2", "IRS tax transcripts, last 3 years",
     "A transcript is the IRS's own summary of what you filed. Buyers' lenders check it. Get it free at irs.gov: "
     "search \"Get Transcript\", sign in, choose \"Business\" or ask your CPA to download it. Or file Form 4506-T."),
    ("2.1", "Profit & loss statements and balance sheets, last 3 years", "Year-end reports from QuickBooks or your accountant. PDF or Excel is fine."),
    ("2.1", "Year-to-date financials", "Profit & loss and balance sheet from January 1 to the end of last month."),
    ("2.3", "Bank statements, last 12 to 36 months", "Monthly statements for every business checking and savings account."),
    ("2.5", "Payroll reports", "A payroll summary for each year showing each person's role and pay. Your payroll company can export it."),
    ("2.1", "Debt schedule", "A list of loans, lines of credit and equipment financing: lender, balance, payment and end date."),
    ("2.6", "Lease", "The signed lease for your building or yard, with any amendments."),
    ("2.7", "Key customer and vendor contracts", "Signed agreements with your biggest customers and suppliers."),
    ("2.4", "Customer list with revenue",
     "Revenue by customer for the last full year. We keep this with care and never put customer names in the summary buyers see."),
    ("2.5", "Org chart, or who does what", "A simple list is fine: each person, their job, and who they report to."),
    ("2.7", "Licenses and insurance", "Business and trade licenses, and your current insurance policies."),
]

QUESTIONNAIRE_FIELDS = [
    ("history", "How did the business start, and how has it grown?", "A few sentences is plenty."),
    ("employees", "How many people work in the business, full-time and part-time?", "Include family members who are on payroll."),
    ("owner_role", "What do you do day to day, and about how many hours a week?", "For example: estimates, sales calls, bookkeeping."),
    ("key_customers", "Who are your most important customers?", "Describe them in your own words. We won't share names with buyers."),
    ("why_selling", "Why are you thinking about selling?", "Retirement, health, a new venture: whatever is true."),
    ("timeline", "When would you like to sell?", "For example: within a year, in two to three years, not sure yet."),
]

USERS_TABLE = PORTAL_SCHEMA[PORTAL_SCHEMA.index("CREATE TABLE IF NOT EXISTS users ("):PORTAL_SCHEMA.index("CREATE TABLE IF NOT EXISTS invites")].strip()
_INVITE_LINK = re.compile(r"\S*/invite/\S+")

FILE_ACTIVE = "withdrawn_at IS NULL AND superseded_at IS NULL AND purged_at IS NULL"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rebuild_users(conn):
    """v6: SQLite can't change a CHECK constraint, so an older users table is rebuilt once, keeping every row.
    Everyone already here came through staff or an invitation, so their email counts as verified."""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
    if not row or "'pending'" in row[0]:
        return
    old = [r[1] for r in conn.execute("PRAGMA table_info(users)")]
    conn.commit()
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(USERS_TABLE.replace("CREATE TABLE IF NOT EXISTS users (", "CREATE TABLE users_v6 ("))
        cols = ", ".join(old)
        conn.execute(f"INSERT INTO users_v6 ({cols}, email_verified_at) SELECT {cols}, created_at FROM users")
        conn.execute("DROP TABLE users")
        conn.execute("ALTER TABLE users_v6 RENAME TO users")
        broken = conn.execute("PRAGMA foreign_key_check").fetchall()
        if broken:
            raise RuntimeError(f"users migration would break {len(broken)} references; nothing was changed")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _secure_outbox(conn):
    """v6: older rows were never sent and must stay that way once a provider exists, and their bodies may hold a
    raw invitation link. Scrubbing removes the link, without changing what the invitation itself can do."""
    conn.execute("UPDATE outbox SET status='not_sent' WHERE status IS NULL")
    for rid, body in conn.execute("SELECT id, body FROM outbox WHERE body LIKE '%/invite/%'").fetchall():
        conn.execute("UPDATE outbox SET body=? WHERE id=?", (_INVITE_LINK.sub("[secure link, removed]", body), rid))
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_outbox_dedupe ON outbox(dedupe_key) WHERE dedupe_key IS NOT NULL")


def migrate(conn):
    # The outbox and users may predate this version: add columns before anything indexes them.
    _rebuild_users(conn)
    conn.executescript(PORTAL_SCHEMA)
    for table, cols in ADDED_COLUMNS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for col, typ in cols.items():
            if col not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    for (cid,) in conn.execute("SELECT id FROM clients WHERE uid IS NULL").fetchall():
        conn.execute("UPDATE clients SET uid=? WHERE id=?", (uuid.uuid4().hex, cid))
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_clients_uid ON clients(uid)")
    _secure_outbox(conn)
    conn.commit()


# ---------------------------------------------------------------- users and invites

def user_by_id(conn, uid: int) -> dict | None:
    r = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return dict(r) if r else None


def user_by_email(conn, email: str) -> dict | None:
    r = conn.execute("SELECT * FROM users WHERE email=?", (email.strip(),)).fetchone()
    return dict(r) if r else None


def create_user(conn, email: str, name: str, role: str, password_hash: str, client_id: int | None = None) -> int:
    # Made by staff or the demo seed, so the address counts as checked. Public registration: accounts.create_pending.
    cur = conn.execute("INSERT INTO users (email, name, role, client_id, password_hash, created_at, email_verified_at) VALUES (?,?,?,?,?,?,?)",
                       (email.strip().lower(), name.strip(), role, client_id, password_hash, now(), now()))
    conn.commit()
    return cur.lastrowid


def owners(conn, client_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT id, email, name, active, created_at, last_login FROM users "
                                          "WHERE role='owner' AND client_id=? ORDER BY id", (client_id,))]


def staff_emails(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT email FROM users WHERE role='staff' AND active=1")]


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_invite(conn, client_id: int, email: str, name: str, created_by: str, days: int = 7) -> str:
    """Returns the one-time token. Only its hash is stored, so a database leak can't be replayed."""
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(timespec="seconds")
    conn.execute("INSERT INTO invites (token_hash, client_id, email, name, created_by, created_at, expires_at) "
                 "VALUES (?,?,?,?,?,?,?)", (_token_hash(token), client_id, email.strip().lower(), name.strip(),
                                            created_by, now(), expires))
    conn.commit()
    return token


def invite_by_token(conn, token: str) -> dict | None:
    r = conn.execute("SELECT * FROM invites WHERE token_hash=?", (_token_hash(token or ""),)).fetchone()
    return dict(r) if r else None


def invite_problem(inv: dict | None) -> str | None:
    """None if the invite can be used; otherwise why not, in plain words."""
    if not inv:
        return "This invitation link isn't valid. Ask Tieout to send you a new one."
    if inv["used_at"]:
        return "This invitation has already been used. Sign in with the password you chose, or ask Tieout for a new link."
    if inv["revoked_at"]:
        return "This invitation was cancelled. Ask Tieout to send you a new one."
    if datetime.fromisoformat(inv["expires_at"]) < datetime.now(timezone.utc):
        return "This invitation has expired (links last 7 days). Ask Tieout to send you a new one."
    return None


def use_invite(conn, inv: dict, password_hash: str) -> int:
    """Mark the invite used and create the owner account, in one transaction. The invite's
    email must not already belong to an account: an invite can never take over a login."""
    with conn:
        n = conn.execute("UPDATE invites SET used_at=? WHERE id=? AND used_at IS NULL AND revoked_at IS NULL AND expires_at>?",
                         (now(), inv["id"], now())).rowcount
        if n != 1:
            raise ValueError("invite already used")
        if user_by_email(conn, inv["email"]):
            raise ValueError("an account with this email already exists")
        # The link reached this mailbox, which is what confirming an email proves.
        cur = conn.execute("INSERT INTO users (email, name, role, client_id, password_hash, created_at, email_verified_at, password_changed_at) "
                           "VALUES (?,?,?,?,?,?,?,?)", (inv["email"], inv["name"], "owner", inv["client_id"],
                                                        password_hash, now(), now(), now()))
    return cur.lastrowid


def all_accounts(conn) -> list[dict]:
    """For staff screens. No password hashes, secrets or sealed values."""
    return [dict(r) for r in conn.execute(
        "SELECT u.id, u.email, u.name, u.role, u.client_id, u.active, u.created_at, u.last_login, u.email_verified_at, u.approved_at, u.approved_by, "
        "u.disabled_at, u.disabled_by, u.mfa_enabled_at, c.name AS room_name, c.uid AS room_uid "
        "FROM users u LEFT JOIN clients c ON c.id=u.client_id ORDER BY u.role='pending' DESC, u.created_at DESC")]


def invites(conn, client_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT id, email, name, created_by, created_at, expires_at, used_at, revoked_at "
                                          "FROM invites WHERE client_id=? ORDER BY id DESC", (client_id,))]


def mark_read(conn, user_id: int, request_id: int):
    conn.execute("INSERT OR REPLACE INTO message_reads VALUES (?,?,?)", (user_id, request_id, now()))
    conn.commit()


def unread_requests(conn, user_id: int, client_id: int) -> set[int]:
    """Questions with something from Tieout this person hasn't opened since it arrived."""
    rows = conn.execute("""SELECT r.id FROM requests r
        LEFT JOIN message_reads m ON m.request_id=r.id AND m.user_id=?
        WHERE r.client_id=? AND r.sent_at IS NOT NULL AND (
            m.read_at IS NULL OR m.read_at < r.sent_at
            OR EXISTS (SELECT 1 FROM messages x WHERE x.request_id=r.id AND x.author_role='staff' AND x.visibility='client' AND x.created_at > m.read_at))""",
                        (user_id, client_id))
    return {r[0] for r in rows}


# ---------------------------------------------------------------- checklist

def seed_checklist(conn, client_id: int, who: str):
    if conn.execute("SELECT 1 FROM checklist_items WHERE client_id=?", (client_id,)).fetchone():
        return
    conn.executemany("INSERT INTO checklist_items (client_id, folder, label, help, sort, updated_by, updated_at) "
                     "VALUES (?,?,?,?,?,?,?)",
                     [(client_id, f, label, help_, n, who, now()) for n, (f, label, help_) in enumerate(DEFAULT_CHECKLIST)])
    conn.commit()


def checklist(conn, client_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM checklist_items WHERE client_id=? ORDER BY folder, sort, id",
                                          (client_id,))]


def checklist_item(conn, item_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM checklist_items WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def save_item(conn, client_id: int, who: str, item_id: int | None = None, **f):
    if item_id:
        conn.execute("""UPDATE checklist_items SET folder=COALESCE(?, folder), label=COALESCE(?, label), help=?,
                        status=COALESCE(?, status), client_reason=?, internal_note=?, updated_by=?, updated_at=?
                        WHERE id=? AND client_id=?""",
                     (f.get("folder"), f.get("label"), f.get("help"), f.get("status"), f.get("client_reason"),
                      f.get("internal_note"), who, now(), item_id, client_id))
    else:
        nxt = (conn.execute("SELECT MAX(sort) FROM checklist_items WHERE client_id=?", (client_id,)).fetchone()[0] or 0) + 1
        conn.execute("INSERT INTO checklist_items (client_id, folder, label, help, sort, updated_by, updated_at) "
                     "VALUES (?,?,?,?,?,?,?)", (client_id, f["folder"], f["label"], f.get("help"), nxt, who, now()))
    conn.commit()


def set_item_status(conn, item_id: int, status: str, who: str, client_reason: str | None = None):
    conn.execute("UPDATE checklist_items SET status=?, client_reason=?, updated_by=?, updated_at=? WHERE id=?",
                 (status, client_reason if status == "needs_replacement" else None, who, now(), item_id))
    conn.commit()


def delete_item(conn, client_id: int, item_id: int):
    conn.execute("UPDATE owner_files SET item_id=NULL WHERE item_id=? AND client_id=?", (item_id, client_id))
    conn.execute("DELETE FROM checklist_items WHERE id=? AND client_id=?", (item_id, client_id))
    conn.commit()


# ---------------------------------------------------------------- uploaded originals

def add_file(conn, **f) -> str:
    fid = uuid.uuid4().hex
    conn.execute("""INSERT INTO owner_files (id, client_id, item_id, year, original_name, stored_path, sha256, bytes,
                    mime, version, replaces_id, document_id, uploaded_by, uploaded_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 (fid, f["client_id"], f.get("item_id"), f.get("year"), f["original_name"], f["stored_path"],
                  f["sha256"], f["bytes"], f["mime"], f.get("version", 1), f.get("replaces_id"), f.get("document_id"),
                  f["uploaded_by"], now()))
    conn.commit()
    return fid


def file(conn, fid: str) -> dict | None:
    r = conn.execute("SELECT * FROM owner_files WHERE id=?", (fid,)).fetchone()
    return dict(r) if r else None


def files(conn, client_id: int, include_inactive: bool = False) -> list[dict]:
    where = "client_id=?" + ("" if include_inactive else f" AND {FILE_ACTIVE}")
    return [dict(r) for r in conn.execute(f"SELECT * FROM owner_files WHERE {where} ORDER BY uploaded_at DESC, rowid DESC",
                                          (client_id,))]


def active_duplicate(conn, client_id: int, sha: str) -> dict | None:
    r = conn.execute(f"SELECT * FROM owner_files WHERE client_id=? AND sha256=? AND {FILE_ACTIVE}", (client_id, sha)).fetchone()
    return dict(r) if r else None


def versions(conn, fid: str) -> list[dict]:
    """The file and every earlier version it replaced, newest first."""
    out, cur = [], file(conn, fid)
    while cur:
        out.append(cur)
        cur = file(conn, cur["replaces_id"]) if cur["replaces_id"] else None
    return out


def _withdraw_document(conn, doc_id):
    if doc_id:
        conn.execute("UPDATE documents SET withdrawn_at=? WHERE id=? AND withdrawn_at IS NULL", (now(), doc_id))


def supersede(conn, fid: str):
    f = file(conn, fid)
    conn.execute("UPDATE owner_files SET superseded_at=? WHERE id=?", (now(), fid))
    _withdraw_document(conn, f["document_id"])
    conn.commit()


def withdraw(conn, fid: str):
    f = file(conn, fid)
    conn.execute("UPDATE owner_files SET withdrawn_at=? WHERE id=? AND withdrawn_at IS NULL", (now(), fid))
    _withdraw_document(conn, f["document_id"])
    conn.commit()


def mark_purged(conn, fid: str, who: str):
    f = file(conn, fid)
    conn.execute("UPDATE owner_files SET purged_at=?, purged_by=?, stored_path=NULL, withdrawn_at=COALESCE(withdrawn_at, ?) "
                 "WHERE id=?", (now(), who, now(), fid))
    # A file made from a template: "deleted for good" has to include the rows it was made from.
    conn.execute("UPDATE template_drafts SET data='{}', sent_file_id=NULL, sent_at=NULL WHERE sent_file_id=?", (fid,))
    if f["document_id"]:
        conn.execute("UPDATE documents SET redacted_text='', withdrawn_at=COALESCE(withdrawn_at, ?) WHERE id=?",
                     (now(), f["document_id"]))
    conn.commit()


# ---------------------------------------------------------------- questions (requests) and threads

def send_request(conn, client_id: int, key: str, client_text: str, who: str, source: str = "auto") -> int:
    conn.execute("""INSERT INTO requests (client_id, key, text, source, status, who, at, sent_at, client_text, sent_by)
                    VALUES (?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(client_id, key) DO UPDATE SET status='sent', who=excluded.who, at=excluded.at,
                    sent_at=COALESCE(requests.sent_at, excluded.sent_at), client_text=excluded.client_text,
                    sent_by=excluded.sent_by""",
                 (client_id, key, client_text if source == "manual" else None, source, "sent", who, now(), now(),
                  client_text, who))
    conn.commit()
    return conn.execute("SELECT id FROM requests WHERE client_id=? AND key=?", (client_id, key)).fetchone()[0]


def request_by_id(conn, rid: int) -> dict | None:
    r = conn.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
    return dict(r) if r else None


def sent_requests(conn, client_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM requests WHERE client_id=? AND sent_at IS NOT NULL "
                                          "ORDER BY sent_at", (client_id,))]


def add_message(conn, client_id: int, request_id: int, author: str, role: str, body: str, visibility: str,
                file_id: str | None = None) -> int:
    cur = conn.execute("INSERT INTO messages (client_id, request_id, author, author_role, body, visibility, file_id, "
                       "created_at) VALUES (?,?,?,?,?,?,?,?)",
                       (client_id, request_id, author, role, body.strip(), visibility, file_id, now()))
    conn.commit()
    return cur.lastrowid


def thread(conn, request_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM messages WHERE request_id=? ORDER BY id", (request_id,))]


# ---------------------------------------------------------------- questionnaire

def questionnaire(conn, client_id: int) -> dict[str, dict]:
    return {r["field"]: dict(r) for r in conn.execute("SELECT * FROM questionnaire WHERE client_id=?", (client_id,))}


def save_answer(conn, client_id: int, field: str, value: str, who: str):
    conn.execute("""INSERT INTO questionnaire (client_id, field, value, updated_by, updated_at) VALUES (?,?,?,?,?)
                    ON CONFLICT(client_id, field) DO UPDATE SET value=excluded.value, updated_by=excluded.updated_by,
                    updated_at=excluded.updated_at""", (client_id, field, value[:5000], who, now()))
    conn.commit()


# ---------------------------------------------------------------- releases

def add_release(conn, client_id: int, kind: str, title: str, stored_path: str | None, who: str) -> int:
    v = (conn.execute("SELECT MAX(version) FROM releases WHERE client_id=? AND kind=?", (client_id, kind)).fetchone()[0] or 0) + 1
    cur = conn.execute("INSERT INTO releases (client_id, kind, version, title, stored_path, released_by, released_at) "
                       "VALUES (?,?,?,?,?,?,?)", (client_id, kind, v, f"{title} (version {v})", stored_path, who, now()))
    conn.commit()
    return cur.lastrowid


def releases(conn, client_id: int, active_only: bool = False) -> list[dict]:
    q = "SELECT * FROM releases WHERE client_id=?" + (" AND unreleased_at IS NULL" if active_only else "")
    return [dict(r) for r in conn.execute(q + " ORDER BY released_at DESC, id DESC", (client_id,))]


def release(conn, rid: int) -> dict | None:
    r = conn.execute("SELECT * FROM releases WHERE id=?", (rid,)).fetchone()
    return dict(r) if r else None


def unrelease(conn, rid: int, who: str):
    conn.execute("UPDATE releases SET unreleased_at=?, unreleased_by=? WHERE id=? AND unreleased_at IS NULL",
                 (now(), who, rid))
    conn.commit()


# ---------------------------------------------------------------- staff "last looked"

def seen_at(conn, user_id: int, client_id: int) -> str | None:
    r = conn.execute("SELECT at FROM staff_seen WHERE user_id=? AND client_id=?", (user_id, client_id)).fetchone()
    return r[0] if r else None


def mark_seen(conn, user_id: int, client_id: int):
    conn.execute("INSERT INTO staff_seen VALUES (?,?,?) ON CONFLICT(user_id, client_id) DO UPDATE SET at=excluded.at",
                 (user_id, client_id, now()))
    conn.commit()


# ---------------------------------------------------------------- template drafts

def template_draft(conn, client_id: int, kind: str) -> dict | None:
    r = conn.execute("SELECT * FROM template_drafts WHERE client_id=? AND kind=?", (client_id, kind)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["data"] = json.loads(d["data"])
    return d


def template_drafts(conn, client_id: int) -> dict[str, dict]:
    out = {}
    for r in conn.execute("SELECT * FROM template_drafts WHERE client_id=?", (client_id,)):
        d = dict(r)
        d["data"] = json.loads(d["data"])
        out[d["kind"]] = d
    return out


def save_template_draft(conn, client_id: int, kind: str, data: dict, who: str):
    conn.execute("""INSERT INTO template_drafts (client_id, kind, data, updated_by, updated_at) VALUES (?,?,?,?,?)
                    ON CONFLICT (client_id, kind) DO UPDATE SET data=excluded.data, updated_by=excluded.updated_by,
                    updated_at=excluded.updated_at""", (client_id, kind, json.dumps(data), who, now()))
    conn.commit()


def mark_template_sent(conn, client_id: int, kind: str, file_id: str | None):
    conn.execute("UPDATE template_drafts SET sent_at=?, sent_file_id=COALESCE(?, sent_file_id) WHERE client_id=? AND kind=?",
                 (now(), file_id, client_id, kind))
    conn.commit()
