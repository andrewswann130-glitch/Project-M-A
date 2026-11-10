"""Marketplace listings: the data layer (schema v7).

A listing is a blind, public description of one SYNTHETIC business. This module owns every rule that
decides whether a listing may be shown, so the staff pages, the owner page and the public pages cannot
disagree about it (design: docs/specs/issue-17-business-listings.md, Revision 3; summary: docs/marketplace.md).

The rules in one place:

* Synthetic only. A listing exists only for a room a staff member has certified as SYNTHETIC
  (synthetic_certifications). The room name alone never authorizes anything (it is a necessary check, not a
  sufficient one), and there is no switch that allows a real seller's listing.
* The public sees one immutable revision. A revision holds the public text, and for each financial metric one
  disclosure mode: exact (the figure), range (two bounds, never the figure) or hidden ("Not disclosed").
  A hidden or range-only metric is never treated as 0, and never matches a filter on that metric.
* Two approvals on the same content hash: the seller's (an active owner of that same room, who is shown the
  exact public text) and a staff member's. An approval from someone who has since been disabled stops counting.
* Publication is gated by one predicate (VISIBLE_WHERE) that every public read repeats, so a listing that
  stops qualifying disappears at once. Evidence drift (a changed document set) and a lapsed 7-day recheck
  also hide it. Public reads never write.
* The public projection is an allowlist (public_view). Room ids, room names, document ids, hashes and
  provenance never leave the staff tables.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
from datetime import datetime, timedelta, timezone

from . import store

STATUSES = ("draft", "awaiting_seller", "awaiting_staff", "approved", "published", "review_required", "withdrawn")
METRICS = ("revenue", "sde")
METRIC_LABELS = {"revenue": "Annual revenue", "sde": "Seller's discretionary earnings (SDE)"}
MODES = ("exact", "range", "hidden")
BANDS = (25_000, 50_000, 100_000, 250_000, 500_000)
RECHECK_DAYS = 7
CERT_STATEMENT = ("I confirm this business and every record in its room are SYNTHETIC: invented practice material, "
                  "not a real seller's business or documents.")
CONSENT_ID = "synthetic-test-v1"
CONSENT_TEXT = ("I understand this is a SYNTHETIC test listing. I approve exactly the public text and figures shown "
                "on this page, and I understand Tieout will show them to anyone who visits the marketplace until "
                "the listing is withdrawn.")
PUBLIC_ID_RE = re.compile(r"^[A-Za-z0-9_-]{22}$")      # secrets.token_urlsafe(16)


class ListingError(ValueError):
    """A refusal with a message that is safe to show to the person who asked."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def valid_public_id(value) -> bool:
    return isinstance(value, str) and bool(PUBLIC_ID_RE.match(value))


# ------------------------------------------------------------------ schema

def _metric_columns() -> tuple[str, str]:
    cols, checks = [], []
    for m in METRICS:
        cols.append(f"""
    {m}_mode          TEXT NOT NULL CHECK ({m}_mode IN ('exact', 'range', 'hidden')),
    {m}_amount        REAL,          -- exact mode only
    {m}_low           REAL,          -- range mode only
    {m}_high          REAL,
    {m}_year          INTEGER,
    {m}_basis         TEXT,
    {m}_display       TEXT NOT NULL, -- the words the public reads
    {m}_source_amount REAL,          -- INTERNAL: the figure this was built from. Never projected.
    {m}_source_kind   TEXT CHECK ({m}_source_kind IS NULL OR {m}_source_kind IN ('derived', 'synthetic_entry'))""")
        checks.append(f"""
    CHECK (({m}_mode = 'exact' AND {m}_amount IS NOT NULL AND {m}_low IS NULL AND {m}_high IS NULL
            AND {m}_year IS NOT NULL AND {m}_basis IS NOT NULL AND {m}_source_amount = {m}_amount)
        OR ({m}_mode = 'range' AND {m}_amount IS NULL AND {m}_low IS NOT NULL AND {m}_high IS NOT NULL
            AND {m}_low < {m}_high AND {m}_year IS NOT NULL AND {m}_basis IS NOT NULL
            AND {m}_source_amount IS NOT NULL AND {m}_source_amount BETWEEN {m}_low AND {m}_high)
        OR ({m}_mode = 'hidden' AND {m}_amount IS NULL AND {m}_low IS NULL AND {m}_high IS NULL
            AND {m}_year IS NULL AND {m}_basis IS NULL))""")
    return ",".join(cols), ",".join(checks)


_COLS, _CHECKS = _metric_columns()

