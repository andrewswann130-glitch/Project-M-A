"""The whole client journey on one synthetic server, in order, through real HTTP requests with CSRF on and a fake
mail transport. It reads links from the email it "received", like a person would. Each step also tries what should fail.
Upgrade and recovery of older data are at the end of this file."""
from __future__ import annotations

import io
import json
import sqlite3
import sys
from pathlib import Path

import pyotp

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import accounts, auth, backup, notify, portal_db, store  # noqa: E402
from intake.web import create_app  # noqa: E402
from test_accounts import CSV, PDF, PW, PW2, World  # noqa: E402


def test_the_client_journey(tmp_path):
    w = World(tmp_path)
    conn, room = w.conn, store.client(w.conn, w.room_a)
    email = "owner.journey@example.test"
    staff = w.login("staff@example.test")

    # 1. Register: the answer doesn't confirm anything, and a pending identity has nothing.
    assert w.register(email, name="Journey Owner").headers["Location"].endswith("/register/sent")
    u = portal_db.user_by_email(conn, email)
    assert u["role"] == "pending" and not u["email_verified_at"]

    # 2. Verify: opening the link does nothing; confirming doesn't sign in; the link is single-use.
    link = w.link(email, "verify")
    assert w.client().get(link).status_code == 200 and not portal_db.user_by_id(conn, u["id"])["email_verified_at"]
    assert "/login" in w.post(w.client(), link).headers["Location"]
    assert w.post(w.client(), link).status_code == 410
    assert portal_db.user_by_id(conn, u["id"])["email_verified_at"]

    # 3. Still no room access, whatever is asked for.
    owner = w.login(email)
    status = owner.get("/account/status").get_data(as_text=True)
    assert "looking at your request" in status
    assert "/account/status" in owner.get("/portal").headers["Location"]
    assert owner.get(f"/demo/c/{room['uid']}/client").status_code == 403
    assert w.post(owner, "/portal/upload", {"files": (io.BytesIO(PDF), "pl.pdf")}, content_type="multipart/form-data").status_code == 403
    assert not portal_db.files(conn, w.room_a)
    assert "An account is waiting" in " ".join(r["subject"] for r in notify.outbox(conn))

    # 4. Staff approve and assign: logged, and repeatable without effect. That ends the pending session's old state.
    assert "Journey Owner" in staff.get("/ops").get_data(as_text=True)
    assert w.post(staff, f"/ops/accounts/{u['id']}/approve", {"room": room["uid"]}).status_code == 302
    assert w.post(staff, f"/ops/accounts/{u['id']}/approve", {"room": room["uid"]}).status_code == 302
    assert conn.execute("SELECT COUNT(*) FROM access_log WHERE action='account approved and assigned'").fetchone()[0] == 1
    assert portal_db.user_by_id(conn, u["id"])["client_id"] == w.room_a
    owner = w.login(email)

    # 5. Prerequisites: onboarding comes from the records, and staff recording things moves it on.
    home = owner.get("/portal").get_data(as_text=True)
    assert "Getting started" in home and "Tell us about the business" in home
    w.post(owner, "/portal/about", {k: "SYNTHETIC answer" for k, _, _ in portal_db.QUESTIONNAIRE_FIELDS})
    assert f"{len(portal_db.QUESTIONNAIRE_FIELDS)} of {len(portal_db.QUESTIONNAIRE_FIELDS)} answered" in owner.get("/portal").get_data(as_text=True)

    # 6. Upload a requested document: a refused file, then a good one, then processing and status.
    items = portal_db.checklist(conn, w.room_a)
    item = items[0]["id"]
    bad = w.post(owner, "/portal/upload", {"files": (io.BytesIO(b"MZ not really a pdf"), "fake.pdf"), "item": str(item)}, content_type="multipart/form-data")
    assert "fake.pdf" in owner.get(bad.headers["Location"]).get_data(as_text=True) and not portal_db.files(conn, w.room_a)
    w.post(owner, "/portal/upload", {"files": (io.BytesIO(CSV), "return.csv"), "item": str(item)}, content_type="multipart/form-data")
    first = portal_db.files(conn, w.room_a)[0]
    assert first["document_id"] and not first["processing_error"] and portal_db.checklist_item(conn, item)["status"] == "uploaded"
    assert "Uploaded and read" in owner.get("/portal/documents").get_data(as_text=True)
    assert owner.get(f"/portal/files/{first['id']}").status_code == 200

    # 7. Staff ask for a new copy, with a reason required; the owner sees why and replaces it; the earlier version stays.
    uid_path = f"/demo/c/{room['uid']}"
    w.post(staff, f"{uid_path}/checklist", {"action": "status", "item_id": str(item), "status": "needs_replacement"})
    assert portal_db.checklist_item(conn, item)["status"] == "uploaded"       # no reason, no change
    w.post(staff, f"{uid_path}/checklist", {"action": "status", "item_id": str(item), "status": "needs_replacement", "client_reason": "SYNTHETIC page 2 is missing"})
    assert "page 2 is missing" in owner.get("/portal/documents").get_data(as_text=True)
    w.post(owner, "/portal/upload", {"files": (io.BytesIO(CSV + b"Feb,200\n"), "return2.csv"), "replace": first["id"], "replace_reason": "SYNTHETIC added page 2"}, content_type="multipart/form-data")
    now = portal_db.files(conn, w.room_a)
    assert len(now) == 1 and now[0]["version"] == 2 and now[0]["replaces_id"] == first["id"]
    assert portal_db.checklist_item(conn, item)["status"] == "uploaded"
    assert len(portal_db.files(conn, w.room_a, include_inactive=True)) == 2

    # 8. A question: staff send it, the email doesn't contain it, the owner answers, staff are told without its text.
    w.post(staff, f"{uid_path}/requests/send", {"key": "k1", "client_text": "SYNTHETIC-QUESTION-TEXT"})
    rid = portal_db.sent_requests(conn, w.room_a)[0]["id"]
    assert ">New<" in owner.get("/portal/questions").get_data(as_text=True)
    assert w.post(owner, f"/portal/questions/{rid}", {"body": "SYNTHETIC-ANSWER-TEXT"}).status_code == 302
    assert any(q["author_role"] == "owner" for q in portal_db.thread(conn, rid))

    # 9. A release: nothing shows until staff release it; then the owner can download, and another owner can't.
    assert "No reports yet" in owner.get("/portal/reports").get_data(as_text=True)
    assert w.post(staff, f"{uid_path}/releases", {"kind": "sell_ready_report"}).status_code == 302
    rel = portal_db.releases(conn, w.room_a, active_only=True)[0]
    notify.released(conn, room, dedupe=f"release:{rel['id']}")                  # a repeat of the same event adds nothing
    assert conn.execute("SELECT COUNT(*) FROM outbox WHERE kind='released'").fetchone()[0] == 1
    assert rel["title"] in owner.get("/portal/reports").get_data(as_text=True)
    download = owner.get(f"/portal/reports/{rel['id']}")
    assert download.status_code == 200 and download.data[:2] == b"PK" and "no-store" in download.headers["Cache-Control"]
    assert w.login("owner.b@example.test").get(f"/portal/reports/{rel['id']}").status_code == 404
    w.deliver()
    for m in w.fake.sent:
        text = m["Subject"] + m.get_content()
        assert "SYNTHETIC-QUESTION-TEXT" not in text and "SYNTHETIC-ANSWER-TEXT" not in text and "return.csv" not in text and room["name"] not in text

    # 10. Forgotten password: every old session ends, the reset doesn't sign in, and the old password stops working.
    other_device = w.login(email)
    w.post(w.client(), "/forgot", {"email": email})
    reset = w.link(email, "reset")
    r = w.post(w.client(), reset, {"password": PW2, "confirm": PW2})
    assert "/login" in r.headers["Location"]
    assert "/login" in owner.get("/portal").headers["Location"] and "/login" in other_device.get("/portal").headers["Location"]
    assert w.post(w.client(), "/login", {"email": email, "password": PW}).status_code == 401
    owner = w.login(email, PW2)

    # MFA along the way: enroll, get challenged, recover.
    w.post(owner, "/account/mfa/start")
    secret = notify.box(w.cfg).decrypt(portal_db.user_by_email(conn, email)["mfa_pending_sealed"].encode()).decode()
    page = w.post(owner, "/account/mfa/confirm", {"code": pyotp.TOTP(secret).now()}).get_data(as_text=True)
    code = page.split("<code>")[1].split("</code>")[0]
    second = w.client()
    assert w.post(second, "/login", {"email": email, "password": PW2}).headers["Location"].endswith("/login/mfa")
    assert "/login" in second.get("/portal").headers["Location"]
    assert w.post(second, "/login/mfa", {"recovery": code}).status_code == 302
    assert second.get("/portal").status_code == 200

    # 11. Disable: access is gone on the next request, in every session.
    assert w.post(staff, f"/ops/accounts/{u['id']}/disable").status_code == 302
    assert "/login" in owner.get("/portal").headers["Location"] and "/login" in second.get("/portal").headers["Location"]
    assert w.post(w.client(), "/login", {"email": email, "password": PW2}).status_code == 401
    assert owner.get(f"/portal/files/{now[0]['id']}").status_code == 302
    w.conn.close()


