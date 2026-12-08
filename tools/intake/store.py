"""Where intake results live: intake/intake.db (SQLite).

Tables:
  clients      - one row per business that uploads to us
  profiles     - facts the owner tells us (industry, year founded, why they're selling)
  documents    - one row per uploaded file: what it is, what period, the REDACTED text
  adjustments  - add-backs to profit, and whether a person accepted or rejected each one
  access_log   - who uploaded, viewed, changed or exported what, and when
  engagements  - signed NDA / engagement letter (real owners can't upload until it's recorded)
  time_entries - our hours on each business (replaces the financial model's biggest guess)
  issue_status - what's being done about each diligence issue (open / owner fixing / resolved / accepted)
  requests     - status of each thing we've asked the owner for (open / sent / received / closed)

Numbers (revenue, profit, tie-outs, value) are NOT stored: they're worked out fresh from the
documents every time, so they can never drift from their source.

Files the team uploads are not kept: only their redacted text. Files an OWNER uploads through the
client portal are kept (owners need to see what they sent), under DATA_DIR/uploads, readable only
through auth-checked routes; see portal_db.py. This database is gitignored because it will hold
real owner data once we have clients; it must never go into the repo or to GitHub.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 7   # v7: marketplace listings (additive tables/triggers). v6 (Nov 4): accounts (pending role, tokens, MFA, recovery codes), mail queue, durable throttling.
                     # v2 (Sept 29): adjustments + profiles. v3: engagements, time_entries, issue_status, requests.
                     # v4 (Oct 1): client portal (portal_db.py), room uids, withdrawn documents

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = REPO_ROOT / "intake" / "intake.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS clients (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    is_synthetic INTEGER NOT NULL DEFAULT 0,
    created_by   TEXT NOT NULL,
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id              INTEGER PRIMARY KEY,
    client_id       INTEGER NOT NULL REFERENCES clients(id),
    original_name   TEXT NOT NULL,
    sha256          TEXT NOT NULL,
    bytes           INTEGER NOT NULL,
    doc_type        TEXT NOT NULL,
    confidence      TEXT NOT NULL,
    reason          TEXT NOT NULL,
    sorted_by       TEXT NOT NULL,          -- 'rules', 'routine', 'claude', or a person's name
    years           TEXT NOT NULL,          -- JSON list
    months          TEXT NOT NULL,          -- JSON list
    lease_end       TEXT,
    needs_human     INTEGER NOT NULL DEFAULT 0,
    human_reason    TEXT,
    redacted_text   TEXT NOT NULL,
    redactions      TEXT NOT NULL,          -- JSON {kind: count}
    duplicate_of    TEXT,
    uploaded_by     TEXT NOT NULL,
    uploaded_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS access_log (
    id          INTEGER PRIMARY KEY,
    client_id   INTEGER REFERENCES clients(id),
    document_id INTEGER REFERENCES documents(id),
    who         TEXT NOT NULL,
    action      TEXT NOT NULL,
    detail      TEXT,
    at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profiles (
    client_id    INTEGER PRIMARY KEY REFERENCES clients(id),
    industry     TEXT,
    founded      TEXT,
    description  TEXT,
    reason       TEXT,
    included     TEXT,
    region       TEXT,
    updated_by   TEXT,
    updated_at   TEXT
);

CREATE TABLE IF NOT EXISTS adjustments (
    id          INTEGER PRIMARY KEY,
    client_id   INTEGER NOT NULL REFERENCES clients(id),
    year        INTEGER NOT NULL,
    label       TEXT NOT NULL,
    amount      REAL,                   -- NULL = owner mentioned it but we don't know how much yet
    reason      TEXT NOT NULL,
    source      TEXT,                   -- file + line it came from, or who typed it in
    kind        TEXT NOT NULL,          -- 'auto' (we found it) or 'manual' (a person added it)
    status      TEXT NOT NULL DEFAULT 'proposed',   -- proposed | accepted | rejected
    decided_by  TEXT,
    decided_at  TEXT,
    note        TEXT,
    UNIQUE (client_id, year, label)
);

-- A person's decision about two add-backs that may be one expense. Reversed decisions stay as history.
CREATE TABLE IF NOT EXISTS adjustment_resolutions (
    id          INTEGER PRIMARY KEY,
    client_id   INTEGER NOT NULL REFERENCES clients(id),
    low_id      INTEGER NOT NULL REFERENCES adjustments(id),
    high_id     INTEGER NOT NULL REFERENCES adjustments(id),
    resolution  TEXT NOT NULL,          -- duplicate | separate
    kept_id     INTEGER,                -- the record that stays, when duplicate
    note        TEXT,
    decided_by  TEXT NOT NULL,
    decided_at  TEXT NOT NULL,
    reversed_by TEXT,
    reversed_at TEXT
);

CREATE TABLE IF NOT EXISTS engagements (
    client_id        INTEGER PRIMARY KEY REFERENCES clients(id),
    nda_signed_on    TEXT,
    nda_signer       TEXT,
    letter_signed_on TEXT,
    fee              REAL,
    updated_by       TEXT,
    updated_at       TEXT
);

CREATE TABLE IF NOT EXISTS time_entries (
    id        INTEGER PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    who       TEXT NOT NULL,
    task      TEXT NOT NULL,
    minutes   INTEGER NOT NULL,
    note      TEXT,
    worked_on TEXT NOT NULL,
    at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS issue_status (
    client_id INTEGER NOT NULL REFERENCES clients(id),
    kind      TEXT NOT NULL,
    status    TEXT NOT NULL,      -- open | fixing | resolved | accepted
    note      TEXT,
    who       TEXT NOT NULL,
    at        TEXT NOT NULL,
    PRIMARY KEY (client_id, kind)
);

CREATE TABLE IF NOT EXISTS requests (
    id        INTEGER PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    key       TEXT NOT NULL,
    text      TEXT,               -- only for requests a person typed in
    source    TEXT NOT NULL,      -- auto | manual
    status    TEXT NOT NULL DEFAULT 'open',   -- open | sent | received | closed
    who       TEXT,
    at        TEXT,
    UNIQUE (client_id, key)
);

CREATE INDEX IF NOT EXISTS idx_docs_client ON documents(client_id);
CREATE INDEX IF NOT EXISTS idx_log_client ON access_log(client_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class NewerDatabase(RuntimeError):
    """This database was upgraded by newer code. Older code can't use it safely (it wouldn't enforce MFA, for one)."""


# WAL: readers never block a writer and a writer never blocks readers, so the site's connection and the
# mail worker's can't deadlock (a rollback journal gave the site an instant "database is locked" on
# every sign-in while the worker waited to commit). TRUNCATE only on Windows, where this repo lives in
# OneDrive and WAL's shared memory doesn't work; see docs/technical-notes.md "SQLite in OneDrive".
JOURNAL_MODE = "TRUNCATE" if os.name == "nt" else "WAL"
BUSY_TIMEOUT = 30          # seconds to wait for another connection's write, instead of SQLite's 5


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(path or os.environ.get("INTAKE_DB") or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    has_meta = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone()
    version = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone() if has_meta else None
    if version and int(version[0]) > SCHEMA_VERSION:
        conn.close()
        raise NewerDatabase(f"{path} is at schema version {version[0]}, and this code understands up to {SCHEMA_VERSION}. "
                            "To go back, restore the backup taken before the upgrade (docs/runbook-real-client.md).")
    conn.execute(f"PRAGMA journal_mode={JOURNAL_MODE}")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    from . import portal_db           # client portal tables + added columns (v4)
    portal_db.migrate(conn)
    from . import listings            # marketplace listings (v7), additive and unpublished by default
    listings.migrate(conn)
    conn.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    conn.commit()
    return conn


def log(conn, who: str, action: str, client_id=None, document_id=None, detail=None):
    conn.execute(
        "INSERT INTO access_log (client_id, document_id, who, action, detail, at) VALUES (?,?,?,?,?,?)",
        (client_id, document_id, who, action, detail, now()))
    conn.commit()


def add_client(conn, name: str, who: str) -> int:
    import uuid
    from . import portal_db
    synthetic = int("synthetic" in name.lower())
    cur = conn.execute(
        "INSERT INTO clients (name, is_synthetic, created_by, created_at, uid) VALUES (?,?,?,?,?)",
        (name.strip(), synthetic, who, now(), uuid.uuid4().hex))
    conn.commit()
    log(conn, who, "create client", client_id=cur.lastrowid, detail=name.strip())
    portal_db.seed_checklist(conn, cur.lastrowid, who)
    return cur.lastrowid


def is_practice_room(room: dict | None) -> bool:
    """A practice room: flagged synthetic AND named with the capitalised prefix "SYNTHETIC ", as every
    practice room is. The flag alone isn't enough: add_client sets it whenever "synthetic" appears
    anywhere in the name, in any case, so a real seller called "Synthetic Fuels LLC" carries it too.
    (A real business written entirely in capitals, "SYNTHETIC FUELS LLC", would still pass: the lasting
    fix is a practice flag chosen at creation, not read from the name.)"""
    return bool(room and room["is_synthetic"] and (room["name"] or "").startswith("SYNTHETIC "))


def rename_practice_room(conn, client_id: int, name: str, who: str):
    with conn:
        room = client(conn, client_id)
        if not room or not room["is_synthetic"]:
            raise ValueError("Only practice rooms can be renamed here.")
        if not name.upper().startswith("SYNTHETIC ") or len(name) > 160:
            raise ValueError("Start the room name with SYNTHETIC followed by the business name (160 characters maximum).")
        if room["name"] != name:
            conn.execute("UPDATE clients SET name=? WHERE id=?", (name, client_id))
            log(conn, who, "rename practice room", client_id=client_id, detail=f'{room["name"]} -> {name}')


def clients(conn) -> list[dict]:
    rows = conn.execute("""
        SELECT c.*, COUNT(d.id) AS n_docs FROM clients c
        LEFT JOIN documents d ON d.client_id = c.id AND d.withdrawn_at IS NULL
        GROUP BY c.id ORDER BY c.id DESC""").fetchall()
    return [dict(r) for r in rows]


def client(conn, client_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone()
    return dict(r) if r else None


class RoomNotDeleted(Exception):
    """delete_room refused; the message says why and nothing was changed."""


# Rows that are never removed with a room: people's accounts, and the marketplace's append-only history.
KEEP_WITH_ROOM = {"clients", "access_log", "users", "listings", "listing_revisions", "listing_events",
                  "listing_seller_approvals", "listing_staff_approvals", "listing_source_flags", "synthetic_certifications"}


def delete_room(conn, uid: str, confirm_name: str, disable_owners: bool = False) -> dict:
    """Permanently delete one data room: its documents, add-backs, requests, checklist, files records and so on.

    Refuses unless `confirm_name` is the room's exact name, and refuses a room that has owner accounts or
    marketplace listings. With `disable_owners`, the room's owner accounts are kept but disabled, signed out and
    unlinked (role 'pending', which needs no room). The access log is kept: its rows for the room lose the link
    and gain the room's name. Returns {"name", "rows", "stored_paths", "owners"}; the caller removes the files on disk after this commits."""
    room = client_by_uid(conn, uid)
    if not room:
        raise RoomNotDeleted(f"No room with id {uid}.")
    if confirm_name != room["name"]:
        raise RoomNotDeleted(f"The name doesn't match. This room is called: {room['name']}")
    cid = room["id"]
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    with_room = [t for t in tables if any(col[1] == "client_id" for col in conn.execute(f"PRAGMA table_info({t})"))]
    owners = [r[0] for r in conn.execute("SELECT email FROM users WHERE client_id=?", (cid,))] if "users" in with_room else []
    if owners and not disable_owners:
        raise RoomNotDeleted(f"This room has owner accounts: {', '.join(owners)}. Add --disable-owners to disable "
                             "and unlink them (the accounts are kept), or move them first.")
    if "listings" in with_room and conn.execute("SELECT 1 FROM listings WHERE client_id=?", (cid,)).fetchone():
        raise RoomNotDeleted("This room has marketplace listings, which are never deleted. Withdraw them instead.")
    if "synthetic_certifications" in with_room and conn.execute("SELECT 1 FROM synthetic_certifications WHERE client_id=?", (cid,)).fetchone():
        raise RoomNotDeleted("This room has a synthetic-data certification, which is never deleted.")
    paths = []
    for t in ("owner_files", "releases"):
        if t in with_room:
            paths += [r[0] for r in conn.execute(f"SELECT stored_path FROM {t} WHERE client_id=? AND stored_path IS NOT NULL", (cid,))]
    rows = 0
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("PRAGMA defer_foreign_keys=ON")
        conn.execute("UPDATE users SET role='pending', client_id=NULL, active=0, disabled_at=?, disabled_by=?, "
                     "session_version=session_version+1 WHERE client_id=?", (now(), "server shell: room deleted", cid))
        conn.execute("UPDATE access_log SET client_id=NULL, document_id=NULL, detail=? || COALESCE(detail, '') WHERE client_id=?",
                     (f"[deleted room: {room['name']}] ", cid))
        for t in with_room:
            if t not in KEEP_WITH_ROOM:
                rows += conn.execute(f"DELETE FROM {t} WHERE client_id=?", (cid,)).rowcount
        # Rows that point at what was just deleted without naming the room (a read receipt on a message, say)
        for _ in range(5):
            broken = conn.execute("PRAGMA foreign_key_check").fetchall()
            broken = [b for b in broken if b[2] != "clients" or b[0] not in KEEP_WITH_ROOM]
            if not broken:
                break
            for table, rowid, *_ in broken:
                if table in KEEP_WITH_ROOM:
                    raise RoomNotDeleted(f"{table} still refers to this room; nothing was deleted.")
                rows += conn.execute(f"DELETE FROM {table} WHERE rowid=?", (rowid,)).rowcount
        rows += conn.execute("DELETE FROM clients WHERE id=?", (cid,)).rowcount
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise RoomNotDeleted("Other records still refer to this room; nothing was deleted.")
        conn.execute("INSERT INTO access_log (client_id, document_id, who, action, detail, at) VALUES (NULL, NULL, ?, ?, ?, ?)",
                     ("server shell", "room deleted", f"{room['name']} ({uid}): {rows} rows, {len(paths)} stored files, owners disabled: {', '.join(owners) or 'none'}", now()))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return {"name": room["name"], "rows": rows, "stored_paths": paths, "owners": owners}


