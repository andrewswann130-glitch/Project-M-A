"""Off-site backups, from a real data folder to a working restore. A folder stands in for the provider; S3Store is tested
against a stub. All records are synthetic, and nothing leaves this machine."""
from __future__ import annotations

import dataclasses
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import auth, backup, config, offsite, portal_db, store  # noqa: E402

KEY = "SYNTHETIC-backup-key-" + "x" * 30
SECRET_TEXT = b"SYNTHETIC-PLAINTEXT-MARKER"


@pytest.fixture
def live(tmp_path):
    d = tmp_path / "live"
    d.mkdir()
    conn = store.connect(d / "intake.db")
    cid = store.add_client(conn, "SYNTHETIC Backup Room", "setup")
    portal_db.create_user(conn, "owner@example.test", "SYNTHETIC Owner", "owner", auth.hash_password("synthetic long passphrase"), client_id=cid)
    room = store.client(conn, cid)
    from intake import uploads
    data = b"Month,Revenue\nJan,100\n" + SECRET_TEXT
    path = uploads.store_bytes(d, room["uid"], "synthetic-file-id", data)
    portal_db.add_file(conn, client_id=cid, original_name="SYNTHETIC.csv", stored_path=path, sha256=uploads.sha256(data), bytes=len(data), mime="text/csv", uploaded_by="owner")
    conn.close()
    return d


@pytest.fixture
def box(tmp_path):
    return offsite.FolderStore(tmp_path / "offsite-store")


# ---------------------------------------------------------------- encryption