def test_an_invited_owner_journey_reaches_the_same_portal(tmp_path):
    w = World(tmp_path)
    staff = w.login("staff@example.test")
    room = store.client(w.conn, w.room_a)
    w.post(staff, f"/demo/c/{room['uid']}/invite", {"name": "Invited SYNTHETIC", "email": "invited.j@example.test"})
    link = w.link("invited.j@example.test", "invite")
    c = w.client()
    assert w.post(c, link, {"password": PW, "confirm": PW}).status_code == 302
    assert c.get("/portal").status_code == 200
    w.conn.close()


# ---------------------------------------------------------------- upgrading an older database

V5_USERS = """CREATE TABLE users (
    id            INTEGER PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('staff', 'owner')),
    client_id     INTEGER REFERENCES clients(id),
    password_hash TEXT NOT NULL,
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL,
    last_login    TEXT,
    CHECK ((role = 'owner') = (client_id IS NOT NULL))
)"""
V5_OUTBOX = """CREATE TABLE outbox (
    id INTEGER PRIMARY KEY, client_id INTEGER REFERENCES clients(id), to_email TEXT NOT NULL, subject TEXT NOT NULL,
    body TEXT NOT NULL, kind TEXT NOT NULL, created_at TEXT NOT NULL, provider TEXT NOT NULL, sent_at TEXT)"""