LISTING_SCHEMA = f"""
-- Staff certify, with their name and a timestamp, that a room is SYNTHETIC. Append-only; revoking sets revoked_at.
CREATE TABLE IF NOT EXISTS synthetic_certifications (
    id           INTEGER PRIMARY KEY,
    client_id    INTEGER NOT NULL REFERENCES clients(id),
    certified_by INTEGER NOT NULL REFERENCES users(id),
    statement    TEXT NOT NULL,
    certified_at TEXT NOT NULL,
    revoked_at   TEXT,
    revoked_by   INTEGER REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS listings (
    id                         INTEGER PRIMARY KEY,
    public_id                  TEXT NOT NULL UNIQUE,      -- random; the only identifier the public ever sees
    client_id                  INTEGER NOT NULL REFERENCES clients(id),   -- private
    status                     TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'awaiting_seller', 'awaiting_staff', 'approved', 'published', 'review_required', 'withdrawn')),
    current_revision           INTEGER NOT NULL DEFAULT 0,
    published_revision         INTEGER,
    is_synthetic               INTEGER NOT NULL CHECK (is_synthetic = 1),   -- there is no real-listing mode
    synthetic_certification_id INTEGER NOT NULL REFERENCES synthetic_certifications(id),
    recheck_due_at             TEXT,
    last_rechecked_at          TEXT,
    created_by                 INTEGER NOT NULL REFERENCES users(id),
    created_at                 TEXT NOT NULL,
    published_at               TEXT,
    withdrawn_at               TEXT,
    withdrawn_by               TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_listings_one_active ON listings(client_id) WHERE status <> 'withdrawn';

-- Immutable. Every edit is a new revision; approvals point at one revision's content_hash.
CREATE TABLE IF NOT EXISTS listing_revisions (
    id               INTEGER PRIMARY KEY,
    listing_id       INTEGER NOT NULL REFERENCES listings(id),
    revision         INTEGER NOT NULL,
    headline         TEXT NOT NULL,
    summary          TEXT NOT NULL,
    industry         TEXT NOT NULL,
    region           TEXT NOT NULL,
    established      INTEGER,
    {_COLS},
    public_json      TEXT NOT NULL,      -- canonical form of exactly what the public sees
    content_hash     TEXT NOT NULL,      -- sha256 of public_json
    source_documents TEXT NOT NULL,      -- INTERNAL: {{document id: sha256}} when this was built
    created_by       INTEGER NOT NULL REFERENCES users(id),
    created_at       TEXT NOT NULL,
    UNIQUE (listing_id, revision),
    {_CHECKS}
);

CREATE TABLE IF NOT EXISTS listing_seller_approvals (
    id                  INTEGER PRIMARY KEY,
    listing_id          INTEGER NOT NULL REFERENCES listings(id),
    revision_id         INTEGER NOT NULL REFERENCES listing_revisions(id),
    content_hash        TEXT NOT NULL,
    user_id             INTEGER NOT NULL REFERENCES users(id),
    disclosure_snapshot TEXT NOT NULL,   -- the exact text and figures the seller was shown
    consent_id          TEXT NOT NULL,
    consent_text        TEXT NOT NULL,
    approved_at         TEXT NOT NULL,
    revoked_at          TEXT,
    revoked_reason      TEXT
);

CREATE TABLE IF NOT EXISTS listing_staff_approvals (
    id            INTEGER PRIMARY KEY,
    listing_id    INTEGER NOT NULL REFERENCES listings(id),
    revision_id   INTEGER NOT NULL REFERENCES listing_revisions(id),
    content_hash  TEXT NOT NULL,
    user_id       INTEGER NOT NULL REFERENCES users(id),
    self_approval INTEGER NOT NULL CHECK (self_approval IN (0, 1)),   -- the approver also wrote the revision
    approved_at   TEXT NOT NULL,
    revoked_at    TEXT,
    revoked_reason TEXT
);

-- Evidence changed, or staff doubt a figure: an open flag keeps that revision off the marketplace.
CREATE TABLE IF NOT EXISTS listing_source_flags (
    id          INTEGER PRIMARY KEY,
    listing_id  INTEGER NOT NULL REFERENCES listings(id),
    revision_id INTEGER NOT NULL REFERENCES listing_revisions(id),
    metric      TEXT NOT NULL,
    reason      TEXT NOT NULL,
    opened_at   TEXT NOT NULL,
    opened_by   TEXT NOT NULL,
    resolved_at TEXT,
    resolved_by TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_listing_flags_open ON listing_source_flags(listing_id, revision_id, metric, reason)
    WHERE resolved_at IS NULL;

-- Who did what, by id and hash only: no figures, no names of businesses.
CREATE TABLE IF NOT EXISTS listing_events (
    id           INTEGER PRIMARY KEY,
    listing_id   INTEGER REFERENCES listings(id),
    client_id    INTEGER REFERENCES clients(id),
    revision_id  INTEGER,
    actor_id     INTEGER,
    actor_role   TEXT NOT NULL,
    action       TEXT NOT NULL,
    content_hash TEXT,
    detail       TEXT,
    at           TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS listings_start_as_draft BEFORE INSERT ON listings
WHEN NEW.status <> 'draft' OR NEW.published_revision IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'a listing starts as a draft'); END;

CREATE TRIGGER IF NOT EXISTS listings_need_certification BEFORE INSERT ON listings
WHEN NOT EXISTS (SELECT 1 FROM synthetic_certifications c WHERE c.id = NEW.synthetic_certification_id
                 AND c.client_id = NEW.client_id AND c.revoked_at IS NULL)
BEGIN SELECT RAISE(ABORT, 'a listing needs a current SYNTHETIC certification for its own room'); END;

CREATE TRIGGER IF NOT EXISTS listings_identity_fixed BEFORE UPDATE ON listings
WHEN NEW.public_id IS NOT OLD.public_id OR NEW.client_id IS NOT OLD.client_id OR NEW.is_synthetic IS NOT OLD.is_synthetic
  OR NEW.synthetic_certification_id IS NOT OLD.synthetic_certification_id OR NEW.created_at IS NOT OLD.created_at
BEGIN SELECT RAISE(ABORT, 'a listing identity cannot change'); END;

CREATE TRIGGER IF NOT EXISTS listings_withdrawn_is_final BEFORE UPDATE ON listings
WHEN OLD.status = 'withdrawn' AND NEW.status <> 'withdrawn'
BEGIN SELECT RAISE(ABORT, 'a withdrawn listing cannot come back; make a new one'); END;

CREATE TRIGGER IF NOT EXISTS listings_publish_gate BEFORE UPDATE ON listings
WHEN NEW.status = 'published' AND (
    NEW.published_revision IS NULL OR NEW.recheck_due_at IS NULL
    OR NOT EXISTS (SELECT 1 FROM listing_revisions r JOIN listing_seller_approvals a
                     ON a.revision_id = r.id AND a.content_hash = r.content_hash AND a.revoked_at IS NULL
                   WHERE r.listing_id = NEW.id AND r.revision = NEW.published_revision)
    OR NOT EXISTS (SELECT 1 FROM listing_revisions r JOIN listing_staff_approvals a
                     ON a.revision_id = r.id AND a.content_hash = r.content_hash AND a.revoked_at IS NULL
                   WHERE r.listing_id = NEW.id AND r.revision = NEW.published_revision))
BEGIN SELECT RAISE(ABORT, 'publication needs a seller approval and a staff approval of this revision'); END;

CREATE TRIGGER IF NOT EXISTS listings_no_delete BEFORE DELETE ON listings
BEGIN SELECT RAISE(ABORT, 'listings are withdrawn, never deleted'); END;
CREATE TRIGGER IF NOT EXISTS listing_revisions_no_update BEFORE UPDATE ON listing_revisions
BEGIN SELECT RAISE(ABORT, 'a revision is immutable; make a new one'); END;
CREATE TRIGGER IF NOT EXISTS listing_revisions_no_delete BEFORE DELETE ON listing_revisions
BEGIN SELECT RAISE(ABORT, 'a revision is immutable'); END;
CREATE TRIGGER IF NOT EXISTS listing_events_no_update BEFORE UPDATE ON listing_events
BEGIN SELECT RAISE(ABORT, 'the listing audit trail is append-only'); END;
CREATE TRIGGER IF NOT EXISTS listing_events_no_delete BEFORE DELETE ON listing_events
BEGIN SELECT RAISE(ABORT, 'the listing audit trail is append-only'); END;

CREATE TRIGGER IF NOT EXISTS synthetic_certifications_append_only BEFORE UPDATE ON synthetic_certifications
WHEN NEW.client_id IS NOT OLD.client_id OR NEW.certified_by IS NOT OLD.certified_by OR NEW.statement IS NOT OLD.statement
  OR NEW.certified_at IS NOT OLD.certified_at OR OLD.revoked_at IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'a certification can only be revoked'); END;
CREATE TRIGGER IF NOT EXISTS synthetic_certifications_no_delete BEFORE DELETE ON synthetic_certifications
BEGIN SELECT RAISE(ABORT, 'a certification can only be revoked'); END;

CREATE TRIGGER IF NOT EXISTS seller_approval_by_the_rooms_owner BEFORE INSERT ON listing_seller_approvals
WHEN NOT EXISTS (SELECT 1 FROM listings l JOIN users u ON u.client_id = l.client_id
                 WHERE l.id = NEW.listing_id AND u.id = NEW.user_id AND u.role = 'owner' AND u.active = 1)
  OR NOT EXISTS (SELECT 1 FROM listing_revisions r WHERE r.id = NEW.revision_id AND r.listing_id = NEW.listing_id
                 AND r.content_hash = NEW.content_hash AND r.public_json = NEW.disclosure_snapshot)
BEGIN SELECT RAISE(ABORT, 'a seller approval comes from an active owner of this room, for the exact revision shown'); END;

CREATE TRIGGER IF NOT EXISTS staff_approval_by_staff BEFORE INSERT ON listing_staff_approvals
WHEN NOT EXISTS (SELECT 1 FROM users u WHERE u.id = NEW.user_id AND u.role = 'staff' AND u.active = 1)
  OR NOT EXISTS (SELECT 1 FROM listing_revisions r WHERE r.id = NEW.revision_id AND r.listing_id = NEW.listing_id
                 AND r.content_hash = NEW.content_hash AND (r.created_by = NEW.user_id) = (NEW.self_approval = 1))
BEGIN SELECT RAISE(ABORT, 'a staff approval comes from active staff, for this revision, with self-approval recorded'); END;

CREATE TRIGGER IF NOT EXISTS seller_approvals_append_only BEFORE UPDATE ON listing_seller_approvals
WHEN NEW.listing_id IS NOT OLD.listing_id OR NEW.revision_id IS NOT OLD.revision_id OR NEW.content_hash IS NOT OLD.content_hash
  OR NEW.user_id IS NOT OLD.user_id OR NEW.disclosure_snapshot IS NOT OLD.disclosure_snapshot
  OR NEW.consent_text IS NOT OLD.consent_text OR NEW.approved_at IS NOT OLD.approved_at OR OLD.revoked_at IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'an approval can only be revoked'); END;
CREATE TRIGGER IF NOT EXISTS staff_approvals_append_only BEFORE UPDATE ON listing_staff_approvals
WHEN NEW.listing_id IS NOT OLD.listing_id OR NEW.revision_id IS NOT OLD.revision_id OR NEW.content_hash IS NOT OLD.content_hash
  OR NEW.user_id IS NOT OLD.user_id OR NEW.self_approval IS NOT OLD.self_approval OR NEW.approved_at IS NOT OLD.approved_at
  OR OLD.revoked_at IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'an approval can only be revoked'); END;
CREATE TRIGGER IF NOT EXISTS seller_approvals_no_delete BEFORE DELETE ON listing_seller_approvals
BEGIN SELECT RAISE(ABORT, 'an approval can only be revoked'); END;
CREATE TRIGGER IF NOT EXISTS staff_approvals_no_delete BEFORE DELETE ON listing_staff_approvals
BEGIN SELECT RAISE(ABORT, 'an approval can only be revoked'); END;
"""


