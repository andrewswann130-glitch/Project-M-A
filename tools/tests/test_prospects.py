"""The inquiry queue: who can see whom, retries that don't duplicate, milestones read from records.
SYNTHETIC inquiries and rooms only."""
from __future__ import annotations

import base64
import re
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import config, inquiries, portal_db, store  # noqa: E402
from intake.web import create_app  # noqa: E402

PW = "SYNTHETIC-prospects-pw"
ADMIN = {"Authorization": "Basic " + base64.b64encode(b"admin:SYNTHETIC-admin-pw").decode()}


def _app(demo=True, admin="SYNTHETIC-admin-pw"):
    d = Path(tempfile.mkdtemp(prefix="prospects_"))
    cfg = config.Settings(secret_key="test-only", demo_mode=demo, demo_allow_uploads=False, data_dir=d, port=0, admin_password=admin,
                          database_url=None, secure_cookies=False, demo_staff_password=PW, demo_owner_password=PW)
    app = create_app(d / "intake.db", settings=cfg)
    app.config["CSRF_ENABLED"] = False
    conn = store.connect(d / "intake.db")
    if not demo:
        from intake import auth
        portal_db.create_user(conn, "staff@example.com", "SYNTHETIC Staff", "staff", auth.hash_password(PW))
        cid = store.add_client(conn, "SYNTHETIC Room", "t")
        portal_db.create_user(conn, "owner@example.com", "SYNTHETIC Owner", "owner", auth.hash_password(PW), client_id=cid)
    return app, conn


def _login(app, email):
    c = app.test_client()
    assert c.post("/login", data={"email": email, "password": PW}).status_code == 302
    return c


def _staff(app, demo=True):
    return _login(app, "demo-staff@tieout.example" if demo else "staff@example.com")


def _inquiry(app, name="SYNTHETIC Prospect", email="prospect@example.com", test=True) -> int:
    data = {"name": name, "email": email, "role": "owner", "revenue_band": "1m_3m", "message": "SYNTHETIC note"}
    if test:
        data["is_test"] = "1"
    assert app.test_client().post("/request", data=data).status_code == 302
    return max(r["id"] for r in _rows(app, test))


def _rows(app, test):
    return app.leads.list(is_test=test)


def _qualify(staff, iid):
    return staff.post(f"/pipeline/{iid}", data={"stage": "qualified", "assigned_to": "Demo Staff"}, follow_redirects=True)


def test_visitors_and_owners_cannot_see_the_queue():
    app, conn = _app(demo=False)
    iid = _inquiry(app)
    anon = app.test_client()
    assert anon.get("/pipeline").status_code == 401 and anon.get(f"/pipeline/{iid}").status_code == 401
    assert anon.post(f"/pipeline/{iid}", data={"stage": "closed"}).status_code == 401
    owner = _login(app, "owner@example.com")
    for url in ("/pipeline", f"/pipeline/{iid}", "/pipeline/results"):
        assert owner.get(url).status_code == 403
    assert owner.post(f"/pipeline/{iid}", data={"stage": "closed", "closed_reason": "x"}).status_code == 403
    assert owner.post(f"/pipeline/{iid}/room", data={"room_name": "SYNTHETIC x"}).status_code == 403
    assert anon.get("/pipeline", headers={"Authorization": "Basic " + base64.b64encode(b"a:wrong").decode()}).status_code == 401


def test_the_published_demo_login_never_shows_a_real_prospect():
    app, conn = _app(demo=True)
    real = _inquiry(app, "REAL-PERSON-NAME", "real@realdomain.test".replace(".test", ".co"), test=False)
    test = _inquiry(app)
    staff = _staff(app)
    assert b"REAL-PERSON-NAME" not in staff.get("/pipeline").data
    assert staff.get(f"/pipeline/{real}").status_code == 404
    assert staff.post(f"/pipeline/{real}", data={"stage": "closed", "closed_reason": "x"}).status_code == 404
    assert b"SYNTHETIC Prospect" in staff.get("/pipeline").data and staff.get(f"/pipeline/{test}").status_code == 200
    page = staff.get("/pipeline/results").get_data(as_text=True)
    assert re.search(r"Real inquiries</td><td class=\"num\">0", page)
    assert b"REAL-PERSON-NAME" in app.test_client().get("/pipeline", headers=ADMIN).data


def test_no_admin_password_and_no_login_means_no_queue():
    app, _ = _app(demo=True, admin=None)
    assert app.test_client().get("/pipeline").status_code == 302


def test_test_inquiries_stay_out_of_business_counts():
    app, conn = _app(demo=False)
    _inquiry(app)
    _inquiry(app, "SYNTHETIC Real-Flagged", "someone@realdomain.co", test=False)
    page = _staff(app, demo=False).get("/pipeline/results").get_data(as_text=True)
    assert re.search(r"Real inquiries</td><td class=\"num\">1", page) and "1 test submission excluded" in page
    assert re.search(r"New</td><td class=\"num\">1", page)


def test_closing_needs_a_reason_and_saved_fields_stick():
    app, conn = _app()
    iid = _inquiry(app)
    staff = _staff(app)
    staff.post(f"/pipeline/{iid}", data={"stage": "closed"})
    assert app.leads.get(iid)["stage"] == "new"
    staff.post(f"/pipeline/{iid}", data={"stage": "contacting", "next_action": "SYNTHETIC call", "follow_up_on": "2026-12-01", "q_reason": "SYNTHETIC retiring"})
    row = app.leads.get(iid)
    assert row["stage"] == "contacting" and row["next_action"] == "SYNTHETIC call" and row["q_reason"] == "SYNTHETIC retiring"
    staff.post(f"/pipeline/{iid}", data={"stage": "closed", "closed_reason": "SYNTHETIC not a fit"})
    assert app.leads.get(iid)["stage"] == "closed"