def _make_v5(path: Path):
    """A v5 database with real rows, as an earlier release left it."""
    conn = store.connect(path)
    cid = store.add_client(conn, "SYNTHETIC Old Room", "setup")
    portal_db.seed_checklist(conn, cid, "setup")
    keep = {"owner_hash": auth.hash_password(PW), "cid": cid}
    conn.commit()
    conn.execute("PRAGMA foreign_keys=OFF")
    # A real v5 database predates the marketplace tables (v7), whose triggers reference users.
    conn.executescript("""DROP TABLE listing_events; DROP TABLE listing_source_flags; DROP TABLE listing_staff_approvals;
        DROP TABLE listing_seller_approvals; DROP TABLE listing_revisions; DROP TABLE listings; DROP TABLE synthetic_certifications;""")
    conn.executescript(f"""DROP TABLE message_reads; DROP TABLE recovery_codes; DROP TABLE account_tokens; DROP TABLE rate_events;
        DROP TABLE staff_seen; DROP TABLE users; DROP TABLE outbox; {V5_USERS}; {V5_OUTBOX};
        CREATE TABLE staff_seen (user_id INTEGER NOT NULL REFERENCES users(id), client_id INTEGER NOT NULL REFERENCES clients(id), at TEXT NOT NULL, PRIMARY KEY (user_id, client_id));""")
    conn.execute("INSERT INTO users (email, name, role, client_id, password_hash, created_at) VALUES ('old.owner@example.test','Old Owner','owner',?,?,'2026-10-01T00:00:00+00:00')", (cid, keep["owner_hash"]))
    conn.execute("INSERT INTO users (email, name, role, password_hash, created_at) VALUES ('old.staff@example.test','Old Staff','staff',?,'2026-10-01T00:00:00+00:00')", (keep["owner_hash"],))
    conn.execute("INSERT INTO staff_seen VALUES (2, ?, '2026-10-02')", (cid,))
    conn.execute("INSERT INTO outbox (client_id,to_email,subject,body,kind,created_at,provider) VALUES (?,?,?,?,?,?,?)",
                 (cid, "x@example.test", "Invite", "Use http://site/invite/OLD-RAW-TOKEN soon", "invite", "2026-10-01", "outbox"))
    conn.execute("UPDATE meta SET value='5' WHERE key='schema_version'")
    token = portal_db.create_invite(conn, cid, "pending.old@example.test", "Pending Old", "setup")
    conn.commit()
    conn.close()
    return cid, token