def migrate(conn):
    """v7: additive. Creates the listing tables; backfills nothing and publishes no room."""
    conn.executescript(LISTING_SCHEMA)
    conn.commit()


# ------------------------------------------------------------------ small helpers

def _event(conn, action, *, listing_id=None, client_id=None, revision_id=None, actor_id=None, actor_role="system",
           content_hash=None, detail=None):
    conn.execute("""INSERT INTO listing_events (listing_id, client_id, revision_id, actor_id, actor_role, action,
                    content_hash, detail, at) VALUES (?,?,?,?,?,?,?,?,?)""",
                 (listing_id, client_id, revision_id, actor_id, actor_role, action, content_hash, detail, now()))


def money(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.0f}"


def _finite(value, label: str, *, lo=-1e10, hi=1e10) -> float:
    try:
        x = float(str(value).replace("$", "").replace(",", "").strip())
    except (TypeError, ValueError):
        raise ListingError(f"{label} must be a number.") from None
    if not math.isfinite(x) or not lo <= x <= hi:
        raise ListingError(f"{label} must be a number between {lo:,.0f} and {hi:,.0f}.")
    return round(x, 2)


def _user(conn, user_id, role):
    u = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not u or u["role"] != role or not u["active"] or u["disabled_at"]:
        raise ListingError(f"That needs an active {role} account.")
    return dict(u)


def _row(conn, sql, *args):
    r = conn.execute(sql, args).fetchone()
    return dict(r) if r else None


def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


# ------------------------------------------------------------------ the public projection (an allowlist)

