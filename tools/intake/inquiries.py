"""Readiness-check requests from the public landing page.

Where they live: Postgres when DATABASE_URL is set (Neon, on the hosted site, so they survive
Render redeploys), otherwise DATA_DIR/inquiries.db (SQLite, local). Same table either way.

Test vs real (syllabus: label test data in the record itself): every row has is_test. It is set
when the visitor ticks "This is a test submission", or when the email is at example.com/.org/.net.
The admin page shows the two groups separately and never mixes them in one count.

Only what the form asks for is stored. No IP address, no browser details.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROLES = {"owner": "Business owner", "broker": "Business broker", "cpa": "CPA", "other": "Other"}
REVENUE_BANDS = {"under_1m": "Under $1M", "1m_3m": "$1M-$3M", "3m_5m": "$3M-$5M", "5m_10m": "$5M-$10M",
                 "over_10m": "Over $10M", "not_sure": "Not sure"}
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
TEST_EMAIL_RE = re.compile(r"@example\.(com|org|net)$", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS inquiries (
    id           {pk},
    created_at   TEXT NOT NULL,
    name         TEXT NOT NULL,
    email        TEXT NOT NULL,
    role         TEXT NOT NULL,
    revenue_band TEXT NOT NULL,
    heard_from   TEXT,
    message      TEXT,
    is_test      INTEGER NOT NULL
)"""


class InvalidInquiry(ValueError):
    """The form was filled in wrong; the message says what to fix, in plain words."""


class Store:
    def __init__(self, database_url: str | None, data_dir: Path):
        self.url = database_url
        self.path = Path(data_dir) / "inquiries.db"
        self.backend = "postgres" if database_url else "sqlite"
        with self._conn() as c:
            c.execute(SCHEMA.format(pk="SERIAL PRIMARY KEY" if self.url else "INTEGER PRIMARY KEY"))

    # One short connection per call: Neon's free compute sleeps after 5 idle minutes, and a
    # long-lived connection would just die. Opening one per form submission is plenty.
    def _conn(self):
        if self.url:
            import psycopg
            return _Pg(psycopg.connect(self.url, connect_timeout=15))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return _Lite(sqlite3.connect(self.path))

    def add(self, form: dict) -> int | None:
        """Validate and save one submission. Returns the new id, or None for a spam-trap hit."""
        if (form.get("website") or "").strip():     # hidden field only bots fill in
            return None
        name = (form.get("name") or "").strip()
        email = (form.get("email") or "").strip()
        role = form.get("role") or ""
        band = form.get("revenue_band") or ""
        heard = (form.get("heard_from") or "").strip()[:200] or None
        message = (form.get("message") or "").strip()[:2000] or None
        if not name or len(name) > 100:
            raise InvalidInquiry("Please enter your name.")
        if not EMAIL_RE.match(email):
            raise InvalidInquiry("Please enter a valid email address.")
        if role not in ROLES:
            raise InvalidInquiry("Please pick your role.")
        if band not in REVENUE_BANDS:
            raise InvalidInquiry("Please pick the business's revenue range.")
        is_test = int(bool(form.get("is_test")) or bool(TEST_EMAIL_RE.search(email)))
        row = (datetime.now(timezone.utc).isoformat(timespec="seconds"), name, email, role, band,
               heard, message, is_test)
        with self._conn() as c:
            return c.insert("INSERT INTO inquiries (created_at, name, email, role, revenue_band, heard_from, "
                            "message, is_test) VALUES (?,?,?,?,?,?,?,?)", row)

    def list(self, is_test: bool) -> list[dict]:
        with self._conn() as c:
            return c.query("SELECT * FROM inquiries WHERE is_test = ? ORDER BY id DESC", (int(is_test),))

    def ping(self) -> bool:
        with self._conn() as c:
            c.query("SELECT 1 AS ok", ())
        return True


class _Lite:
    def __init__(self, conn):
        self.c = conn
        self.c.row_factory = sqlite3.Row

    def __enter__(self):
        return self

    def __exit__(self, exc, *_):
        if not exc:
            self.c.commit()
        self.c.close()

    def execute(self, sql, args=()):
        self.c.execute(sql, args)

    def insert(self, sql, args):
        return self.c.execute(sql, args).lastrowid

    def query(self, sql, args):
        return [dict(r) for r in self.c.execute(sql, args).fetchall()]


class _Pg:
    """psycopg 3 with the same '?' placeholders as SQLite."""
    def __init__(self, conn):
        self.c = conn

    def __enter__(self):
        return self

    def __exit__(self, exc, *_):
        if not exc:
            self.c.commit()
        self.c.close()

    @staticmethod
    def _sql(sql):
        return sql.replace("?", "%s")

    def execute(self, sql, args=()):
        self.c.execute(self._sql(sql), args)

    def insert(self, sql, args):
        return self.c.execute(self._sql(sql) + " RETURNING id", args).fetchone()[0]

    def query(self, sql, args):
        cur = self.c.execute(self._sql(sql), args)
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