def client_by_uid(conn, uid: str) -> dict | None:
    r = conn.execute("SELECT * FROM clients WHERE uid=?", (uid,)).fetchone()
    return dict(r) if r else None


def _doc(r) -> dict:
    d = dict(r)
    d["years"] = json.loads(d["years"])
    d["months"] = json.loads(d["months"])
    d["redactions"] = json.loads(d["redactions"])
    return d


def documents(conn, client_id: int) -> list[dict]:
    # Withdrawn (owner took it back, or a newer version replaced it) documents drop out of every count.
    rows = conn.execute("SELECT * FROM documents WHERE client_id=? AND withdrawn_at IS NULL ORDER BY id",
                        (client_id,)).fetchall()
    return [_doc(r) for r in rows]


def document(conn, doc_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    return _doc(r) if r else None


def find_same_file(conn, client_id: int, sha: str) -> str | None:
    r = conn.execute("SELECT original_name FROM documents WHERE client_id=? AND sha256=? "
                     "AND duplicate_of IS NULL AND withdrawn_at IS NULL ORDER BY id LIMIT 1", (client_id, sha)).fetchone()
    return r["original_name"] if r else None


def add_document(conn, **fields) -> int:
    fields = dict(fields)
    for k in ("years", "months", "redactions"):
        fields[k] = json.dumps(fields[k])
    fields.setdefault("uploaded_at", now())
    cols = ", ".join(fields)
    marks = ", ".join("?" for _ in fields)
    cur = conn.execute(f"INSERT INTO documents ({cols}) VALUES ({marks})", tuple(fields.values()))
    conn.commit()
    return cur.lastrowid


def relabel(conn, doc_id: int, doc_type: str, years: list[int], months: list[str], who: str):
    old = document(conn, doc_id)
    conn.execute("""UPDATE documents SET doc_type=?, years=?, months=?, confidence='high',
                    sorted_by=?, needs_human=0, human_reason=NULL,
                    reason=? WHERE id=?""",
                 (doc_type, json.dumps(years), json.dumps(months), who,
                  f"Set by hand by {who} (was: {old['doc_type']})", doc_id))
    conn.commit()
    log(conn, who, "relabel", old["client_id"], doc_id,
        f"{old['doc_type']} -> {doc_type} {years or ''}{months or ''}")


def access_log(conn, client_id: int, limit: int = 50) -> list[dict]:
    rows = conn.execute("""SELECT l.*, d.original_name FROM access_log l
                           LEFT JOIN documents d ON d.id = l.document_id
                           WHERE l.client_id=? ORDER BY l.id DESC LIMIT ?""",
                        (client_id, limit)).fetchall()
    return [dict(r) for r in rows]


# ---- profile (what the owner tells us) ----

PROFILE_FIELDS = ("industry", "founded", "description", "reason", "included", "region")


def profile(conn, client_id: int) -> dict:
    r = conn.execute("SELECT * FROM profiles WHERE client_id=?", (client_id,)).fetchone()
    return dict(r) if r else {k: None for k in PROFILE_FIELDS}


def save_profile(conn, client_id: int, who: str, **fields):
    vals = {k: (fields.get(k) or "").strip() or None for k in PROFILE_FIELDS}
    conn.execute(f"""INSERT INTO profiles (client_id, {', '.join(PROFILE_FIELDS)}, updated_by, updated_at)
                     VALUES (?, {', '.join('?' for _ in PROFILE_FIELDS)}, ?, ?)
                     ON CONFLICT(client_id) DO UPDATE SET
                     {', '.join(f'{k}=excluded.{k}' for k in PROFILE_FIELDS)},
                     updated_by=excluded.updated_by, updated_at=excluded.updated_at""",
                 (client_id, *vals.values(), who, now()))
    conn.commit()
    log(conn, who, "edit business facts", client_id)


# ---- adjustments (add-backs) ----

def adjustments(conn, client_id: int) -> list[dict]:
    rows = conn.execute("SELECT * FROM adjustments WHERE client_id=? ORDER BY year DESC, "
                        "CASE WHEN amount IS NULL THEN 1 ELSE 0 END, amount DESC", (client_id,)).fetchall()
    return [dict(r) for r in rows]


def add_adjustment(conn, client_id: int, year: int, label: str, amount, reason: str, source: str,
                   kind: str, who: str | None = None, evidence_doc_id: int | None = None) -> bool:
    """Insert unless the same (year, label) already exists. Returns True if new."""
    cur = conn.execute("""INSERT OR IGNORE INTO adjustments
                          (client_id, year, label, amount, reason, source, kind, evidence_doc_id) VALUES (?,?,?,?,?,?,?,?)""",
                       (client_id, year, label, amount, reason, source, kind, evidence_doc_id))
    conn.commit()
    if cur.rowcount and who:
        log(conn, who, "add add-back", client_id, detail=f"{year} {label} {amount}")
    return bool(cur.rowcount)


class AdjustmentBlocked(Exception):
    """A decision the rules don't allow. .problems says why, in words a person can act on."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def decide_adjustment(conn, adj_id: int, status: str, who: str, amount=None, note: str | None = None,
                      evidence_doc_id: int | None = None, evidence_excerpt: str | None = None, basis: str | None = None):
    """Every acceptance goes through here, so the rules in adjust.py can't be bypassed by a route."""
    from . import adjust
    old = conn.execute("SELECT * FROM adjustments WHERE id=?", (adj_id,)).fetchone()
    new_amount = old["amount"] if amount is None else amount
    if old["duplicate_of"] and status != "rejected":
        raise AdjustmentBlocked(["This record is marked as a duplicate. Reverse that resolution before changing it."])
    if status == "accepted":
        problems = adjust.acceptance_problems(conn, dict(old), new_amount, evidence_doc_id, evidence_excerpt, basis)
        if problems:
            raise AdjustmentBlocked(problems)
    conn.execute("""UPDATE adjustments SET status=?, amount=?, note=COALESCE(?, note), decided_by=?, decided_at=?,
                    evidence_doc_id=COALESCE(?, evidence_doc_id), evidence_excerpt=COALESCE(?, evidence_excerpt),
                    basis=COALESCE(?, basis) WHERE id=?""",
                 (status, new_amount, note, who, now(), evidence_doc_id, evidence_excerpt, basis, adj_id))
    conn.commit()
    log(conn, who, f"{status} add-back", old["client_id"],
        detail=f"{old['year']} {old['label']} {new_amount}")


def overlap_resolutions(conn, client_id: int) -> list[dict]:
    """Decisions still in force. Reversed ones stay in the table as history."""
    return [dict(r) for r in conn.execute("SELECT * FROM adjustment_resolutions WHERE client_id=? AND reversed_at IS NULL ORDER BY id",
                                          (client_id,))]


def resolve_overlap(conn, client_id: int, a_id: int, b_id: int, resolution: str, kept_id: int | None, note: str | None, who: str):
    """Staff decide two records are one expense (one stops counting) or two (with a written reason)."""
    rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM adjustments WHERE client_id=? AND id IN (?,?)", (client_id, a_id, b_id))}
    note = (note or "").strip() or None
    if len(rows) != 2 or a_id == b_id or rows[a_id]["year"] != rows[b_id]["year"]:
        raise AdjustmentBlocked(["Both records must be different add-backs in this room, for the same year."])
    low, high = sorted((a_id, b_id))
    if conn.execute("SELECT 1 FROM adjustment_resolutions WHERE low_id=? AND high_id=? AND reversed_at IS NULL", (low, high)).fetchone():
        raise AdjustmentBlocked(["These two records already have a resolution. Reverse it first."])
    if resolution == "separate" and not note:
        raise AdjustmentBlocked(["Write why these are separate expenses. That reason is the record of the decision."])
    if resolution == "duplicate" and kept_id not in rows:
        raise AdjustmentBlocked(["Choose which record to keep."])
    if resolution not in ("separate", "duplicate"):
        raise AdjustmentBlocked(["Choose how to resolve these two records."])
    conn.execute("""INSERT INTO adjustment_resolutions (client_id, low_id, high_id, resolution, kept_id, note, decided_by, decided_at)
                    VALUES (?,?,?,?,?,?,?,?)""", (client_id, low, high, resolution, kept_id, note, who, now()))
    if resolution == "duplicate":
        drop = high if kept_id == low else low
        conn.execute("UPDATE adjustments SET status='rejected', duplicate_of=?, decided_by=?, decided_at=? WHERE id=?", (kept_id, who, now(), drop))
    conn.commit()
    log(conn, who, "resolve add-back overlap", client_id,
        detail=f"{rows[a_id]['label']} / {rows[b_id]['label']}: {resolution}" + (f" ({note})" if note else ""))


def reverse_overlap(conn, client_id: int, resolution_id: int, who: str) -> bool:
    r = conn.execute("SELECT * FROM adjustment_resolutions WHERE id=? AND client_id=? AND reversed_at IS NULL",
                     (resolution_id, client_id)).fetchone()
    if not r:
        return False
    conn.execute("UPDATE adjustment_resolutions SET reversed_by=?, reversed_at=? WHERE id=?", (who, now(), resolution_id))
    if r["resolution"] == "duplicate":      # back to undecided, not to whatever it was: a person decides again
        drop = r["high_id"] if r["kept_id"] == r["low_id"] else r["low_id"]
        conn.execute("UPDATE adjustments SET status='proposed', duplicate_of=NULL, decided_by=?, decided_at=? WHERE id=?", (who, now(), drop))
    conn.commit()
    log(conn, who, "reverse add-back overlap resolution", client_id, detail=f"records {r['low_id']} and {r['high_id']}")
    return True


# ---- engagement (NDA + engagement letter) ----

def engagement(conn, client_id: int) -> dict:
    r = conn.execute("SELECT * FROM engagements WHERE client_id=?", (client_id,)).fetchone()
    return dict(r) if r else {"nda_signed_on": None, "nda_signer": None, "letter_signed_on": None, "fee": None}


def save_engagement(conn, client_id: int, who: str, nda_signed_on, nda_signer, letter_signed_on, fee):
    conn.execute("""INSERT INTO engagements VALUES (?,?,?,?,?,?,?)
                    ON CONFLICT(client_id) DO UPDATE SET nda_signed_on=excluded.nda_signed_on,
                    nda_signer=excluded.nda_signer, letter_signed_on=excluded.letter_signed_on,
                    fee=excluded.fee, updated_by=excluded.updated_by, updated_at=excluded.updated_at""",
                 (client_id, nda_signed_on or None, nda_signer or None, letter_signed_on or None, fee, who, now()))
    conn.commit()
    log(conn, who, "edit engagement", client_id, detail=f"NDA {nda_signed_on} {nda_signer}; letter {letter_signed_on}")


# ---- time log ----

def add_time(conn, client_id: int, who: str, task: str, minutes: int, note: str | None, worked_on: str):
    conn.execute("INSERT INTO time_entries (client_id, who, task, minutes, note, worked_on, at) VALUES (?,?,?,?,?,?,?)",
                 (client_id, who, task, minutes, note, worked_on, now()))
    conn.commit()
    log(conn, who, "log time", client_id, detail=f"{task} {minutes} min")


def time_entries(conn, client_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM time_entries WHERE client_id=? ORDER BY worked_on DESC, id DESC", (client_id,))]


# ---- issue status ----

def issue_statuses(conn, client_id: int) -> dict[str, dict]:
    return {r["kind"]: dict(r) for r in conn.execute("SELECT * FROM issue_status WHERE client_id=?", (client_id,))}


def set_issue_status(conn, client_id: int, kind: str, status: str, note: str | None, who: str):
    conn.execute("""INSERT INTO issue_status VALUES (?,?,?,?,?,?)
                    ON CONFLICT(client_id, kind) DO UPDATE SET status=excluded.status,
                    note=COALESCE(excluded.note, issue_status.note), who=excluded.who, at=excluded.at""",
                 (client_id, kind, status, note, who, now()))
    conn.commit()
    log(conn, who, f"issue {status}", client_id, detail=f"{kind}: {note or ''}")


# ---- requests to the owner ----

def request_rows(conn, client_id: int) -> dict[str, dict]:
    return {r["key"]: dict(r) for r in conn.execute("SELECT * FROM requests WHERE client_id=?", (client_id,))}


def set_request(conn, client_id: int, key: str, status: str, who: str, text: str | None = None,
                source: str = "auto"):
    conn.execute("""INSERT INTO requests (client_id, key, text, source, status, who, at) VALUES (?,?,?,?,?,?,?)
                    ON CONFLICT(client_id, key) DO UPDATE SET status=excluded.status, who=excluded.who, at=excluded.at""",
                 (client_id, key, text, source, status, who, now()))
    conn.commit()
    log(conn, who, f"request {status}", client_id, detail=text or key)
