"""Marketplace listings: disclosure modes, the publish gates, confidentiality, and the public read path.
Every business here is SYNTHETIC. Run:  python -m pytest tools/tests/test_listings.py -q"""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

from intake import auth, config, demo, listings as L, portal_db, store   # noqa: E402

PW = "correct-horse-battery"
BODY = ("A long-running residential maintenance business with recurring contracts across the region. "
        "The owner is retiring and wants a steady handover.")


def _app(tmp_path):
    from intake.web import create_app
    s = config.Settings(secret_key="test-secret", demo_mode=True, demo_allow_uploads=False, data_dir=tmp_path, port=0,
                        admin_password=None, database_url=None, secure_cookies=False,
                        demo_staff_password=PW, demo_owner_password=PW)
    app = create_app(tmp_path / "intake.db", settings=s)
    app.config["CSRF_ENABLED"] = False
    return app


class World:
    def __init__(self, tmp_path):
        self.app = _app(tmp_path)
        self.conn = store.connect(tmp_path / "intake.db")
        self.room = next(c for c in store.clients(self.conn) if c["name"] == demo.ROOM_NAME)["id"]
        self.staff = portal_db.user_by_email(self.conn, demo.DEMO_STAFF[0])["id"]
        self.owner = portal_db.user_by_email(self.conn, demo.DEMO_OWNER[0])["id"]
        self.asof = demo.as_of()

    def login(self, email):
        c = self.app.test_client()
        assert c.post("/login", data={"email": email, "password": PW}).status_code == 302
        return c

    def other_room(self, name="SYNTHETIC Other Co", email="other.owner@example.test"):
        cid = store.add_client(self.conn, name, "setup")
        uid = portal_db.create_user(self.conn, email, "Other Owner", "owner", auth.hash_password(PW), client_id=cid)
        return cid, uid

    def make(self, cid=None, specs=None, **fields):
        cid = cid or self.room
        if not L.active_certification(self.conn, cid):
            L.certify_synthetic(self.conn, cid, self.staff)
        f = dict(headline="Established regional service company", summary=BODY, industry="Landscaping",
                 region="Virginia", established="2004")
        f.update(fields)
        specs = specs or {"revenue": {"mode": "range", "source": "derived", "band": 250000},
                          "sde": {"mode": "exact", "source": "derived"}}
        return L.create_listing(self.conn, cid, self.staff, f, specs, self.asof)

    def approve_all(self, lst, owner=None):
        L.submit_for_seller(self.conn, lst["id"], self.staff)
        L.seller_approve(self.conn, lst["client_id"], owner or self.owner, L.revision(self.conn, lst["id"])["content_hash"])
        L.staff_approve(self.conn, lst["id"], self.staff)

    def publish(self, lst, owner=None):
        self.approve_all(lst, owner)
        L.publish(self.conn, lst["id"], self.staff, self.asof)
        return lst


@pytest.fixture
def w(tmp_path):
    return World(tmp_path)


def test_migration_is_additive_and_nothing_starts_published(w):
    assert w.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == str(store.SCHEMA_VERSION)
    assert w.conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0
    assert L.search(w.conn) == []
    L.migrate(w.conn)                                             # idempotent
    assert L.search(w.conn) == []


def test_a_name_containing_synthetic_is_not_a_certification(w):
    assert store.client(w.conn, w.room)["name"].startswith("SYNTHETIC")
    with pytest.raises((L.ListingError, sqlite3.IntegrityError)):
        L.create_listing(w.conn, w.room, w.staff, dict(headline="Headline here", summary=BODY, industry="X", region="Y",
                         established=""), {}, w.asof)
    assert w.conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0


def test_exact_range_and_hidden_modes(w):
    lst = w.publish(w.make(specs={"revenue": {"mode": "range", "source": "derived", "band": 250000},
                                  "sde": {"mode": "hidden", "source": "derived"}}))
    v = L.public_listing(w.conn, lst["public_id"], None)
    rev, sde = v["metrics"]["revenue"], v["metrics"]["sde"]
    assert rev["mode"] == "range" and rev["low"] <= 1202600 <= rev["high"] and rev["high"] - rev["low"] == 250000
    assert "amount" not in rev and sde["mode"] == "hidden" and "amount" not in sde
    html = w.app.test_client().get(f"/marketplace/{lst['public_id']}").get_data(as_text=True)
    assert "1,202,600" not in html and "346,300" not in html      # neither the exact revenue nor the hidden SDE


