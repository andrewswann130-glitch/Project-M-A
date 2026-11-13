"""SYNTHETIC release checks: real CSRF sessions and preservation of an actual v6 fixture.

These checks exercise the existing rules, not a replacement authorization or migration path.
"""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import backup, demo, listings as L, store  # noqa: E402
from test_listings import BODY, PW, World  # noqa: E402


@pytest.fixture
def csrf_world(tmp_path):
    w = World(tmp_path)
    w.app.config["CSRF_ENABLED"] = True
    yield w
    w.conn.close()


def _token(client, path="/login"):
    html = client.get(path).get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match, f"No CSRF field rendered at {path}"
    return match.group(1)


def _post(client, url, data=None, token=None):
    return client.post(url, data={**(data or {}), "csrf_token": token or _token(client)})


def _login(w, email):
    client = w.app.test_client()
    assert _post(client, "/login", {"email": email, "password": PW}).status_code == 302
    return client


def _form(**changes):
    return {"headline": "Established regional service company", "summary": BODY,
            "industry": "Landscaping", "region": "Virginia", "established": "2004",
            "revenue_mode": "range", "revenue_source": "derived", "revenue_band": "250000",
            "sde_mode": "exact", "sde_source": "derived", **changes}


@pytest.mark.parametrize("action", ["certify", "revoke", "create", "save", "submit", "approve", "publish",
                                        "recheck", "withdraw", "flag", "owner_approve", "owner_withdraw"])
def test_marketplace_mutations_require_the_rendered_sessions_csrf_token(csrf_world, action):
    w = csrf_world
    room_uid = store.client(w.conn, w.room)["uid"]
    lst = None
    if action not in ("certify", "create"):
        lst = w.make()
    elif action == "create":
        L.certify_synthetic(w.conn, w.room, w.staff)
    if action in ("approve", "publish", "recheck", "withdraw", "flag", "owner_withdraw"):
        L.submit_for_seller(w.conn, lst["id"], w.staff)
        L.seller_approve(w.conn, w.room, w.owner, L.revision(w.conn, lst["id"])["content_hash"])
    if action in ("publish", "recheck", "withdraw", "flag", "owner_withdraw"):
        L.staff_approve(w.conn, lst["id"], w.staff)
    if action in ("recheck", "withdraw", "flag", "owner_withdraw"):
        L.publish(w.conn, lst["id"], w.staff, w.asof)
    if action == "owner_approve":
        L.submit_for_seller(w.conn, lst["id"], w.staff)

    owner_action = action.startswith("owner_")
    client = _login(w, demo.DEMO_OWNER[0] if owner_action else demo.DEMO_STAFF[0])
    data = {"confirm": "yes"}
    if action in ("certify", "revoke"):
        path = f"/staff/marketplace/{action}/{room_uid}"
        form_page = "/staff/marketplace"
    elif action == "create":
        path = form_page = f"/staff/marketplace/new/{room_uid}"
        data = _form()
    elif owner_action:
        path = "/portal/marketplace/" + action.removeprefix("owner_")
        form_page = "/portal/marketplace"
        if action == "owner_approve":
            data = {"consent": "yes", "shown_hash": L.revision(w.conn, lst["id"])["content_hash"]}
    else:
        form_page = f"/staff/marketplace/{lst['public_id']}"
        path = form_page + "/" + action
        if action == "save":
            data = _form(headline="A revised regional service company")
        elif action == "flag":
            data = {"metric": "revenue", "reason": "SYNTHETIC source needs checking"}

    # Both tokens really came from forms, but only one belongs to this signed-in session.
    valid = _token(client, form_page)
    alien = _token(w.app.test_client())
    assert valid != alien
    before = list(w.conn.iterdump())
    for supplied in (None, "forged-token", alien):
        bad_data = dict(data)
        if supplied is not None:
            bad_data["csrf_token"] = supplied
        assert client.post(path, data=bad_data).status_code == 400, (action, supplied)
        assert list(w.conn.iterdump()) == before, action

    # A positive control keeps a misconfigured route/fixture from proving a false negative.
    response = _post(client, path, data, valid)
    assert response.status_code == 302, (action, response.status_code)
    assert list(w.conn.iterdump()) != before, action
    current = L.listing_by_id(w.conn, lst["id"]) if lst else L.listing_for_client(w.conn, w.room)
    if action == "certify":
        assert L.active_certification(w.conn, w.room)
    elif action == "revoke":
        assert L.active_certification(w.conn, w.room) is None
    elif action in ("create", "save"):
        assert current["status"] == "draft"
    elif action == "submit":
        assert current["status"] == "awaiting_seller"
    elif action == "owner_approve":
        assert current["status"] == "awaiting_staff"
    elif action == "approve":
        assert current["status"] == "approved"
    elif action in ("publish", "recheck"):
        assert current["status"] == "published"
    elif action in ("withdraw", "owner_withdraw"):
        assert current["status"] == "withdrawn"
    elif action == "flag":
        assert L.public_listing(w.conn, current["public_id"]) is None


