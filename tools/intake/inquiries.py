"""Readiness-check requests from the public landing page.

Where they live: Postgres when DATABASE_URL is set (Neon, on the hosted site, so they survive
Render redeploys), otherwise DATA_DIR/inquiries.db (SQLite, local). Same table either way.

Test vs real (syllabus: label test data in the record itself): every row has is_test. It is set
when the visitor ticks "This is a test submission", or when the email is at example.com/.org/.net.
The admin page shows the two groups separately and never mixes them in one count.

Only what the form asks for is stored. No IP address, no browser details. Staff follow-up (stage, who's
responsible, next action, what the prospect reported) is added to the same row. Onboarding progress
isn't: prospects.py reads it from the room's own records.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROLES = {"owner": "Business owner", "broker": "Business broker", "cpa": "CPA", "other": "Other"}
REVENUE_BANDS = {"under_1m": "Under $1M", "1m_3m": "$1M-$3M", "3m_5m": "$3M-$5M", "5m_10m": "$5M-$10M",
                 "over_10m": "Over $10M", "not_sure": "Not sure"}
STAGES = {"new": "New", "contacting": "Contacting", "qualified": "Qualified", "scope_sent": "Scope sent",
          "engaged": "Engaged", "closed": "Closed"}
# What the prospect told us. Reported, not established: nothing here has been checked against a document.
QUALIFICATION = {"q_business": "Type of business", "q_reason": "Why they're considering a sale", "q_timing": "Timing, if known",
                 "q_records": "What records exist (not their contents)", "q_advisers": "Broker, CPA or other adviser",
                 "q_wants": "What they want help with"}
FOLLOW_UP_COLUMNS = ("stage", "assigned_to", "last_contact_on", "next_action", "follow_up_on", "closed_reason", "room_uid", *QUALIFICATION)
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
            # Added Nov 2026: nullable columns on existing tables, so existing rows are untouched.
            if self.url:
                for col in FOLLOW_UP_COLUMNS:
                    c.execute(f"ALTER TABLE inquiries ADD COLUMN IF NOT EXISTS {col} TEXT")
            else:
                have = {r["name"] for r in c.query("PRAGMA table_info(inquiries)", ())}
                for col in FOLLOW_UP_COLUMNS:
                    if col not in have:
                        c.execute(f"ALTER TABLE inquiries ADD COLUMN {col} TEXT")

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

    @staticmethod
    def _shape(row: dict) -> dict:
        row["stage"] = row.get("stage") or "new"
        return row

    def list(self, is_test: bool) -> list[dict]:
        with self._conn() as c:
            return [self._shape(r) for r in c.query("SELECT * FROM inquiries WHERE is_test = ? ORDER BY id DESC", (int(is_test),))]

    def get(self, iid: int) -> dict | None:
        with self._conn() as c:
            rows = c.query("SELECT * FROM inquiries WHERE id = ?", (iid,))
        return self._shape(rows[0]) if rows else None

    def update(self, iid: int, **fields):
        """Follow-up fields only. What the visitor submitted is never edited."""
        unknown = set(fields) - set(FOLLOW_UP_COLUMNS)
        if unknown:
            raise ValueError(f"not follow-up fields: {unknown}")
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self._conn() as c:
            c.execute(f"UPDATE inquiries SET {sets} WHERE id = ?", (*fields.values(), iid))

    def room_taken(self, uid: str) -> bool:
        with self._conn() as c:
            return bool(c.query("SELECT id FROM inquiries WHERE room_uid = ?", (uid,)))

    def ping(self) -> bool:
        with self._conn() as c:
            c.query("SELECT 1 AS ok", ())
        return True


def needs_action(row: dict, today) -> bool:
    """Open, and either brand new, with no next action, or with a follow-up date that has arrived."""
    if row["stage"] in ("engaged", "closed"):
        return False
    due = row.get("follow_up_on") and row["follow_up_on"] <= today.isoformat()
    return row["stage"] == "new" or not row.get("next_action") or bool(due)


def drafts(row: dict, who: str) -> list[dict]:
    """Starting points for a person to edit and send themselves. Never sent or recorded from here.
    No prices, deadlines or requests for records: those come later, through the secure process."""
    first = (row["name"].split() or ["there"])[0]
    reply = f"""Hi {first},

Thanks for asking about a readiness check. I'm {who} with Tieout, a student company at Washington and Lee University. We organize and cross-check an owner's records before a sale, so you know what a buyer will ask about.

To see whether we can help, it would be useful to know a little more:

- What kind of business is it?
- What has you thinking about a sale, and is there any timing in mind?
- Do you have profit and loss statements, tax returns and bank statements for the last few years? Just whether they exist.
- Are you working with a broker, CPA or other adviser?
- What would you most like help with?

Please don't send tax returns, bank statements, passwords or other financial details by email. If it looks like a fit, we sign an NDA first and records go through a private portal.

Thanks,
{who}"""
    scope = f"""Hi {first},

Thanks for talking this through. Here's what I took from it, so please correct anything I have wrong:

[Summarize what they told you. Mark anything not yet checked as "you mentioned".]

Here's what we'd do: check your revenue against your tax returns and bank deposits, match each add-back to a document, list what a buyer will ask about, and prepare a summary you can choose to share. We're not a CPA firm and give no assurance on financial statements, and this isn't legal, tax or investment advice.

The engagement fee would be [fill in the fee you've agreed internally], quoted before any work starts. The first step is an NDA. After that I'd invite you to a private portal for your records; please don't send them by email.

Does that sound right?

{who}"""
    return [{"key": "reply", "title": "First reply", "body": reply}, {"key": "scope", "title": "After a fit is clear", "body": scope}]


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
