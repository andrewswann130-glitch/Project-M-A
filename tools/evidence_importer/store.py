"""Canonical evidence store. SQLite is the source of truth; CSV is a derived view."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1

EVIDENCE_CLASSES = {"measured", "stated", "estimate", "synthetic"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    id           INTEGER PRIMARY KEY,
    source_url   TEXT,
    source_file  TEXT,
    sha256       TEXT NOT NULL UNIQUE,
    title        TEXT,
    retrieved_at TEXT NOT NULL,
    snapshot_path TEXT,
    bytes        INTEGER
);

CREATE TABLE IF NOT EXISTS evidence (
    id             INTEGER PRIMARY KEY,
    kind           TEXT NOT NULL,
    subject        TEXT NOT NULL,
    claim          TEXT NOT NULL,
    value_num      REAL,
    value_unit     TEXT,
    evidence_class TEXT NOT NULL,
    confidence     REAL,
    derivation     TEXT,
    verbatim       TEXT NOT NULL,
    source_id      INTEGER NOT NULL REFERENCES sources(id),
    extractor      TEXT NOT NULL,
    imported_at    TEXT NOT NULL,
    supersedes     INTEGER REFERENCES evidence(id),
    dedupe_key     TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS conversations (
    id           INTEGER PRIMARY KEY,
    contact      TEXT NOT NULL,
    org          TEXT,
    role         TEXT,
    inside_circle INTEGER NOT NULL DEFAULT 0,
    spoke_on     TEXT NOT NULL,
    channel      TEXT,
    notes_file   TEXT,
    source_id    INTEGER REFERENCES sources(id),
    imported_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_evidence_kind ON evidence(kind);
CREATE INDEX IF NOT EXISTS idx_evidence_subject ON evidence(subject);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dedupe_key(kind: str, subject: str, claim: str, value_num, source_sha: str) -> str:
    raw = "|".join([
        kind.strip().lower(),
        subject.strip().lower(),
        claim.strip().lower(),
        "" if value_num is None else f"{float(value_num):.4f}",
        source_sha,
    ])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Store:
    def __init__(self, db_path: str | os.PathLike):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        # OneDrive / network-synced folders do not reliably support SQLite's default
        # DELETE journal (it needs to unlink the journal file on every commit) or WAL
        # (it needs shared-memory locking). TRUNCATE keeps one journal file in place and
        # works on every filesystem we have tested. See docs/records-architecture.md.
        self.conn.execute("PRAGMA journal_mode=TRUNCATE")
        self.conn.executescript(SCHEMA)
        # Only write the schema version when it actually changes. Opening the store used to
        # rewrite this row on every connection, so read-only commands (`report`, `export`)
        # dirtied evidence.db — a binary diff in git after doing nothing, and a needless
        # OneDrive write that two people running `report` at once can turn into a sync
        # conflict on a file neither of them changed.
        row = self.conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        if row is None or row["value"] != str(SCHEMA_VERSION):
            self.conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            self.conn.commit()

    def close(self):
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---------- sources ----------

    def upsert_source(self, *, sha256: str, source_url=None, source_file=None,
                      title=None, retrieved_at=None, snapshot_path=None, nbytes=None) -> int:
        row = self.conn.execute("SELECT id FROM sources WHERE sha256 = ?", (sha256,)).fetchone()
        if row:
            return row["id"]
        cur = self.conn.execute(
            """INSERT INTO sources(source_url, source_file, sha256, title, retrieved_at,
                                   snapshot_path, bytes)
               VALUES(?,?,?,?,?,?,?)""",
            (source_url, source_file, sha256, title, retrieved_at or utcnow(),
             snapshot_path, nbytes),
        )
        self.conn.commit()
        return cur.lastrowid

    # ---------- evidence ----------

    def add_evidence(self, *, kind, subject, claim, verbatim, source_id, source_sha,
                     extractor, evidence_class="stated", value_num=None, value_unit=None,
                     confidence=None, derivation=None, supersedes=None):
        """Insert one evidence row. Returns (row_id, inserted: bool).

        Duplicate claims from the same source are silently skipped so re-running the
        importer is safe.
        """
        if evidence_class not in EVIDENCE_CLASSES:
            raise ValueError(
                f"evidence_class must be one of {sorted(EVIDENCE_CLASSES)}, got {evidence_class!r}"
            )
        if evidence_class == "estimate" and not derivation:
            raise ValueError("evidence_class 'estimate' requires a derivation")
        if not verbatim or not verbatim.strip():
            raise ValueError("every evidence row requires a verbatim excerpt (provenance rule)")

        key = dedupe_key(kind, subject, claim, value_num, source_sha)
        existing = self.conn.execute(
            "SELECT id FROM evidence WHERE dedupe_key = ?", (key,)
        ).fetchone()
        if existing:
            return existing["id"], False

        cur = self.conn.execute(
            """INSERT INTO evidence(kind, subject, claim, value_num, value_unit,
                                    evidence_class, confidence, derivation, verbatim,
                                    source_id, extractor, imported_at, supersedes, dedupe_key)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (kind, subject, claim, value_num, value_unit, evidence_class, confidence,
             derivation, verbatim.strip(), source_id, extractor, utcnow(), supersedes, key),
        )
        self.conn.commit()
        return cur.lastrowid, True

    def add_conversation(self, *, contact, spoke_on, org=None, role=None,
                         inside_circle=False, channel=None, notes_file=None, source_id=None):
        cur = self.conn.execute(
            """INSERT INTO conversations(contact, org, role, inside_circle, spoke_on,
                                         channel, notes_file, source_id, imported_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (contact, org, role, 1 if inside_circle else 0, spoke_on, channel,
             notes_file, source_id, utcnow()),
        )
        self.conn.commit()
        return cur.lastrowid

    # ---------- reads ----------

    def rows(self, kind=None):
        q = """SELECT e.*, s.source_url, s.source_file, s.retrieved_at
               FROM evidence e JOIN sources s ON s.id = e.source_id"""
        args = ()
        if kind:
            q += " WHERE e.kind = ?"
            args = (kind,)
        q += " ORDER BY e.id"
        return [dict(r) for r in self.conn.execute(q, args).fetchall()]

    def counts(self):
        return {
            "sources": self.conn.execute("SELECT COUNT(*) c FROM sources").fetchone()["c"],
            "evidence": self.conn.execute("SELECT COUNT(*) c FROM evidence").fetchone()["c"],
            "conversations": self.conn.execute(
                "SELECT COUNT(*) c FROM conversations").fetchone()["c"],
            "outside_circle": self.conn.execute(
                "SELECT COUNT(*) c FROM conversations WHERE inside_circle = 0").fetchone()["c"],
        }

    def export_csv(self, out_path):
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        rows = self.rows()
        cols = ["id", "kind", "subject", "claim", "value_num", "value_unit",
                "evidence_class", "confidence", "derivation", "verbatim",
                "source_url", "source_file", "retrieved_at", "extractor", "imported_at"]
        with out.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow(r)
        return len(rows)
