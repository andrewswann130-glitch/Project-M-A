"""Real-client deployment safeguards, and a backup-and-restore round trip on SYNTHETIC data."""
from __future__ import annotations

import dataclasses
import io
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import json

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from datetime import datetime, timezone  # noqa: E402

from intake import backup, config, portal_db, store  # noqa: E402


def _good(tmp_path) -> config.Settings:
    return config.Settings(secret_key="x" * 40, demo_mode=False, demo_allow_uploads=False, data_dir=tmp_path, port=0,
                           admin_password=None, database_url=None, secure_cookies=True, deployment="real-client",
                           public_url="https://clients.tieout.example", secrets_key="y" * 40, trusted_proxy_hops=1)


def _check(cfg, monkeypatch):
    # tmp_path is deliberately disposable, but may live under /tmp on Linux.
    # Freeze the reserved roots for positive/settings-only cases. The storage
    # rejection tests below call the real policy without this patch.
    monkeypatch.setattr(config, "TEMP_ROOTS", ("/definitely-temporary",))
    return config.deployment_problems(cfg, temp_roots=("/definitely-temporary",))


def test_a_complete_real_client_configuration_passes(tmp_path, monkeypatch):
    assert _check(_good(tmp_path), monkeypatch) == []


@pytest.mark.parametrize("change, word", [
    ({"secret_key": b"random-at-start"}, "SECRET_KEY"),
    ({"secret_key": "short"}, "SECRET_KEY"),
    ({"secure_cookies": False}, "SECURE_COOKIES"),
    ({"admin_password": "SYNTHETIC-not-a-real-password"}, "ADMIN_PASSWORD"),
    ({"public_url": None}, "PUBLIC_BASE_URL"),
    ({"public_url": "http://clients.tieout.example"}, "PUBLIC_BASE_URL"),
    ({"secrets_key": None}, "ACCOUNT_SECRETS_KEY"),
    ({"secrets_key": "x" * 40}, "ACCOUNT_SECRETS_KEY"),
    ({"mail_provider": "capture"}, "capture"),
    ({"trusted_proxy_hops": 0}, "TRUSTED_PROXY_HOPS"),
    ({"demo_allow_uploads": True}, "DEMO_ALLOW_UPLOADS"),
])
def test_missing_critical_settings_are_named(tmp_path, monkeypatch, change, word):
    problems = _check(dataclasses.replace(_good(tmp_path), **change), monkeypatch)
    assert problems and word in " ".join(problems)


@pytest.mark.parametrize("path", ["/tmp/tieout", "/var/tmp/x", "/dev/shm/x", "/definitely-temporary/x", "relative/dir"])
def test_temporary_or_relative_storage_is_refused(tmp_path, path):
    problems = config.deployment_problems(dataclasses.replace(_good(tmp_path), data_dir=Path(path)), temp_roots=("/definitely-temporary",))
    assert any("DATA_DIR" in p for p in problems), problems


def test_current_system_temporary_storage_is_refused(tmp_path):
    # Exercise the default production policy too, including Windows' temp root.
    data_dir = Path(tempfile.gettempdir()) / tmp_path.name
    problems = config.deployment_problems(dataclasses.replace(_good(tmp_path), data_dir=data_dir))
    assert any("DATA_DIR is temporary" in p for p in problems), problems


def _wsgi(env: dict) -> subprocess.CompletedProcess:
    clean = {k: v for k, v in os.environ.items() if k not in ("DEMO_MODE", "SECRET_KEY", "FLASK_SECRET_KEY", "DATA_DIR", "ADMIN_PASSWORD",
                                                              "SECURE_COOKIES", "RENDER", "TIEOUT_DEPLOYMENT", "DATABASE_URL")}
    return subprocess.run([sys.executable, "-c", "import intake.wsgi; print('STARTED')"], cwd=REPO / "tools", capture_output=True, text=True,
                          env={**clean, **env}, timeout=120)


def test_a_declared_real_client_server_will_not_start_when_misconfigured():
    d = tempfile.mkdtemp(prefix="tieout_wsgi_")
    r = _wsgi({"TIEOUT_DEPLOYMENT": "real-client", "DATA_DIR": d})
    assert r.returncode != 0 and "STARTED" not in r.stdout
    assert "SECRET_KEY" in r.stderr and "PUBLIC_BASE_URL" in r.stderr
    r = _wsgi({"RENDER": "true", "DATA_DIR": "/tmp/tieout"})
    assert r.returncode != 0 and "DATA_DIR" in r.stderr