def test_upgrading_an_older_database_keeps_everything_and_is_safe(tmp_path):
    db = tmp_path / "intake.db"
    cid, token = _make_v5(db)
    w = World(tmp_path)
    conn = w.conn
    assert conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == str(store.SCHEMA_VERSION)
    old = portal_db.user_by_email(conn, "old.owner@example.test")
    assert old["role"] == "owner" and old["client_id"] == cid and old["email_verified_at"] and old["session_version"] == 0 and not old["mfa_enabled_at"]
    c = w.login("old.owner@example.test")                      # the old password still works
    assert c.get("/portal").status_code == 200
    assert conn.execute("SELECT COUNT(*) FROM staff_seen").fetchone()[0] == 1
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    row = dict(conn.execute("SELECT * FROM outbox WHERE subject='Invite'").fetchone())
    assert row["status"] == "not_sent" and "OLD-RAW-TOKEN" not in row["body"]
    w.deliver()
    assert not w.fake.sent                                      # old rows stay unsent
    assert w.client().get(f"/invite/{token}").status_code == 200   # invitations already out still work
    assert w.post(w.client(), f"/invite/{token}", {"password": PW, "confirm": PW}).status_code == 302
    pending = accounts.create_pending(conn, "newly@example.test", "Newly", auth.hash_password(PW))
    assert portal_db.user_by_id(conn, pending)["role"] == "pending"
    conn.close()


def test_upgrading_twice_changes_nothing(tmp_path):
    db = tmp_path / "intake.db"
    _make_v5(db)
    a = store.connect(db)
    before = list(a.iterdump())
    a.close()
    b = store.connect(db)
    assert list(b.iterdump()) == before
    b.close()


def test_a_failed_upgrade_leaves_the_old_table_in_place(tmp_path, monkeypatch):
    db = tmp_path / "intake.db"
    _make_v5(db)
    monkeypatch.setattr(portal_db, "USERS_TABLE", "CREATE TABLE IF NOT EXISTS users (this is not valid sql")
    try:
        store.connect(db)
        raise AssertionError("expected the upgrade to fail")
    except sqlite3.Error:
        pass
    raw = sqlite3.connect(db)
    assert raw.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 2
    assert "'pending'" not in raw.execute("SELECT sql FROM sqlite_master WHERE name='users'").fetchone()[0]
    assert raw.execute("SELECT name FROM sqlite_master WHERE name='users_v6'").fetchone() is None
    raw.close()


def test_a_database_newer_than_this_code_is_refused(tmp_path):
    """Going back means restoring a backup, never pointing older code at a newer database."""
    db = tmp_path / "intake.db"
    conn = store.connect(db)
    conn.execute("UPDATE meta SET value='999' WHERE key='schema_version'")
    conn.commit()
    conn.close()
    try:
        store.connect(db)
        raise AssertionError("expected refusal")
    except store.NewerDatabase as exc:
        assert "backup" in str(exc)
    raw = sqlite3.connect(db)
    assert raw.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "999"
    raw.close()


# ---------------------------------------------------------------- backup and restore