def test_generating_a_draft_never_records_a_contact():
    app, conn = _app()
    iid = _inquiry(app)
    staff = _staff(app)
    page = staff.get(f"/pipeline/{iid}").get_data(as_text=True)
    assert "Not sent" in page and "Hi SYNTHETIC" in page
    assert app.leads.get(iid)["last_contact_on"] is None and "Not yet" in page
    body = " ".join(d["body"] for d in inquiries.drafts(app.leads.get(iid), "SYNTHETIC Staff"))
    assert "3,500" not in body and "please don't send" in body.lower()
    assert not re.search(r"\$\d|\bwithin \d|\b\d+ (business )?days\b", body)
    staff.post(f"/pipeline/{iid}/contact", data={"last_contact_on": "not-a-date"})
    assert app.leads.get(iid)["last_contact_on"] is None
    staff.post(f"/pipeline/{iid}/contact", data={"last_contact_on": "2026-11-05"})
    assert app.leads.get(iid)["last_contact_on"] == "2026-11-05"


def test_room_needs_qualification_and_retrying_creates_nothing_new():
    app, conn = _app()
    iid = _inquiry(app)
    staff = _staff(app)
    n = len(store.clients(conn))
    staff.post(f"/pipeline/{iid}/room", data={"room_name": "SYNTHETIC Too Early"})
    assert len(store.clients(conn)) == n and app.leads.get(iid)["room_uid"] is None
    _qualify(staff, iid)
    staff.post(f"/pipeline/{iid}/room", data={"room_name": "Not marked"})
    assert len(store.clients(conn)) == n
    for _ in range(3):
        staff.post(f"/pipeline/{iid}/room", data={"room_name": "SYNTHETIC Prospect Room"})
    assert len(store.clients(conn)) == n + 1 and app.leads.get(iid)["room_uid"]


def test_a_room_belongs_to_one_inquiry_and_real_never_meets_synthetic():
    app, conn = _app()
    a, b = _inquiry(app), _inquiry(app, "SYNTHETIC Second")
    staff = _staff(app)
    _qualify(staff, a), _qualify(staff, b)
    staff.post(f"/pipeline/{a}/room", data={"room_name": "SYNTHETIC Linked"})
    uid = app.leads.get(a)["room_uid"]
    staff.post(f"/pipeline/{b}/room", data={"room_uid": uid})
    assert app.leads.get(b)["room_uid"] is None
    staff.post(f"/pipeline/{b}/room", data={"room_uid": "no-such-room"})
    assert app.leads.get(b)["room_uid"] is None


def test_real_onboarding_stays_closed_until_the_real_client_deployment_is_ready():
    app, conn = _app(demo=True)
    real = _inquiry(app, "SYNTHETIC RealFlag", "x@realdomain.co", test=False)
    admin = app.test_client()
    n = len(store.clients(conn))
    admin.post(f"/pipeline/{real}", data={"stage": "qualified"}, headers=ADMIN)
    r = admin.post(f"/pipeline/{real}/room", data={"room_name": "Some Real Business"}, headers=ADMIN, follow_redirects=True)
    assert len(store.clients(conn)) == n and app.leads.get(real)["room_uid"] is None
    assert b"real-client deployment" in r.data


def test_milestones_come_from_the_room_and_engaged_needs_a_signed_letter():
    app, conn = _app()
    iid = _inquiry(app)
    staff = _staff(app)
    _qualify(staff, iid)
    staff.post(f"/pipeline/{iid}/room", data={"room_name": "SYNTHETIC Milestones"})
    uid = app.leads.get(iid)["room_uid"]
    c = next(x for x in store.clients(conn) if x["uid"] == uid)
    page = staff.get(f"/pipeline/{iid}").get_data(as_text=True)
    assert "Not yet:</span></span><span>Engagement letter signed" in page and "Done:</span></span><span>Room created" in page
    staff.post(f"/pipeline/{iid}", data={"stage": "engaged"})
    assert app.leads.get(iid)["stage"] == "qualified"
    store.save_engagement(conn, c["id"], "t", "2026-11-01", "SYNTHETIC", "2026-11-02", 1000.0)
    page = staff.get(f"/pipeline/{iid}").get_data(as_text=True)
    assert "Done:</span></span><span>Engagement letter signed" in page and "Done:</span></span><span>NDA signed" in page
    assert "Not yet:</span></span><span>First records received" in page
    staff.post(f"/pipeline/{iid}", data={"stage": "engaged"})
    assert app.leads.get(iid)["stage"] == "engaged"


def test_existing_inquiry_tables_gain_the_new_columns_and_keep_their_rows():
    import sqlite3
    from intake import inquiries
    d = Path(tempfile.mkdtemp(prefix="prospects_old_"))
    c = sqlite3.connect(d / "inquiries.db")
    c.execute(inquiries.SCHEMA.format(pk="INTEGER PRIMARY KEY"))
    c.execute("INSERT INTO inquiries (created_at, name, email, role, revenue_band, is_test) VALUES ('2026-10-01T00:00:00+00:00', 'SYNTHETIC Old', 'o@example.com', 'owner', '1m_3m', 1)")
    c.commit()
    c.close()
    store_ = inquiries.Store(None, d)
    rows = store_.list(is_test=True)
    assert rows[0]["name"] == "SYNTHETIC Old" and rows[0]["stage"] == "new" and rows[0]["room_uid"] is None