def test_publish_needs_both_approvals_and_a_stale_hash_is_refused(w):
    lst = w.make()
    L.submit_for_seller(w.conn, lst["id"], w.staff)
    with pytest.raises((L.ListingError, sqlite3.IntegrityError)):
        L.publish(w.conn, lst["id"], w.staff, w.asof)
    with pytest.raises(L.ListingError):
        L.seller_approve(w.conn, w.room, w.owner, "0" * 64)
    L.seller_approve(w.conn, w.room, w.owner, L.revision(w.conn, lst["id"])["content_hash"])
    with pytest.raises((L.ListingError, sqlite3.IntegrityError)):
        L.publish(w.conn, lst["id"], w.staff, w.asof)
    assert L.search(w.conn) == []
    L.staff_approve(w.conn, lst["id"], w.staff)
    L.publish(w.conn, lst["id"], w.staff, w.asof)
    assert len(L.search(w.conn)) == 1
    ap = L.approvals(w.conn, lst["id"], L.revision(w.conn, lst["id"]))
    assert ap["staff"]["self_approval"]                          # allowed only under the SYNTHETIC certification


def test_an_edit_unpublishes_and_needs_fresh_approvals(w):
    lst = w.publish(w.make())
    L.save_revision(w.conn, lst["id"], w.staff, dict(headline="A changed headline", summary=BODY, industry="Landscaping",
                    region="Virginia", established="2004"), {"sde": {"mode": "exact", "source": "derived"}}, w.asof)
    assert L.search(w.conn) == []
    assert L.listing_by_id(w.conn, lst["id"])["status"] == "draft"


def test_withdrawn_is_final_and_hidden_at_once(w):
    lst = w.publish(w.make())
    L.withdraw(w.conn, lst["id"], w.staff, "staff", "test")
    assert L.search(w.conn) == [] and L.public_listing(w.conn, lst["public_id"]) is None
    with pytest.raises((L.ListingError, sqlite3.IntegrityError)):
        L.publish(w.conn, lst["id"], w.staff, w.asof)
    assert w.app.test_client().get(f"/marketplace/{lst['public_id']}").status_code == 404


def test_the_seven_day_ceiling_hides_a_listing_until_rechecked(w):
    lst = w.publish(w.make())
    assert L.public_listing(w.conn, lst["public_id"]) is not None
    assert L.public_listing(w.conn, lst["public_id"], at="2999-01-01T00:00:00+00:00") is None


def test_a_changed_document_set_hides_the_listing(w):
    lst = w.publish(w.make())
    w.conn.execute("UPDATE documents SET sha256='changed-after-approval' WHERE id=(SELECT MIN(id) FROM documents WHERE client_id=?)",
                   (w.room,))
    w.conn.commit()
    assert L.public_listing(w.conn, lst["public_id"]) is None


def test_revisions_and_events_are_immutable(w):
    lst = w.make()
    for sql in ("UPDATE listing_revisions SET headline='x'", "DELETE FROM listing_revisions",
                "UPDATE listing_events SET action='x'", "DELETE FROM listing_events", "DELETE FROM listings"):
        with pytest.raises(sqlite3.DatabaseError):
            w.conn.execute(sql)
    assert lst["status"] == "draft"