def public_view(rev) -> dict:
    """What the public may see of a revision, built field by field. Nothing is copied wholesale: a new column
    on listing_revisions stays private until it is added here. The content hash is taken over this."""
    out = {"headline": rev["headline"], "summary": rev["summary"], "industry": rev["industry"],
           "region": rev["region"], "established": rev["established"], "metrics": {}}
    for m in METRICS:
        mode = rev[f"{m}_mode"]
        d = {"mode": mode, "display": rev[f"{m}_display"]}
        if mode == "exact":
            d.update(amount=rev[f"{m}_amount"], year=rev[f"{m}_year"], basis=rev[f"{m}_basis"])
        elif mode == "range":
            d.update(low=rev[f"{m}_low"], high=rev[f"{m}_high"], year=rev[f"{m}_year"], basis=rev[f"{m}_basis"])
        out["metrics"][m] = d
    return out


def content_hash(view: dict) -> str:
    return hashlib.sha256(_canonical(view).encode()).hexdigest()


# ------------------------------------------------------------------ certification

def active_certification(conn, client_id: int) -> dict | None:
    return _row(conn, "SELECT * FROM synthetic_certifications WHERE client_id=? AND revoked_at IS NULL "
                      "ORDER BY id DESC", client_id)


def certify_synthetic(conn, client_id: int, user_id: int) -> dict:
    """A staff member states, on the record, that the room is SYNTHETIC. The name containing SYNTHETIC is
    required (so a real client's room can't be certified by a slip) but is never enough by itself."""
    _user(conn, user_id, "staff")
    room = store.client(conn, client_id)
    if not room:
        raise ListingError("No such room.")
    if not room["is_synthetic"]:
        raise ListingError("Only a room marked SYNTHETIC can be certified. Real rooms can't have marketplace listings.")
    have = active_certification(conn, client_id)
    if have:
        return have
    cur = conn.execute("INSERT INTO synthetic_certifications (client_id, certified_by, statement, certified_at) VALUES (?,?,?,?)",
                       (client_id, user_id, CERT_STATEMENT, now()))
    _event(conn, "certified synthetic", client_id=client_id, actor_id=user_id, actor_role="staff",
           detail=f"certification {cur.lastrowid}")
    conn.commit()
    return _row(conn, "SELECT * FROM synthetic_certifications WHERE id=?", cur.lastrowid)


def revoke_certification(conn, client_id: int, user_id: int):
    """Revoking takes the room's listing off the marketplace immediately (the read predicate checks it)."""
    _user(conn, user_id, "staff")
    cert = active_certification(conn, client_id)
    if not cert:
        raise ListingError("That room has no current certification.")
    conn.execute("UPDATE synthetic_certifications SET revoked_at=?, revoked_by=? WHERE id=?", (now(), user_id, cert["id"]))
    for lst in conn.execute("SELECT id FROM listings WHERE client_id=? AND status NOT IN ('withdrawn')", (client_id,)).fetchall():
        conn.execute("UPDATE listings SET status='review_required' WHERE id=?", (lst["id"],))
        _event(conn, "certification revoked", listing_id=lst["id"], client_id=client_id, actor_id=user_id, actor_role="staff")
    conn.commit()


# ------------------------------------------------------------------ figures and revisions

def derive_figures(conn, client_id: int, as_of) -> dict:
    """The figures the room's own tie-out supports: revenue and SDE (accepted add-backs only) for the latest
    full year. Staff-side only: analysis.run may sync add-backs, so this is never called on a public request."""
    from . import analysis
    a = analysis.run(conn, client_id, as_of)
    out = {}
    year = a["latest"]
    if year and year in a["sde"]:
        row = a["sde"][year]
        out["sde"] = {"year": year, "amount": round(float(row["sde"]), 2)}
        if row.get("revenue") is not None:
            out["revenue"] = {"year": year, "amount": round(float(row["revenue"].value), 2)}
    return out


def _doc_snapshot(conn, client_id: int) -> dict:
    return {str(d["id"]): d["sha256"] for d in store.documents(conn, client_id)}


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_URL = re.compile(r"https?://|www\.", re.I)
_PHONE = re.compile(r"\(?\b\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b")
_ID_NUMBER = re.compile(r"\b\d{3}-\d{2}-\d{4}\b|\b\d{2}-\d{7}\b")
_GENERIC = {"owner", "demo", "staff", "test", "synthetic"}


def _banned_names(conn, client_id: int) -> list[str]:
    room = store.client(conn, client_id) or {}
    words = re.findall(r"[A-Za-z0-9&']+", re.sub(r"synthetic", "", room.get("name", ""), flags=re.I))
    banned = [" ".join(words[i:i + 2]) for i in range(len(words) - 1)] if len(words) > 1 else \
        [w for w in words if len(w) >= 4]
    for r in conn.execute("SELECT name FROM users WHERE client_id=?", (client_id,)).fetchall():
        name = re.sub(r"\(.*?\)", "", r["name"]).strip()
        banned.append(name)
        banned += [w for w in re.findall(r"[A-Za-z']+", name) if len(w) >= 4 and w.lower() not in _GENERIC]
    return [b for b in banned if b]


def blind_problems(conn, client_id: int, texts: list[str]) -> list[str]:
    """Defence in depth for the blind text (a person still reads it before anyone approves it): contact details,
    ID numbers, and the room's own name or its owners' names must not appear."""
    blob = "\n".join(texts)
    low = blob.lower()
    out = []
    if _EMAIL.search(blob):
        out.append("an email address")
    if _URL.search(blob):
        out.append("a web address")
    if _PHONE.search(blob):
        out.append("a phone number")
    if _ID_NUMBER.search(blob):
        out.append("an ID number")
    if any(b.lower() in low for b in _banned_names(conn, client_id)):
        out.append("the business's or an owner's name")
    return out


def _text(value, label, lo, hi) -> str:
    v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value or "")).strip()
    v = re.sub(r"[ \t]+", " ", v)
    if not lo <= len(v) <= hi:
        raise ListingError(f"{label} must be {lo} to {hi} characters.")
    return v