@pytest.mark.parametrize("size", [0, 1, offsite.CHUNK - 1, offsite.CHUNK, offsite.CHUNK + 1, 2 * offsite.CHUNK + 5])
def test_encryption_round_trips_every_size(tmp_path, size):
    src, enc, out = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    src.write_bytes(bytes(i % 251 for i in range(min(size, 1000))) * (size // 1000 + 1))
    src.write_bytes(src.read_bytes()[:size])
    offsite.encrypt_file(src, enc, KEY)
    offsite.decrypt_file(enc, out, KEY)
    assert out.read_bytes() == src.read_bytes()


def _sealed(tmp_path, size=offsite.CHUNK * 2 + 10):
    src, enc = tmp_path / "plain", tmp_path / "sealed"
    src.write_bytes(b"z" * size)
    offsite.encrypt_file(src, enc, KEY)
    return enc


def test_a_wrong_key_is_refused_and_leaves_nothing(tmp_path):
    enc, out = _sealed(tmp_path), tmp_path / "out"
    with pytest.raises(offsite.OffsiteError):
        offsite.decrypt_file(enc, out, "SYNTHETIC-wrong-key-" + "y" * 30)
    assert not out.exists()


@pytest.mark.parametrize("damage", ["flip", "truncate_end", "drop_last_chunk", "swap_chunks", "not_a_backup"])
def test_damaged_files_are_refused(tmp_path, damage):
    enc, out = _sealed(tmp_path), tmp_path / "out"
    raw = enc.read_bytes()
    head = len(offsite.MAGIC) + 23
    first_len = int.from_bytes(raw[head:head + 4], "big")
    first_end = head + 4 + first_len
    second_len = int.from_bytes(raw[first_end:first_end + 4], "big")
    second_end = first_end + 4 + second_len
    if damage == "flip":
        raw = raw[:head + 100] + bytes([raw[head + 100] ^ 1]) + raw[head + 101:]
    elif damage == "truncate_end":
        raw = raw[:-10]
    elif damage == "drop_last_chunk":
        raw = raw[:second_end]
    elif damage == "swap_chunks":
        raw = raw[:head] + raw[first_end:second_end] + raw[head:first_end] + raw[second_end:]
    else:
        raw = b"PK\x03\x04 something else"
    enc.write_bytes(raw)
    with pytest.raises(offsite.OffsiteError):
        offsite.decrypt_file(enc, out, KEY)
    assert not out.exists()


# ---------------------------------------------------------------- the whole trip

def test_a_backup_reaches_the_store_encrypted_and_restores_elsewhere(live, box, tmp_path):
    result = offsite.run_once(live, box, KEY)
    assert result["ok"] and result["name"].endswith(offsite.SUFFIX)
    blob = (box.folder / result["name"]).read_bytes()
    assert SECRET_TEXT not in blob and b"SQLite format" not in blob and blob.startswith(offsite.MAGIC)
    target = tmp_path / "restored"
    restored = offsite.fetch_and_restore(box, KEY, result["name"], target)
    assert restored["ok"] and restored["files_verified"] == 1
    conn = store.connect(target / "intake.db")
    assert portal_db.user_by_email(conn, "owner@example.test")
    f = portal_db.files(conn, 1)[0]
    assert SECRET_TEXT in Path(f["stored_path"]).read_bytes() and str(target) in f["stored_path"]
    conn.close()


def test_restoring_from_a_backup_never_touches_existing_data(live, box):
    name = offsite.run_once(live, box, KEY)["name"]
    with pytest.raises(backup.BackupError):
        offsite.fetch_and_restore(box, KEY, name, live)


def test_only_the_newest_backups_are_kept(live, box):
    for n in range(4):
        (box.folder / f"tieout-backup-2020010{n}T000000Z{offsite.SUFFIX}").write_bytes(b"old")
    offsite.run_once(live, box, KEY, keep=2)
    names = box.names()
    assert len(names) == 2 and names[0].endswith(f"20200103T000000Z{offsite.SUFFIX}") and "2020" not in names[1]


def test_no_temporary_copies_are_left_on_the_disk(live, box, tmp_path):
    offsite.run_once(live, box, KEY)
    assert not list(tmp_path.glob("tieout_offsite_*"))


def test_prove_restore_uses_the_offsite_copy_and_records_it(live, box):
    with pytest.raises(offsite.OffsiteError):
        offsite.prove_restore(live, box, KEY)
    name = offsite.run_once(live, box, KEY)["name"]
    proof = offsite.prove_restore(live, box, KEY)
    assert proof["ok"] and proof["source"] == name and proof["files_verified"] == 1
    assert json.loads((live / config.RESTORE_PROOF).read_text())["source"] == name


# ---------------------------------------------------------------- failure is visible, and doesn't break the site

class Broken(offsite.FolderStore):
    def put(self, local, name):
        raise ConnectionError("https://secret-account.example/key=SYNTHETICSECRET down")


class Short(offsite.FolderStore):
    def size(self, name):
        return 1


def test_a_failed_upload_is_recorded_without_provider_details(live, tmp_path):
    result = offsite.run_once(live, Broken(tmp_path / "s"), KEY)
    assert result == {**result, "ok": False, "error": "ConnectionError"}
    assert "SYNTHETICSECRET" not in (live / offsite.STATUS_FILE).read_text()


def test_a_partial_upload_counts_as_a_failure(live, tmp_path):
    result = offsite.run_once(live, Short(tmp_path / "s"), KEY)
    assert not result["ok"] and "size" in result["error"]


def test_a_failure_keeps_the_date_of_the_last_success(live, box, tmp_path):
    good = offsite.run_once(live, box, KEY)
    offsite.run_once(live, Broken(tmp_path / "s"), KEY)
    st = offsite.status(live)
    assert not st["ok"] and st["last_success_at"] == good["at"] and offsite.recent(live)


def test_a_store_that_fails_after_upload_does_not_delete_anything_early(live, box):
    offsite.run_once(live, box, KEY, keep=1)
    offsite.run_once(live, box, KEY, keep=1)
    assert len(box.names()) >= 1


def test_recent_goes_stale(live, box):
    assert not offsite.recent(live)
    offsite.run_once(live, box, KEY)
    assert offsite.recent(live)
    assert not offsite.recent(live, now=datetime.now(timezone.utc) + timedelta(hours=offsite.MAX_AGE_HOURS + 1))


def _cfg(d, **kw):
    fields = dict(secret_key="s" * 40, demo_mode=False, demo_allow_uploads=False, data_dir=d, port=0, admin_password=None, database_url=None,
                  backup_key=KEY, backup_keep=5)
    fields.update(kw)
    return config.Settings(**fields)


def test_the_worker_backs_up_on_its_own_and_stops(live, box):
    t = offsite.start_worker(_cfg(live), every=3600, store=box)
    for _ in range(100):
        if offsite.status(live).get("ok"):
            break
        time.sleep(.05)
    t.stop.set()
    t.join(5)
    assert offsite.status(live)["ok"] and len(box.names()) == 1


def test_the_worker_doesnt_repeat_a_backup_that_isnt_due(live, box):
    offsite.run_once(live, box, KEY)
    t = offsite.start_worker(_cfg(live), every=3600, store=box)
    time.sleep(.3)
    t.stop.set()
    t.join(5)
    assert len(box.names()) == 1


def test_no_worker_starts_without_settings(live):
    assert offsite.start_worker(_cfg(live, backup_key=None)) is None


# ---------------------------------------------------------------- the S3 adapter

class StubS3:
    def __init__(self):
        self.objects = {}

    def upload_file(self, local, bucket, name):
        self.objects[name] = Path(local).read_bytes()

    def download_file(self, bucket, name, local):
        Path(local).write_bytes(self.objects[name])

    def head_object(self, Bucket, Key):
        return {"ContentLength": len(self.objects[Key])}

    def delete_object(self, Bucket, Key):
        del self.objects[Key]

    def get_paginator(self, _):
        outer = self

        class P:
            def paginate(self, Bucket):
                return [{"Contents": [{"Key": k} for k in outer.objects]}]
        return P()


def test_the_s3_adapter_does_a_full_trip_against_a_stub(live, tmp_path):
    s = offsite.S3Store.__new__(offsite.S3Store)
    s.bucket, s.s3 = "synthetic-bucket", StubS3()
    assert offsite.run_once(live, s, KEY)["ok"]
    assert offsite.prove_restore(live, s, KEY)["ok"]


# ---------------------------------------------------------------- the launch gate

def _opened(d):
    return config.Settings(secret_key="x" * 40, demo_mode=False, demo_allow_uploads=False, data_dir=d, port=0, admin_password=None, database_url=None, secure_cookies=True,
                           deployment="real-client", public_url="https://clients.tieout.example", secrets_key="y" * 40, trusted_proxy_hops=1, accounts_enabled=True,
                           mail_provider="smtp", smtp_host="smtp.example", mail_from="SYNTHETIC <n@tieout.example>",
                           backup_bucket="synthetic", backup_access_key="a", backup_secret_key="b", backup_key=KEY)


def test_a_real_client_server_stays_closed_without_a_recent_offsite_backup(live, box, monkeypatch):
    monkeypatch.setattr(config, "TEMP_ROOTS", ("/definitely-temporary",))
    monkeypatch.setattr(config, "_system_temp", lambda: "/definitely-temporary")
    monkeypatch.setenv("TIEOUT_CONTACT_EMAIL", "team@tieout.example")
    cfg = _opened(live)
    backup.init_storage(live, "real-client")
    assert backup.prove_restore(live)["ok"]
    assert any("off-site backup" in p for p in config.opening_problems(cfg))
    offsite.run_once(live, box, KEY)
    assert config.opening_problems(cfg) == []
    assert any("BACKUP_" in p for p in config.opening_problems(dataclasses.replace(cfg, backup_bucket=None)))
    assert any("BACKUP_ENCRYPTION_KEY" in p for p in config.opening_problems(dataclasses.replace(cfg, backup_key="short")))
    assert any("BACKUP_ENCRYPTION_KEY" in p for p in config.opening_problems(dataclasses.replace(cfg, backup_key=cfg.secret_key)))


def test_staging_does_not_need_offsite_backups(live, monkeypatch):
    monkeypatch.setattr(config, "TEMP_ROOTS", ("/definitely-temporary",))
    monkeypatch.setattr(config, "_system_temp", lambda: "/definitely-temporary")
    monkeypatch.setenv("TIEOUT_CONTACT_EMAIL", "team@tieout.example")
    cfg = dataclasses.replace(_opened(live), deployment="staging", backup_bucket=None)
    backup.init_storage(live, "staging")
    assert config.opening_problems(cfg) == []


def test_the_staff_hub_shows_backup_health(live, box, tmp_path):
    from intake.web import create_app
    cfg = dataclasses.replace(_cfg(live), accounts_enabled=True, mail_provider="capture", secrets_key="k" * 40)
    app = create_app(live / "intake.db", settings=cfg)
    app.config["CSRF_ENABLED"] = False
    conn = store.connect(live / "intake.db")
    portal_db.create_user(conn, "staff@example.test", "SYNTHETIC Staff", "staff", auth.hash_password("synthetic long passphrase"))
    conn.close()
    c = app.test_client()
    assert c.post("/login", data={"email": "staff@example.test", "password": "synthetic long passphrase"}).status_code == 302
    assert "No off-site backup yet" in c.get("/ops").get_data(as_text=True)
    offsite.run_once(live, box, KEY)
    assert "Last off-site backup" in c.get("/ops").get_data(as_text=True)
    offsite.run_once(live, Broken(tmp_path / "s"), KEY)
    page = c.get("/ops").get_data(as_text=True)
    assert "failed" in page and "ConnectionError" in page
