"""`flask delete-room`: removes one room and its stored files, keeps the access log, refuses anything unsafe. All SYNTHETIC."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import portal_db, store, uploads  # noqa: E402
from test_accounts import World  # noqa: E402

CSV = b"Month,Revenue,Owner salary\nJan 2025,1000,200\nFeb 2025,1100,200\n"


@pytest.fixture
def w(tmp_path):
    return World(tmp_path)


def _fill(w, cid):
    from intake import pipeline
    room = store.client(w.conn, cid)
    pipeline.process(w.conn, cid, "SYNTHETIC_ledger.csv", CSV, "setup", use_ai=False)
    portal_db.seed_checklist(w.conn, cid, "setup")
    stored = uploads.store_bytes(w.d, room["uid"], "f" * 32, CSV)
    portal_db.add_file(w.conn, client_id=cid, original_name="SYNTHETIC_ledger.csv", stored_path=stored, sha256="0" * 64,
                       bytes=len(CSV), mime="text/csv", uploaded_by="setup")
    store.log(w.conn, "setup", "viewed", client_id=cid, detail="SYNTHETIC")
    return room


def _count(w, cid):
    return sum(w.conn.execute(f"SELECT COUNT(*) FROM {t} WHERE client_id=?", (cid,)).fetchone()[0]
               for t in ("documents", "owner_files", "checklist_items"))


def _run(w, uid, name):
    return w.app.test_cli_runner().invoke(args=["delete-room", uid, "--name", name])


def test_delete_room_removes_the_room_and_its_files_and_keeps_the_log(w):
    gone = _fill(w, w.room_a)
    kept = _fill(w, store.add_client(w.conn, "SYNTHETIC Room C", "setup"))
    before = _count(w, kept["id"])
    result = _run(w, gone["uid"], gone["name"])
    assert result.exit_code == 0, result.output
    assert store.client_by_uid(w.conn, gone["uid"]) is None
    assert _count(w, w.room_a) == 0
    assert not (w.d / "uploads" / gone["uid"]).exists()
    assert _count(w, kept["id"]) == before and (w.d / "uploads" / kept["uid"]).exists()
    old = w.conn.execute("SELECT client_id, detail FROM access_log WHERE action='viewed' AND detail LIKE '%deleted room%'").fetchone()
    assert old and old[0] is None and gone["name"] in old[1]
    assert w.conn.execute("SELECT 1 FROM access_log WHERE action='room deleted'").fetchone()
    assert not w.conn.execute("PRAGMA foreign_key_check").fetchall()


def test_a_wrong_name_changes_nothing(w):
    room = _fill(w, w.room_a)
    before = _count(w, w.room_a)
    result = _run(w, room["uid"], "SYNTHETIC Room B")
    assert result.exit_code != 0 and "doesn't match" in result.output
    assert store.client_by_uid(w.conn, room["uid"]) and _count(w, w.room_a) == before
    assert (w.d / "uploads" / room["uid"]).exists()


def test_a_room_with_an_owner_account_is_refused(w):
    room = store.client(w.conn, w.room_b)
    result = _run(w, room["uid"], room["name"])
    assert result.exit_code != 0 and "owner.b@example.test" in result.output
    assert store.client_by_uid(w.conn, room["uid"])


def test_disable_owners_keeps_the_account_but_unlinks_and_disables_it(w):
    room = store.client(w.conn, w.room_b)
    result = w.app.test_cli_runner().invoke(args=["delete-room", room["uid"], "--name", room["name"], "--disable-owners"])
    assert result.exit_code == 0, result.output
    assert "owner.b@example.test" in result.output and store.client_by_uid(w.conn, room["uid"]) is None
    u = portal_db.user_by_email(w.conn, "owner.b@example.test")
    assert u["client_id"] is None and u["role"] == "pending" and not u["active"] and u["disabled_at"]
    assert not w.conn.execute("PRAGMA foreign_key_check").fetchall()


def test_an_unknown_room_is_refused(w):
    assert _run(w, "0" * 32, "anything").exit_code != 0