def test_the_documented_rollback_path_restores_the_pre_upgrade_database(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    cid, _ = _make_v5(live / "intake.db")
    archive = backup.create(live, tmp_path / "archives")     # step 1 of the runbook: before upgrading
    w = World(live)
    w.register("after@example.test")
    w.conn.close()
    target = tmp_path / "rolled-back"
    assert backup.restore(archive, target)["ok"]
    raw = sqlite3.connect(target / "intake.db")
    assert "'pending'" not in raw.execute("SELECT sql FROM sqlite_master WHERE name='users'").fetchone()[0]
    assert raw.execute("SELECT COUNT(*) FROM users WHERE email='after@example.test'").fetchone()[0] == 0
    assert raw.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "5"
    raw.close()


def _owner_with_file(tmp_path):
    w = World(tmp_path)
    u = w.verified_pending()
    w.post(w.login("staff@example.test"), f"/ops/accounts/{u['id']}/approve", {"room": store.client(w.conn, w.room_a)["uid"]})
    owner = w.login("new@example.test")
    w.post(owner, "/portal/upload", {"files": (io.BytesIO(PDF), "pl.pdf")}, content_type="multipart/form-data")
    return w, owner


def test_a_restored_copy_runs_on_its_own_after_the_original_is_gone(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    w, _ = _owner_with_file(live)
    fid = portal_db.files(w.conn, w.room_a)[0]["id"]
    archive = backup.create(live, tmp_path / "archives")
    result = backup.restore(archive, tmp_path / "restored")
    assert result["ok"] and result["files_verified"] == 1
    w.conn.close()
    # remove every original before starting from the copy
    for f in (live / "uploads").rglob("*"):
        if f.is_file():
            f.write_bytes(b"gone")
    (live / "intake.db").write_bytes(b"not a database")
    cfg = w.cfg.__class__(**{**w.cfg.__dict__, "data_dir": tmp_path / "restored"})
    app = create_app(tmp_path / "restored" / "intake.db", settings=cfg)
    c = app.test_client()
    c.get("/login")
    with c.session_transaction() as s:
        tok = s["_csrf"]
    assert c.post("/login", data={"email": "new@example.test", "password": PW, "csrf_token": tok}).status_code == 302
    r = c.get(f"/portal/files/{fid}")
    assert r.status_code == 200 and r.data == PDF


def test_files_that_change_during_a_backup_stop_it_rather_than_produce_a_bad_archive(tmp_path, monkeypatch):
    live = tmp_path / "live"
    live.mkdir()
    w, _ = _owner_with_file(live)
    f = portal_db.files(w.conn, w.room_a)[0]
    real_copy = backup.shutil.copytree

    def purge_mid_copy(src, dst, *a, **kw):
        out = real_copy(src, dst, *a, **kw)
        for p in Path(dst).rglob("*"):
            if p.is_file():
                p.unlink()              # the file vanished between the database snapshot and the copy
        return out
    monkeypatch.setattr(backup.shutil, "copytree", purge_mid_copy)
    archives = tmp_path / "archives"
    try:
        backup.create(live, archives)
        raise AssertionError("expected the backup to refuse")
    except backup.BackupError as exc:
        assert "changed" in str(exc)
    assert not list(archives.glob("*.tar.gz")) and f["id"]
    w.conn.close()


def test_a_file_uploaded_after_the_snapshot_is_harmless(tmp_path, monkeypatch):
    """A newer file with no database row can't break a restore: every record in the archive still has its file."""
    live = tmp_path / "live"
    live.mkdir()
    w, _ = _owner_with_file(live)
    real_copy = backup.shutil.copytree

    def extra_file(src, dst, *a, **kw):
        out = real_copy(src, dst, *a, **kw)
        (Path(dst) / "uploaded-during-backup").write_bytes(b"SYNTHETIC")
        return out
    monkeypatch.setattr(backup.shutil, "copytree", extra_file)
    result = backup.restore(backup.create(live, tmp_path / "archives"), tmp_path / "restored")
    assert result["ok"] and result["files_verified"] == 1
    w.conn.close()


def test_restore_never_overwrites_existing_data(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    w, _ = _owner_with_file(live)
    archive = backup.create(live, tmp_path / "archives")
    try:
        backup.restore(archive, live)
        raise AssertionError("expected refusal")
    except backup.BackupError:
        pass
    assert json.loads(json.dumps(backup.verify(live)))["ok"]
    w.conn.close()