def test_the_public_demo_and_local_use_still_start():
    d = tempfile.mkdtemp(prefix="tieout_wsgi_")
    assert "STARTED" in _wsgi({"DEMO_MODE": "true", "RENDER": "true", "DATA_DIR": d, "SECRET_KEY": "x" * 40}).stdout
    assert "STARTED" in _wsgi({"DATA_DIR": d, "DEMO_MODE": "false"}).stdout


def _deployment(data_dir: Path):
    """A non-demo deployment on throwaway files, used through its real routes."""
    from intake import auth
    from intake.web import create_app
    cfg = config.Settings(secret_key="test-only", demo_mode=False, demo_allow_uploads=False, data_dir=data_dir, port=0,
                          admin_password=None, database_url=None, secure_cookies=False)
    app = create_app(data_dir / "intake.db", settings=cfg)
    app.config["CSRF_ENABLED"] = False
    return app, auth


def _login(app, email, pw):
    from test_portal import _client
    return _client(app, email, pw)


def test_backup_and_restore_round_trip(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    app, auth = _deployment(live)
    conn = store.connect(live / "intake.db")
    pw = "SYNTHETIC-restore-test-pw"
    a = store.add_client(conn, "SYNTHETIC Restore Room", "tester")
    b = store.add_client(conn, "SYNTHETIC Other Room", "tester")
    conn.execute("INSERT OR REPLACE INTO engagements (client_id, nda_signed_on, nda_signer) VALUES (?,?,?)", (a, "2026-01-01", "SYNTHETIC"))
    conn.commit()
    portal_db.create_user(conn, "owner-a@example.com", "SYNTHETIC Owner A", "owner", auth.hash_password(pw), client_id=a)
    portal_db.create_user(conn, "owner-b@example.com", "SYNTHETIC Owner B", "owner", auth.hash_password(pw), client_id=b)
    portal_db.create_user(conn, "staff@example.com", "SYNTHETIC Staff", "staff", auth.hash_password(pw))
    owner_a = _login(app, "owner-a@example.com", pw)
    staff = _login(app, "staff@example.com", pw)
    body = b"SYNTHETIC,restore,check\n1,2,3\n"
    r = owner_a.post("/portal/upload", data={"files": (io.BytesIO(body), "SYNTHETIC restore.csv")}, content_type="multipart/form-data", follow_redirects=True)
    assert "SYNTHETIC restore.csv" in r.get_data(as_text=True)
    fid = portal_db.files(conn, a)[0]["id"]
    uid = store.client(conn, a)["uid"]
    assert staff.post(f"/demo/c/{uid}/releases", data={"kind": "sell_ready_report"}, follow_redirects=True).status_code == 200
    released = portal_db.releases(conn, a, active_only=True)
    assert released and released[0]["stored_path"]
    conn.close()

    archive = backup.create(live, tmp_path / "backups")
    if os.name == "posix":
        assert oct(archive.stat().st_mode)[-3:] == "600"

    existing = tmp_path / "occupied"
    existing.mkdir()
    (existing / "intake.db").write_bytes(b"DO NOT OVERWRITE")
    with pytest.raises(backup.BackupError):
        backup.restore(archive, existing)
    assert (existing / "intake.db").read_bytes() == b"DO NOT OVERWRITE"
    with pytest.raises(backup.BackupError):
        backup.restore(archive, live)

    target = tmp_path / "restored"
    result = backup.restore(archive, target)
    assert result["ok"] and result["files_verified"] == 1 and result["counts"]["clients"] == 2 and result["counts"]["releases"] == 1
    assert all(str(target) in x[0] for x in sqlite3.connect(target / "intake.db").execute("SELECT stored_path FROM owner_files"))

    # Take the original away: the restored copy must stand alone.
    shutil.rmtree(live / "uploads")
    app2, _ = _deployment(target)
    owner_a2, owner_b2, staff2 = _login(app2, "owner-a@example.com", pw), _login(app2, "owner-b@example.com", pw), _login(app2, "staff@example.com", pw)
    assert owner_a2.get(f"/portal/files/{fid}").data == body, "document access"
    assert owner_b2.get(f"/portal/files/{fid}").status_code in (403, 404), "room boundary"
    assert staff2.get(f"/demo/c/{uid}/files/{fid}").data == body
    assert owner_b2.get(f"/demo/c/{uid}/overview").status_code in (302, 403, 404), "permissions"
    reports = owner_a2.get("/portal/reports").get_data(as_text=True)
    assert "Sell-Ready Report" in reports, "release state"
    assert "Sell-Ready Report" not in owner_b2.get("/portal/reports").get_data(as_text=True)
    assert owner_a2.get(f"/portal/reports/{released[0]['id']}").data[:2] == b"PK"


def test_a_damaged_archive_is_refused(tmp_path):
    import tarfile
    live = tmp_path / "live"
    live.mkdir()
    conn = store.connect(live / "intake.db")
    conn.close()
    archive = backup.create(live, tmp_path / "b")
    bad = tmp_path / "bad.tar.gz"
    with tarfile.open(archive) as src, tarfile.open(bad, "w:gz") as dst:
        for m in src.getmembers():
            f = src.extractfile(m) if m.isfile() else None
            if m.name.endswith("intake.db"):
                data = f.read()[:-10] + b"0000000000"
                m.size = len(data)
                dst.addfile(m, io.BytesIO(data))
            else:
                dst.addfile(m, f)
    with pytest.raises(backup.BackupError):
        backup.restore(bad, tmp_path / "t")
    assert not (tmp_path / "t").exists() or not any((tmp_path / "t").iterdir())


def test_the_real_client_blueprint_is_separate_from_the_demo():
    demo_yaml = (REPO / "render.yaml").read_text(encoding="utf-8")
    real = (REPO / "render-real-client.yaml").read_text(encoding="utf-8")
    assert 'value: "true"                # synthetic rooms only' in demo_yaml and "/tmp/tieout" in demo_yaml
    assert 'key: DEMO_MODE\n        value: "false"' in real and "mountPath: /var/data" in real
    assert "/tmp" not in real and "--workers 1" in real and 'key: TIEOUT_DEPLOYMENT\n        value: real-client' in real
    assert "name: tieout\n" not in real, "must not share the demo service's name"


# ---------------------------------------------------------------- what opens accounts and real uploads

def _opened(tmp_path):
    return dataclasses.replace(_good(tmp_path), accounts_enabled=True, mail_provider="smtp", smtp_host="smtp.example",
                               mail_from="SYNTHETIC <noreply@tieout.example>",
                               backup_bucket="synthetic", backup_access_key="a", backup_secret_key="b", backup_key="z" * 40)


def _ready(tmp_path, monkeypatch, cfg):
    monkeypatch.setattr(config, "TEMP_ROOTS", ("/definitely-temporary",))
    monkeypatch.setattr(config, "_system_temp", lambda: "/definitely-temporary")
    monkeypatch.setenv("TIEOUT_CONTACT_EMAIL", "team@tieout.example")
    (tmp_path / "intake.db").parent.mkdir(exist_ok=True)
    store.connect(tmp_path / "intake.db").close()
    backup.init_storage(tmp_path, cfg.deployment)
    assert backup.prove_restore(tmp_path)["ok"]
    (tmp_path / ".offsite-status.json").write_text(json.dumps({"ok": True, "at": datetime.now(timezone.utc).isoformat(), "last_success_at": datetime.now(timezone.utc).isoformat()}))


def test_turning_off_demo_mode_opens_nothing(tmp_path):
    cfg = config.Settings(secret_key="x" * 40, demo_mode=False, demo_allow_uploads=False, data_dir=tmp_path, port=0,
                          admin_password=None, database_url=None)
    assert not config.accounts_open(cfg)


def test_the_demo_never_opens_even_when_told_to(tmp_path):
    cfg = dataclasses.replace(_opened(tmp_path), demo_mode=True, deployment="demo")
    assert not config.accounts_open(cfg) and not config.real_uploads_open(cfg)


def test_neon_is_not_evidence_that_accounts_or_documents_last(tmp_path, monkeypatch):
    """DATABASE_URL holds inquiries only. Temporary DATA_DIR stays refused with it set."""
    cfg = dataclasses.replace(_opened(tmp_path), database_url="postgresql://neon.example/synthetic", data_dir=Path("/tmp/tieout"))
    assert any("DATA_DIR" in p for p in config.opening_problems(cfg))
    assert not config.accounts_open(cfg) and not config.real_uploads_open(cfg)


def test_a_fully_prepared_server_opens(tmp_path, monkeypatch):
    cfg = _opened(tmp_path)
    _ready(tmp_path, monkeypatch, cfg)
    assert config.opening_problems(cfg) == []
    assert config.real_uploads_open(cfg)


def test_a_missing_disk_closes_accounts_and_uploads(tmp_path, monkeypatch):
    cfg = _opened(tmp_path)
    _ready(tmp_path, monkeypatch, cfg)
    (tmp_path / config.STORAGE_MARKER).unlink()
    assert any("persistent" in p for p in config.opening_problems(cfg))
    assert not config.real_uploads_open(cfg)


def test_a_stale_or_failed_restore_proof_closes_a_real_client_server(tmp_path, monkeypatch):
    cfg = _opened(tmp_path)
    _ready(tmp_path, monkeypatch, cfg)
    proof = tmp_path / config.RESTORE_PROOF
    proof.write_text(json.dumps({"ok": True, "at": "2020-01-01T00:00:00+00:00"}))
    assert any("restore" in p for p in config.opening_problems(cfg))
    proof.write_text(json.dumps({"ok": False, "at": datetime.now(timezone.utc).isoformat()}))
    assert any("restore" in p for p in config.opening_problems(cfg))


def test_staging_opens_accounts_but_never_real_uploads(tmp_path, monkeypatch):
    cfg = dataclasses.replace(_opened(tmp_path), deployment="staging")
    _ready(tmp_path, monkeypatch, cfg)
    assert config.accounts_open(cfg) and config.synthetic_only(cfg) and not config.real_uploads_open(cfg)


def test_a_marker_from_staging_does_not_open_real_clients(tmp_path, monkeypatch):
    cfg = dataclasses.replace(_opened(tmp_path), deployment="staging")
    _ready(tmp_path, monkeypatch, cfg)
    assert any("persistent" in p for p in config.opening_problems(dataclasses.replace(cfg, deployment="real-client")))


def test_init_storage_refuses_to_run_twice(tmp_path):
    backup.init_storage(tmp_path, "staging")
    with pytest.raises(backup.BackupError):
        backup.init_storage(tmp_path, "staging")


@pytest.mark.parametrize("blueprint", ["render.yaml", "render-real-client.yaml", "render-staging.yaml"])
def test_every_blueprint_runs_one_worker_and_one_thread(blueprint):
    """The app shares one SQLite connection. Concurrent requests on it were reproduced returning 500s."""
    start = next(line for line in (REPO / blueprint).read_text().splitlines() if "startCommand" in line)
    assert "--workers 1" in start and "--threads 1" in start


def test_simultaneous_requests_do_not_break_the_shared_connection(tmp_path):
    """Repro of a real failure: on a threaded server, a page and its stylesheet fetched together returned 500s."""
    import threading

    import requests
    from werkzeug.serving import make_server

    from intake.web import create_app
    cfg = config.Settings(secret_key="test-only", demo_mode=True, demo_allow_uploads=False, data_dir=tmp_path, port=0, admin_password=None,
                          database_url=None, secure_cookies=False)
    server = make_server("127.0.0.1", 0, create_app(tmp_path / "intake.db", settings=cfg), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base, codes = f"http://127.0.0.1:{server.server_port}", []

    def hit():
        for path in ("/", "/assets/tieout.css", "/login", "/healthz", "/sample-report") * 3:
            codes.append(requests.get(base + path, timeout=60).status_code)
    threads = [threading.Thread(target=hit) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    server.shutdown()
    assert len(codes) == 120 and set(codes) == {200}


def test_the_health_check_names_the_running_commit_and_schema(tmp_path, monkeypatch):
    from intake.web import create_app
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abcdef1234567890")
    cfg = config.Settings(secret_key="test-only", demo_mode=True, demo_allow_uploads=False, data_dir=tmp_path, port=0, admin_password=None,
                          database_url=None, secure_cookies=False)
    body = create_app(tmp_path / "intake.db", settings=cfg).test_client().get("/healthz").get_json()
    assert body["commit"] == "abcdef1" and body["schema"] == store.SCHEMA_VERSION and body["status"] == "ok"
