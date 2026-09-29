"""Where intake results live: intake/intake.db (SQLite).

Three tables:
  clients     - one row per business that uploads to us
  documents   - one row per uploaded file: what it is, what period, the REDACTED text
  access_log  - who uploaded, viewed or re-labelled what, and when

The original files are never saved. This database is gitignored because it will hold
real owner data once we have clients; it must never go into the repo or to GitHub.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1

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
    sorted_by       TEXT NOT NULL,          -- 'rules', 'claude', or a person's name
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

CREATE INDEX IF NOT EXISTS idx_docs_client ON documents(client_id);
CREATE INDEX IF NOT EXISTS idx_log_client ON access_log(client_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(path or os.environ.get("INTAKE_DB") or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # This repo lives in OneDrive; see docs/technical-notes.md "SQLite in OneDrive".
    conn.execute("PRAGMA journal_mode=TRUNCATE")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    conn.execute("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    conn.commit()
    return conn


def log(conn, who: str, action: str, client_id=None, document_id=None, detail=None):
    conn.execute(
        "INSERT INTO access_log (client_id, document_id, who, action, detail, at) VALUES (?,?,?,?,?,?)",
        (client_id, document_id, who, action, detail, now()))
    conn.commit()


def add_client(conn, name: str, who: str) -> int:
    synthetic = int("synthetic" in name.lower())
    cur = conn.execute(
        "INSERT INTO clients (name, is_synthetic, created_by, created_at) VALUES (?,?,?,?)",
        (name.strip(), synthetic, who, now()))
    conn.commit()
    log(conn, who, "create client", client_id=cur.lastrowid, detail=name.strip())
    return cur.lastrowid


def clients(conn) -> list[dict]:
    rows = conn.execute("""
        SELECT c.*, COUNT(d.id) AS n_docs FROM clients c
        LEFT JOIN documents d ON d.client_id = c.id
        GROUP BY c.id ORDER BY c.id DESC""").fetchall()
    return [dict(r) for r in rows]


def client(conn, client_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM clients WHERE id=?", (client_id,)).fetchone()
    return dict(r) if r else None


def _doc(r) -> dict:
    d = dict(r)
    d["years"] = json.loads(d["years"])
    d["months"] = json.loads(d["months"])
    d["redactions"] = json.loads(d["redactions"])
    return d


def documents(conn, client_id: int) -> list[dict]:
    rows = conn.execute("SELECT * FROM documents WHERE client_id=? ORDER BY id", (client_id,)).fetchall()
    return [_doc(r) for r in rows]


def document(conn, doc_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    return _doc(r) if r else None


def find_same_file(conn, client_id: int, sha: str) -> str | None:
    r = conn.execute("SELECT original_name FROM documents WHERE client_id=? AND sha256=? "
                     "AND duplicate_of IS NULL ORDER BY id LIMIT 1", (client_id, sha)).fetchone()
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