def test_owner_session_cannot_reuse_staff_csrf_to_approve_or_change_a_different_room(csrf_world):
    w = csrf_world
    lst = w.make()
    L.submit_for_seller(w.conn, lst["id"], w.staff)
    w.other_room()
    staff = _login(w, demo.DEMO_STAFF[0])
    other = _login(w, "other.owner@example.test")
    hash_shown = L.revision(w.conn, lst["id"])["content_hash"]
    before = list(w.conn.iterdump())
    stolen = _token(staff, f"/staff/marketplace/{lst['public_id']}")
    assert _post(other, "/portal/marketplace/approve", {"consent": "yes", "shown_hash": hash_shown}, stolen).status_code == 400
    assert list(w.conn.iterdump()) == before
    # Even its own valid token conveys no entitlement to this room. The submitted ID is ignored.
    own = _token(other, "/portal/marketplace")
    assert _post(other, "/portal/marketplace/approve", {"consent": "yes", "shown_hash": hash_shown,
                                                       "client_id": str(w.room)}, own).status_code == 302
    assert L.listing_by_id(w.conn, lst["id"])["status"] == "awaiting_seller"
    assert not L.approvals(w.conn, lst["id"], L.revision(w.conn, lst["id"]))["seller"]


V6_FIXTURE = REPO / "tools" / "tests" / "SYNTHETIC_schema_v6.sql"
V6_ORIGINAL = b"SYNTHETIC existing owner file from schema v6\n"


def _existing_v6(data_dir):
    """Load the historical release's dump, not a v7 database with its listing tables removed."""
    data_dir.mkdir(parents=True)
    raw = sqlite3.connect(data_dir / "intake.db")
    script = V6_FIXTURE.read_text(encoding="utf-8").replace("__SYNTHETIC_DATA_DIR__", data_dir.as_posix().replace("'", "''"))
    raw.executescript(script)
    original = data_dir / "uploads" / "SYNTHETIC_v6_owner.csv"
    original.parent.mkdir()
    original.write_bytes(V6_ORIGINAL)
    assert raw.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "6"
    assert raw.execute("SELECT name FROM sqlite_master WHERE name='listings'").fetchone() is None
    assert raw.execute("PRAGMA foreign_key_check").fetchall() == []
    return raw


def _existing_rows(conn):
    tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name!='meta' ORDER BY name")
              if not row[0].startswith("sqlite_")]
    return {name: conn.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall() for name in tables}


def test_existing_v6_upgrade_preserves_accounts_mfa_tokens_files_and_releases(tmp_path):
    data_dir = tmp_path / "existing-v6"
    raw = _existing_v6(data_dir)
    before = _existing_rows(raw)
    assert len(before["users"]) == 3 and len(before["documents"]) == 1 and len(before["releases"]) == 1
    assert before["account_tokens"] and before["recovery_codes"] and before["outbox"]
    raw.close()

    upgraded = store.connect(data_dir / "intake.db")
    assert upgraded.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "7"
    after = _existing_rows(upgraded)
    for name, rows in before.items():
        assert [tuple(row) for row in after[name]] == rows, name
    assert upgraded.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0
    assert L.search(upgraded) == []
    assert upgraded.execute("PRAGMA foreign_key_check").fetchall() == []
    assert upgraded.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    upgraded.close()
    assert backup.verify(data_dir)["ok"]
    again = store.connect(data_dir / "intake.db")
    assert {k: [tuple(row) for row in v] for k, v in _existing_rows(again).items()} == {
        k: [tuple(row) for row in v] for k, v in after.items()}
    again.close()


def test_v6_rollback_restores_pre_upgrade_rows_and_file_in_a_separate_folder(tmp_path, monkeypatch):
    live = tmp_path / "live-v6"
    raw = _existing_v6(live)
    before = _existing_rows(raw)
    raw.close()
    archive = backup.create(live, tmp_path / "archives")
    upgraded = store.connect(live / "intake.db")
    store.add_client(upgraded, "SYNTHETIC Created after upgrade", "SYNTHETIC setup")
    upgraded.close()

    # The version guard used by the v6 release must reject v7; it must not quietly relabel it.
    with monkeypatch.context() as old_code:
        old_code.setattr(store, "SCHEMA_VERSION", 6)
        with pytest.raises(store.NewerDatabase, match="restore the backup"):
            store.connect(live / "intake.db")
    raw = sqlite3.connect(live / "intake.db")
    assert raw.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "7"
    raw.close()

    restored_dir = tmp_path / "restored-v6"
    result = backup.restore(archive, restored_dir)
    assert result["ok"] and result["files_verified"] == 1
    restored = sqlite3.connect(restored_dir / "intake.db")
    assert restored.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == "6"
    assert restored.execute("SELECT name FROM sqlite_master WHERE name='listings'").fetchone() is None
    after = _existing_rows(restored)
    # Restore legitimately repoints the original path; all other pre-upgrade values must be identical.
    file_columns = [col[1] for col in restored.execute("PRAGMA table_info(owner_files)")]
    path_index = file_columns.index("stored_path")
    for name, rows in before.items():
        if name == "owner_files":
            expected = [tuple(str(restored_dir / "uploads" / "SYNTHETIC_v6_owner.csv") if i == path_index else v
                              for i, v in enumerate(row)) for row in rows]
            assert after[name] == expected
        else:
            assert after[name] == rows, name
    assert restored.execute("PRAGMA foreign_key_check").fetchall() == []
    restored.close()
    assert (restored_dir / "uploads" / "SYNTHETIC_v6_owner.csv").read_bytes() == V6_ORIGINAL