def _metric(m: str, spec: dict, derived: dict) -> dict:
    label = METRIC_LABELS[m].lower()
    mode = spec.get("mode") or "hidden"
    if mode not in MODES:
        raise ListingError(f"Choose exact, range or hidden for {label}.")
    src_kind = spec.get("source") or "entry"
    amount = year = None
    kind = None
    if src_kind == "derived":
        if mode != "hidden":
            if m not in derived:
                raise ListingError(f"This room's records don't support a figure for {label} yet.")
            amount, year, kind = derived[m]["amount"], derived[m]["year"], "derived"
    elif src_kind == "entry":
        kind = "synthetic_entry"
        if mode != "hidden":
            amount = _finite(spec.get("entry"), METRIC_LABELS[m], lo=0 if m == "revenue" else -1e10)
            year = int(_finite(spec.get("year"), f"The year for {label}", lo=1990, hi=2100))
    else:
        raise ListingError("Unknown figure source.")
    out = {f"{m}_mode": mode, f"{m}_amount": None, f"{m}_low": None, f"{m}_high": None, f"{m}_year": None,
           f"{m}_basis": None, f"{m}_source_amount": amount, f"{m}_source_kind": kind if amount is not None else None}
    if mode == "hidden":
        out[f"{m}_display"] = "Not disclosed"
        return out
    basis = (f"Derived from the {year} tie-out of the company's records (SYNTHETIC)" if kind == "derived"
             else "SYNTHETIC example figure")
    out[f"{m}_year"], out[f"{m}_basis"] = year, basis
    if mode == "exact":
        out[f"{m}_amount"] = amount
        out[f"{m}_display"] = money(amount)
    else:
        try:
            step = int(spec.get("band") or 0)
        except (TypeError, ValueError):
            step = 0
        if step not in BANDS:
            raise ListingError(f"Choose a range width for {label}.")
        low = math.floor(amount / step) * step
        out[f"{m}_low"], out[f"{m}_high"] = float(low), float(low + step)
        out[f"{m}_display"] = f"{money(low)} to {money(low + step)}"
    return out


def _build(conn, client_id: int, fields: dict, specs: dict, as_of) -> dict:
    cols = {
        "headline": _text(fields.get("headline"), "The headline", 8, 120),
        "summary": _text(fields.get("summary"), "The description", 40, 1500),
        "industry": _text(fields.get("industry"), "The industry", 2, 60),
        "region": _text(fields.get("region"), "The region", 2, 60),
    }
    est = str(fields.get("established") or "").strip()
    cols["established"] = int(_finite(est, "The year founded", lo=1800, hi=datetime.now().year)) if est else None
    problems = blind_problems(conn, client_id, [cols["headline"], cols["summary"], cols["industry"], cols["region"]])
    if problems:
        raise ListingError("The public text must stay blind, but it contains " + ", ".join(problems) + ".")
    wants_derived = any(s.get("source") == "derived" and s.get("mode") not in (None, "hidden") for s in specs.values())
    derived = derive_figures(conn, client_id, as_of) if wants_derived else {}
    for m in METRICS:
        cols.update(_metric(m, specs.get(m, {}), derived))
    canon = _canonical(public_view(cols))
    cols["public_json"] = canon
    cols["content_hash"] = hashlib.sha256(canon.encode()).hexdigest()
    cols["source_documents"] = _canonical(_doc_snapshot(conn, client_id))
    return cols