def test_search_filters_and_sorts_with_hidden_and_range_metrics(w):
    a = w.publish(w.make(headline="Lawn company one", industry="Landscaping", region="Virginia"))
    cid, uid = w.other_room()
    b = w.publish(w.make(cid, specs={"revenue": {"mode": "hidden", "source": "entry"},
                                     "sde": {"mode": "exact", "source": "entry", "entry": "90000", "year": "2025"}},
                         headline="Dental practice two", industry="Dental", region="Ohio"), owner=uid)
    assert {r["public_id"] for r in L.search(w.conn)} == {a["public_id"], b["public_id"]}
    assert [r["public_id"] for r in L.search(w.conn, industry="dental")] == [b["public_id"]]
    assert [r["public_id"] for r in L.search(w.conn, region="Virginia")] == [a["public_id"]]
    assert [r["public_id"] for r in L.search(w.conn, minimums={"revenue": 1_000_000})] == [a["public_id"]]   # hidden never matches
    assert L.search(w.conn, minimums={"sde": 10 ** 9}) == []
    assert [r["public_id"] for r in L.search(w.conn, maximums={"sde": 100_000})] == [b["public_id"]]
    assert [r["public_id"] for r in L.search(w.conn, q="dental")] == [b["public_id"]]
    assert len(L.search(w.conn, q="%")) == 0


def test_the_public_pages_leak_nothing_private(w):
    lst = w.publish(w.make())
    c = w.app.test_client()
    pages = [c.get("/marketplace"), c.get(f"/marketplace/{lst['public_id']}")]
    for r in pages:
        assert r.status_code == 200
        text = r.get_data(as_text=True)
        for secret in ("Hollins", "Creek", demo.DEMO_OWNER[0], demo.DEMO_STAFF[0], L.revision(w.conn, lst["id"])["content_hash"]):
            assert secret not in text
        assert "no-store" in r.headers["Cache-Control"] and "noindex" in r.headers["X-Robots-Tag"]
        assert r.headers["Referrer-Policy"] == "no-referrer"
        assert re.search(r"SYNTHETIC", text)
        assert not re.search(r"\b(audit|compilation)\b", text, re.I)


def test_an_empty_marketplace_doesnt_blame_filters_nobody_set(w):
    """Repro 2026-11-30, hosted demo: no listings, no filters, and the page said "No listings match. Try fewer filters." """
    c = w.app.test_client()
    bare = c.get("/marketplace").get_data(as_text=True)
    # Main's empty state (merged after this repro) says the same thing in its own words: with nothing published, no page
    # blames the visitor's filters, filtered or not.
    assert "No published listings yet" in bare and "match your filters" not in bare and "Clear filters" not in bare
    for url in ("/marketplace?q=SYNTHETIC-nothing", "/marketplace?industry=HVAC", "/marketplace?revenue_min=1"):
        filtered = c.get(url).get_data(as_text=True)
        assert "No published listings yet" in filtered and "match your filters" not in filtered


def test_public_reads_write_nothing_and_missing_ids_404(w):
    lst = w.publish(w.make())
    c = w.app.test_client()
    before = w.conn.total_changes
    n_events = w.conn.execute("SELECT COUNT(*) FROM listing_events").fetchone()[0]
    c.get("/marketplace?q=lawn&sort=newest")
    c.get(f"/marketplace/{lst['public_id']}")
    for bad in ("1", "nope", "x" * 300, "%00", "' OR 1=1 --"):
        r = c.get(f"/marketplace/{bad}")
        assert r.status_code == 404 and "no-store" in r.headers["Cache-Control"]
    assert w.conn.execute("SELECT COUNT(*) FROM listing_events").fetchone()[0] == n_events
    assert w.conn.total_changes == before


def test_the_public_page_is_rate_limited(w):
    c = w.app.test_client()
    codes = [c.get("/marketplace/not-a-real-listing").status_code for _ in range(40)]
    assert 404 in codes and 429 in codes
    assert codes.index(429) > 0
    r = c.get("/marketplace/not-a-real-listing")
    assert r.status_code == 429 and r.headers.get("Retry-After") and "no-store" in r.headers["Cache-Control"]