def _insert_revision(conn, listing_id: int, number: int, cols: dict, user_id: int) -> int:
    cols = dict(cols, listing_id=listing_id, revision=number, created_by=user_id, created_at=now())
    cur = conn.execute(f"INSERT INTO listing_revisions ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                       tuple(cols.values()))
    return cur.lastrowid


def create_listing(conn, client_id: int, user_id: int, fields: dict, specs: dict, as_of) -> dict:
    _user(conn, user_id, "staff")
    cert = active_certification(conn, client_id)
    if not cert:
        raise ListingError("Certify the room as SYNTHETIC first.")
    if listing_for_client(conn, client_id):
        raise ListingError("This room already has a listing.")
    cols = _build(conn, client_id, fields, specs, as_of)
    cur = conn.execute("""INSERT INTO listings (public_id, client_id, is_synthetic, synthetic_certification_id, current_revision,
                          created_by, created_at) VALUES (?,?,1,?,1,?,?)""",
                       (secrets.token_urlsafe(16), client_id, cert["id"], user_id, now()))
    lid = cur.lastrowid
    rid = _insert_revision(conn, lid, 1, cols, user_id)
    _event(conn, "created", listing_id=lid, client_id=client_id, revision_id=rid, actor_id=user_id, actor_role="staff",
           content_hash=cols["content_hash"])
    conn.commit()
    return listing_by_id(conn, lid)


def save_revision(conn, lid: int, user_id: int, fields: dict, specs: dict, as_of) -> dict:
    """An edit is a new revision. The listing drops back to draft and off the marketplace until it is approved again."""
    _user(conn, user_id, "staff")
    lst = listing_by_id(conn, lid)
    if not lst or lst["status"] == "withdrawn":
        raise ListingError("That listing is withdrawn.")
    cols = _build(conn, lst["client_id"], fields, specs, as_of)
    number = lst["current_revision"] + 1
    rid = _insert_revision(conn, lid, number, cols, user_id)
    conn.execute("UPDATE listings SET current_revision=?, status='draft', published_revision=NULL, recheck_due_at=NULL WHERE id=?",
                 (number, lid))
    _event(conn, "revised", listing_id=lid, client_id=lst["client_id"], revision_id=rid, actor_id=user_id, actor_role="staff",
           content_hash=cols["content_hash"])
    conn.commit()
    return listing_by_id(conn, lid)


# ------------------------------------------------------------------ reading staff-side records

def listing_by_id(conn, lid: int) -> dict | None:
    return _row(conn, "SELECT * FROM listings WHERE id=?", lid)


def listing_by_public_id(conn, pid: str) -> dict | None:
    if not valid_public_id(pid):
        return None
    return _row(conn, "SELECT * FROM listings WHERE public_id=?", pid)


def listing_for_client(conn, client_id: int) -> dict | None:
    return _row(conn, "SELECT * FROM listings WHERE client_id=? AND status<>'withdrawn' ORDER BY id DESC", client_id)


def all_listings(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("""SELECT l.*, c.name AS room_name, c.uid AS room_uid, r.headline
        FROM listings l JOIN clients c ON c.id=l.client_id
        JOIN listing_revisions r ON r.listing_id=l.id AND r.revision=l.current_revision ORDER BY l.id DESC""")]


def revision(conn, lid: int, number: int | None = None) -> dict | None:
    if number is None:
        return _row(conn, "SELECT r.* FROM listing_revisions r JOIN listings l ON l.id=r.listing_id AND r.revision=l.current_revision "
                          "WHERE l.id=?", lid)
    return _row(conn, "SELECT * FROM listing_revisions WHERE listing_id=? AND revision=?", lid, number)


def events(conn, lid: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT e.*, u.name AS actor FROM listing_events e LEFT JOIN users u ON u.id=e.actor_id WHERE e.listing_id=? ORDER BY e.id DESC", (lid,))]


def approvals(conn, lid: int, rev: dict) -> dict:
    seller = _row(conn, "SELECT a.*, u.name AS user_name FROM listing_seller_approvals a JOIN users u ON u.id=a.user_id "
                        "WHERE a.listing_id=? AND a.revision_id=? AND a.content_hash=? AND a.revoked_at IS NULL "
                        "ORDER BY a.id DESC", lid, rev["id"], rev["content_hash"])
    staff = _row(conn, "SELECT a.*, u.name AS user_name FROM listing_staff_approvals a JOIN users u ON u.id=a.user_id "
                       "WHERE a.listing_id=? AND a.revision_id=? AND a.content_hash=? AND a.revoked_at IS NULL "
                       "ORDER BY a.id DESC", lid, rev["id"], rev["content_hash"])
    flags = [dict(r) for r in conn.execute("SELECT * FROM listing_source_flags WHERE listing_id=? AND revision_id=? "
                                           "AND resolved_at IS NULL", (lid, rev["id"]))]
    return {"seller": seller, "staff": staff, "flags": flags}


# ------------------------------------------------------------------ the workflow

def submit_for_seller(conn, lid: int, user_id: int):
    _user(conn, user_id, "staff")
    lst = listing_by_id(conn, lid)
    if not lst or lst["status"] != "draft":
        raise ListingError("Only a draft can be sent to the seller.")
    if not conn.execute("SELECT 1 FROM users WHERE client_id=? AND role='owner' AND active=1", (lst["client_id"],)).fetchone():
        raise ListingError("This room has no active owner account to approve it.")
    rev = revision(conn, lid)
    conn.execute("UPDATE listings SET status='awaiting_seller' WHERE id=?", (lid,))
    _event(conn, "sent to seller", listing_id=lid, client_id=lst["client_id"], revision_id=rev["id"], actor_id=user_id,
           actor_role="staff", content_hash=rev["content_hash"])
    conn.commit()


def seller_approve(conn, client_id: int, user_id: int, shown_hash: str):
    """The seller approves the exact revision whose hash they were shown. The listing is found from THEIR room
    (never from an id in the request), and a revision that changed since they looked is refused."""
    u = _user(conn, user_id, "owner")
    if u["client_id"] != client_id:
        raise ListingError("That isn't your listing.")
    lst = listing_for_client(conn, client_id)
    if not lst or lst["status"] != "awaiting_seller":
        raise ListingError("There's nothing waiting for your approval.")
    rev = revision(conn, lst["id"])
    if not shown_hash or shown_hash != rev["content_hash"]:
        raise ListingError("The listing changed while you were reading it. Please read it again.")
    conn.execute("""INSERT INTO listing_seller_approvals (listing_id, revision_id, content_hash, user_id, disclosure_snapshot,
                    consent_id, consent_text, approved_at) VALUES (?,?,?,?,?,?,?,?)""",
                 (lst["id"], rev["id"], rev["content_hash"], user_id, rev["public_json"], CONSENT_ID, CONSENT_TEXT, now()))
    conn.execute("UPDATE listings SET status='awaiting_staff' WHERE id=?", (lst["id"],))
    _event(conn, "seller approved", listing_id=lst["id"], client_id=client_id, revision_id=rev["id"], actor_id=user_id,
           actor_role="owner", content_hash=rev["content_hash"])
    conn.commit()


def staff_approve(conn, lid: int, user_id: int):
    """The staff member who wrote the revision may also approve it, only because the room carries a current
    SYNTHETIC certification; the approval records that it was a self-approval."""
    _user(conn, user_id, "staff")
    lst = listing_by_id(conn, lid)
    if not lst or lst["status"] != "awaiting_staff":
        raise ListingError("The seller has to approve first.")
    cert = active_certification(conn, lst["client_id"])
    if not cert or cert["id"] != lst["synthetic_certification_id"]:
        raise ListingError("The room's SYNTHETIC certification is no longer current.")
    rev = revision(conn, lid)
    if not approvals(conn, lid, rev)["seller"]:
        raise ListingError("The seller's approval doesn't cover the current text.")
    conn.execute("""INSERT INTO listing_staff_approvals (listing_id, revision_id, content_hash, user_id, self_approval, approved_at)
                    VALUES (?,?,?,?,?,?)""", (lid, rev["id"], rev["content_hash"], user_id, int(rev["created_by"] == user_id), now()))
    conn.execute("UPDATE listings SET status='approved' WHERE id=?", (lid,))
    _event(conn, "staff approved", listing_id=lid, client_id=lst["client_id"], revision_id=rev["id"], actor_id=user_id,
           actor_role="staff", content_hash=rev["content_hash"], detail="self-approval" if rev["created_by"] == user_id else None)
    conn.commit()


def _due() -> str:
    return (datetime.now(timezone.utc) + timedelta(days=RECHECK_DAYS)).isoformat(timespec="seconds")


def check_sources(conn, lst: dict, rev: dict, as_of) -> list[tuple[str, str]]:
    """Compare the revision with its sources as they are now. Returns [(metric, reason)], empty when current."""
    found = []
    if _canonical(_doc_snapshot(conn, lst["client_id"])) != rev["source_documents"]:
        found.append(("documents", "evidence_changed"))
    wants = [m for m in METRICS if rev[f"{m}_source_kind"] == "derived" and rev[f"{m}_mode"] != "hidden"]
    if wants:
        derived = derive_figures(conn, lst["client_id"], as_of)
        for m in wants:
            if (m not in derived or derived[m]["year"] != rev[f"{m}_year"]
                    or not math.isclose(derived[m]["amount"], rev[f"{m}_source_amount"], abs_tol=0.005)):
                found.append((m, "figure_changed"))
    return found


def _open_flags(conn, lst, rev, found, who):
    for metric, reason in found:
        conn.execute("""INSERT OR IGNORE INTO listing_source_flags (listing_id, revision_id, metric, reason, opened_at, opened_by)
                        VALUES (?,?,?,?,?,?)""", (lst["id"], rev["id"], metric, reason, now(), who))


def publish(conn, lid: int, user_id: int, as_of):
    _user(conn, user_id, "staff")
    lst = listing_by_id(conn, lid)
    if not lst or lst["status"] != "approved":
        raise ListingError("Both approvals are needed before publishing.")
    rev = revision(conn, lid)
    cert = active_certification(conn, lst["client_id"])
    if not cert or cert["id"] != lst["synthetic_certification_id"]:
        raise ListingError("The room's SYNTHETIC certification is no longer current.")
    ap = approvals(conn, lid, rev)
    if not (ap["seller"] and ap["staff"]) or ap["flags"]:
        raise ListingError("Both approvals are needed, and no source flag may be open.")
    found = check_sources(conn, lst, rev, as_of)
    if found:
        _open_flags(conn, lst, rev, found, "publish check")
        conn.execute("UPDATE listings SET status='review_required' WHERE id=?", (lid,))
        _event(conn, "publish refused: sources changed", listing_id=lid, client_id=lst["client_id"], revision_id=rev["id"],
               actor_id=user_id, actor_role="staff", content_hash=rev["content_hash"])
        conn.commit()
        raise ListingError("The records behind this listing have changed since it was written. Edit it to refresh the figures.")
    stamp = now()
    conn.execute("""UPDATE listings SET status='published', published_revision=?, published_at=?, recheck_due_at=?,
                    last_rechecked_at=? WHERE id=?""", (rev["revision"], stamp, _due(), stamp, lid))
    _event(conn, "published", listing_id=lid, client_id=lst["client_id"], revision_id=rev["id"], actor_id=user_id,
           actor_role="staff", content_hash=rev["content_hash"])
    conn.commit()


def withdraw(conn, lid: int, actor_id: int, actor_role: str, reason: str = ""):
    lst = listing_by_id(conn, lid)
    if not lst or lst["status"] == "withdrawn":
        raise ListingError("That listing is already withdrawn.")
    if actor_role == "owner":
        if _user(conn, actor_id, "owner")["client_id"] != lst["client_id"]:
            raise ListingError("That isn't your listing.")
    else:
        _user(conn, actor_id, "staff")
    who = conn.execute("SELECT name FROM users WHERE id=?", (actor_id,)).fetchone()["name"]
    stamp = now()
    conn.execute("UPDATE listings SET status='withdrawn', withdrawn_at=?, withdrawn_by=?, published_revision=NULL WHERE id=?",
                 (stamp, who, lid))
    for table in ("listing_seller_approvals", "listing_staff_approvals"):
        conn.execute(f"UPDATE {table} SET revoked_at=?, revoked_reason='listing withdrawn' WHERE listing_id=? AND revoked_at IS NULL",
                     (stamp, lid))
    _event(conn, "withdrawn", listing_id=lid, client_id=lst["client_id"], actor_id=actor_id, actor_role=actor_role,
           detail=(reason or "")[:200] or None)
    conn.commit()


def recheck(conn, lid: int, user_id: int, as_of) -> list[tuple[str, str]]:
    """Staff re-verify the sources. Unchanged: the 7-day clock restarts. Changed: the listing leaves the marketplace
    (review_required) with a flag, until someone edits it and it is approved again."""
    _user(conn, user_id, "staff")
    return _recheck(conn, lid, user_id, "staff", as_of)


def _recheck(conn, lid, actor_id, role, as_of):
    lst = listing_by_id(conn, lid)
    if not lst or lst["status"] in ("withdrawn", "draft"):
        raise ListingError("Nothing to recheck.")
    rev = revision(conn, lid, lst["published_revision"] or lst["current_revision"])
    found = check_sources(conn, lst, rev, as_of)
    if found:
        _open_flags(conn, lst, rev, found, "recheck")
        conn.execute("UPDATE listings SET status='review_required' WHERE id=?", (lid,))
        _event(conn, "recheck: sources changed", listing_id=lid, client_id=lst["client_id"], revision_id=rev["id"],
               actor_id=actor_id, actor_role=role, content_hash=rev["content_hash"])
    else:
        if lst["status"] == "published":
            conn.execute("UPDATE listings SET last_rechecked_at=?, recheck_due_at=? WHERE id=?", (now(), _due(), lid))
        _event(conn, "recheck: sources unchanged", listing_id=lid, client_id=lst["client_id"], revision_id=rev["id"],
               actor_id=actor_id, actor_role=role, content_hash=rev["content_hash"])
    conn.commit()
    return found


def recheck_all(conn, as_of) -> dict:
    """For a scheduled job (flask recheck-listings): recheck every published listing. Not a request handler."""
    out = {"checked": 0, "flagged": 0}
    for r in conn.execute("SELECT id FROM listings WHERE status='published'").fetchall():
        out["checked"] += 1
        if _recheck(conn, r["id"], None, "system", as_of):
            out["flagged"] += 1
    return out


def flag(conn, lid: int, user_id: int, metric: str, reason: str):
    """Staff mark a figure as doubtful. The revision stays off the marketplace until a new one is approved."""
    u = _user(conn, user_id, "staff")
    lst = listing_by_id(conn, lid)
    if not lst or lst["status"] == "withdrawn":
        raise ListingError("That listing is withdrawn.")
    if metric not in METRICS and metric != "documents":
        raise ListingError("Unknown figure.")
    rev = revision(conn, lid, lst["published_revision"] or lst["current_revision"])
    _open_flags(conn, lst, rev, [(metric, _text(reason, "The reason", 3, 200))], u["name"])
    if lst["status"] == "published":
        conn.execute("UPDATE listings SET status='review_required' WHERE id=?", (lid,))
    _event(conn, "flagged", listing_id=lid, client_id=lst["client_id"], revision_id=rev["id"], actor_id=user_id,
           actor_role="staff", content_hash=rev["content_hash"], detail=metric)
    conn.commit()


# ------------------------------------------------------------------ the public side (read-only)

# Every public read repeats this. A listing that stops qualifying (an approver disabled, a flag, a revoked
# certification, a lapsed recheck) therefore vanishes on the very next request, with no job needed.
VISIBLE_FROM = """FROM listings l
    JOIN listing_revisions r ON r.listing_id = l.id AND r.revision = l.published_revision
    JOIN synthetic_certifications sc ON sc.id = l.synthetic_certification_id"""
VISIBLE_WHERE = """l.status = 'published' AND l.is_synthetic = 1 AND l.recheck_due_at > :now
    AND sc.revoked_at IS NULL AND sc.client_id = l.client_id
    AND EXISTS (SELECT 1 FROM listing_seller_approvals a JOIN users u ON u.id = a.user_id
                WHERE a.listing_id = l.id AND a.revision_id = r.id AND a.content_hash = r.content_hash AND a.revoked_at IS NULL
                  AND u.role = 'owner' AND u.client_id = l.client_id AND u.active = 1 AND u.disabled_at IS NULL)
    AND EXISTS (SELECT 1 FROM listing_staff_approvals a JOIN users u ON u.id = a.user_id
                WHERE a.listing_id = l.id AND a.revision_id = r.id AND a.content_hash = r.content_hash AND a.revoked_at IS NULL
                  AND u.role = 'staff' AND u.active = 1 AND u.disabled_at IS NULL)
    AND NOT EXISTS (SELECT 1 FROM listing_source_flags f WHERE f.listing_id = l.id AND f.revision_id = r.id AND f.resolved_at IS NULL)"""


def _still_publishable(conn, row) -> bool:
    """Checks SQL can't do. The displayed text must still be the approved text, and the room's documents must be
    the ones the figures came from (a changed document set hides the listing until staff recheck it)."""
    canon = _canonical(public_view(row))
    if canon != row["public_json"] or hashlib.sha256(canon.encode()).hexdigest() != row["content_hash"]:
        return False
    return _canonical(_doc_snapshot(conn, row["client_id"])) == row["source_documents"]


def _public(row) -> dict:
    """The one place a visible row becomes a public dict: public_id, the allowlisted view, the publish date."""
    d = public_view(row)
    d["public_id"] = row["public_id"]
    d["published_at"] = row["published_at"]
    return d


def _key(m: str) -> str:
    return f"CASE r.{m}_mode WHEN 'exact' THEN r.{m}_amount WHEN 'range' THEN (r.{m}_low + r.{m}_high) / 2.0 END"


SORTS = {
    "newest": ("Newest", "l.published_at DESC, l.id DESC"),
    "revenue_desc": ("Revenue, high to low", f"({_key('revenue')}) IS NULL, {_key('revenue')} DESC, l.published_at DESC"),
    "revenue_asc": ("Revenue, low to high", f"({_key('revenue')}) IS NULL, {_key('revenue')} ASC, l.published_at DESC"),
    "sde_desc": ("SDE, high to low", f"({_key('sde')}) IS NULL, {_key('sde')} DESC, l.published_at DESC"),
    "sde_asc": ("SDE, low to high", f"({_key('sde')}) IS NULL, {_key('sde')} ASC, l.published_at DESC"),
    "industry": ("Industry, A to Z", "r.industry COLLATE NOCASE ASC, l.published_at DESC"),
}
MAX_RESULTS = 100


def _like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def search(conn, *, q: str = "", industry: str = "", region: str = "", minimums: dict | None = None,
           maximums: dict | None = None, sort: str = "newest", at: str | None = None) -> list[dict]:
    """The marketplace. A range is compared by overlap with its two public bounds (never by the figure behind it);
    a hidden metric never matches a filter on it, and sorts after every disclosed one."""
    params: dict = {"now": at or now()}
    where = [VISIBLE_WHERE]
    for i, term in enumerate(t[:40] for t in (q or "").split()[:5]):
        params[f"q{i}"] = _like(term)
        where.append(f"(r.headline LIKE :q{i} ESCAPE '\\' OR r.summary LIKE :q{i} ESCAPE '\\' "
                     f"OR r.industry LIKE :q{i} ESCAPE '\\' OR r.region LIKE :q{i} ESCAPE '\\')")
    if industry:
        params["industry"] = industry
        where.append("r.industry = :industry COLLATE NOCASE")
    if region:
        params["region"] = region
        where.append("r.region = :region COLLATE NOCASE")
    for m in METRICS:
        lo, hi = (minimums or {}).get(m), (maximums or {}).get(m)
        if lo is not None:
            params[f"{m}_min"] = lo
            where.append(f"((r.{m}_mode = 'exact' AND r.{m}_amount >= :{m}_min) "
                         f"OR (r.{m}_mode = 'range' AND r.{m}_high >= :{m}_min))")
        if hi is not None:
            params[f"{m}_max"] = hi
            where.append(f"((r.{m}_mode = 'exact' AND r.{m}_amount <= :{m}_max) "
                         f"OR (r.{m}_mode = 'range' AND r.{m}_low <= :{m}_max))")
    order = SORTS.get(sort, SORTS["newest"])[1]
    rows = conn.execute(f"SELECT l.public_id, l.client_id, l.published_at, r.* {VISIBLE_FROM} WHERE " + " AND ".join(where)
                        + f" ORDER BY {order} LIMIT 500", params).fetchall()
    out = []
    for r in rows:
        if _still_publishable(conn, r):
            out.append(_public(r))
        if len(out) >= MAX_RESULTS:
            break
    return out


def facets(conn, at: str | None = None) -> dict:
    """The industries and regions of the listings visible right now, for the filter menus."""
    rows = search(conn, at=at)
    return {"industry": sorted({r["industry"] for r in rows}, key=str.lower),
            "region": sorted({r["region"] for r in rows}, key=str.lower)}


def public_listing(conn, pid: str, at: str | None = None) -> dict | None:
    """One visible listing, or None. A malformed id never reaches the database."""
    if not valid_public_id(pid):
        return None
    row = conn.execute(f"SELECT l.public_id, l.client_id, l.published_at, r.* {VISIBLE_FROM} "
                       f"WHERE l.public_id = :pid AND {VISIBLE_WHERE}", {"pid": pid, "now": at or now()}).fetchone()
    if not row or not _still_publishable(conn, row):
        return None
    return _public(row)