def test_staff_flow_over_http_and_confirm_is_required(w):
    staff = w.login(demo.DEMO_STAFF[0])
    assert staff.post(f"/staff/marketplace/certify/{store.client(w.conn, w.room)['uid']}", data={}).status_code in (302, 400, 409)
    assert L.active_certification(w.conn, w.room) is None        # no confirm box, no certification
    uid = store.client(w.conn, w.room)["uid"]
    staff.post(f"/staff/marketplace/certify/{uid}", data={"confirm": "yes"})
    assert L.active_certification(w.conn, w.room)
    r = staff.post(f"/staff/marketplace/new/{uid}", data={
        "headline": "Established regional service company", "summary": BODY, "industry": "Landscaping", "region": "Virginia",
        "established": "2004", "revenue_mode": "range", "revenue_source": "derived", "revenue_band": "250000",
        "sde_mode": "exact", "sde_source": "derived"})
    assert r.status_code == 302
    lst = L.listing_for_client(w.conn, w.room)
    assert lst and lst["status"] == "draft"
    pid = lst["public_id"]
    assert staff.get(f"/staff/marketplace/{pid}").status_code == 200
    staff.post(f"/staff/marketplace/{pid}/submit")
    owner = w.login(demo.DEMO_OWNER[0])
    page = owner.get("/portal/marketplace").get_data(as_text=True)
    assert "Approve this listing" in page and "Hollins" not in page.split("<article")[1].split("</article>")[0]
    owner.post("/portal/marketplace/approve", data={"consent": "yes", "shown_hash": "0" * 64})
    assert L.listing_by_id(w.conn, lst["id"])["status"] == "awaiting_seller"
    owner.post("/portal/marketplace/approve", data={"consent": "yes", "shown_hash": L.revision(w.conn, lst["id"])["content_hash"]})
    staff.post(f"/staff/marketplace/{pid}/approve", data={})      # no confirm: nothing happens
    assert L.listing_by_id(w.conn, lst["id"])["status"] == "awaiting_staff"
    staff.post(f"/staff/marketplace/{pid}/approve", data={"confirm": "yes"})
    staff.post(f"/staff/marketplace/{pid}/publish", data={})
    assert L.listing_by_id(w.conn, lst["id"])["status"] == "approved"
    staff.post(f"/staff/marketplace/{pid}/publish", data={"confirm": "yes"})
    assert L.listing_by_id(w.conn, lst["id"])["status"] == "published"
    assert w.app.test_client().get(f"/marketplace/{pid}").status_code == 200
    owner.post("/portal/marketplace/withdraw", data={"confirm": "yes"})
    assert w.app.test_client().get(f"/marketplace/{pid}").status_code == 404


def test_owners_cannot_reach_another_rooms_listing_or_staff_pages(w):
    lst = w.make()
    cid, uid = w.other_room()
    other = w.login("other.owner@example.test")
    assert "no listing" in other.get("/portal/marketplace").get_data(as_text=True).lower()
    assert other.get(f"/staff/marketplace/{lst['public_id']}").status_code in (403, 404)
    assert other.get("/staff/marketplace").status_code in (403, 404)
    other.post("/portal/marketplace/approve", data={"consent": "yes", "shown_hash": "0" * 64})
    other.post("/portal/marketplace/withdraw", data={"confirm": "yes"})
    assert L.listing_by_id(w.conn, lst["id"])["status"] == "draft"


def test_anonymous_cannot_use_staff_or_owner_marketplace_routes(w):
    c = w.app.test_client()
    for path in ("/staff/marketplace", "/portal/marketplace"):
        assert c.get(path).status_code in (302, 401, 403)
    assert c.post("/portal/marketplace/approve", data={}).status_code in (302, 401, 403)


def test_synthetic_seed_publishes_several_businesses_once(w):
    from intake import listings_demo
    assert listings_demo.seed(w.conn) == 4
    assert listings_demo.seed(w.conn) == 0                       # idempotent
    rows = L.search(w.conn)
    assert len(rows) == 4 and len({r["industry"] for r in rows}) == 4
    owner = portal_db.user_by_email(w.conn, "synthetic.riverbend@example.test")
    c = w.app.test_client()
    assert c.post("/login", data={"email": owner["email"], "password": PW}).status_code != 302   # nobody knows this password
    html = c.get("/marketplace?industry=Dental").get_data(as_text=True)
    assert "single-location dental practice" in html and "regional landscaping company" not in html
    assert "SYNTHETIC" in html
