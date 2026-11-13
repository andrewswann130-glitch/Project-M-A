"""Malformed launch evidence must close the gate, using SYNTHETIC local files only."""
from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

from intake import config, offsite  # noqa: E402

NOW = datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc)


class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz is not None else NOW.replace(tzinfo=None)


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "datetime", FixedDatetime)
    return config.Settings(secret_key="SYNTHETIC-session-" + "s" * 40, demo_mode=False, demo_allow_uploads=False,
                           data_dir=tmp_path, port=0, admin_password=None, database_url=None, secure_cookies=True,
                           deployment="real-client", public_url="https://clients.tieout.example",
                           secrets_key="SYNTHETIC-account-" + "a" * 40, trusted_proxy_hops=1, accounts_enabled=True,
                           mail_provider="smtp", smtp_host="smtp.example.test", mail_from="synthetic@example.test")


def _write(cfg, name, value):
    (cfg.data_dir / name).write_text(json.dumps(value), encoding="utf-8")


@pytest.mark.parametrize("value", [None, [], ["real-client"], "real-client", 5, True, {},
                                  {"deployment": "staging"}, {"deployment": ["real-client"]}])
def test_malformed_or_wrong_storage_marker_closes_the_gate(cfg, value):
    _write(cfg, config.STORAGE_MARKER, value)
    assert config.storage_marker_ok(cfg) is False


def test_matching_storage_marker_is_still_accepted(cfg):
    _write(cfg, config.STORAGE_MARKER, {"deployment": cfg.deployment})
    assert config.storage_marker_ok(cfg) is True


@pytest.mark.parametrize("value", [None, [], "proof", 5, True, {}, {"ok": True}, {"at": NOW.isoformat()}])
def test_malformed_restore_proof_closes_the_gate(cfg, value):
    _write(cfg, config.RESTORE_PROOF, value)
    assert config.restore_proof_ok(cfg) is False


@pytest.mark.parametrize("at", [None, [], {}, 5, True, "", "not-a-time", NOW.replace(tzinfo=None).isoformat(),
                               (NOW + timedelta(seconds=1)).isoformat(),
                               (NOW - timedelta(days=config.RESTORE_PROOF_MAX_DAYS)).isoformat()])
def test_invalid_future_or_expired_restore_time_closes_the_gate(cfg, at):
    _write(cfg, config.RESTORE_PROOF, {"ok": True, "at": at})
    assert config.restore_proof_ok(cfg) is False


@pytest.mark.parametrize("ok", [False, None, 0, 1, "false", "true", [], {}])
def test_restore_proof_requires_an_actual_success_boolean(cfg, ok):
    _write(cfg, config.RESTORE_PROOF, {"ok": ok, "at": NOW.isoformat()})
    assert config.restore_proof_ok(cfg) is False


@pytest.mark.parametrize("at", [NOW, NOW - timedelta(days=1),
                               NOW - timedelta(days=config.RESTORE_PROOF_MAX_DAYS) + timedelta(seconds=1),
                               NOW.astimezone(timezone(timedelta(hours=-5)))])
def test_recent_aware_restore_proof_is_still_accepted(cfg, at):
    _write(cfg, config.RESTORE_PROOF, {"ok": True, "at": at.isoformat()})
    assert config.restore_proof_ok(cfg) is True


@pytest.mark.parametrize("filename,check", [(config.STORAGE_MARKER, config.storage_marker_ok),
                                           (config.RESTORE_PROOF, config.restore_proof_ok)])
def test_missing_or_invalid_json_evidence_closes_the_gate(cfg, filename, check):
    assert check(cfg) is False
    (cfg.data_dir / filename).write_text("{broken", encoding="utf-8")
    assert check(cfg) is False


def test_readiness_reports_invalid_evidence_instead_of_raising(cfg, monkeypatch):
    monkeypatch.setattr(config, "TEMP_ROOTS", ("/definitely-temporary",))
    monkeypatch.setattr(config, "_system_temp", lambda: "/definitely-temporary")
    monkeypatch.setenv("TIEOUT_CONTACT_EMAIL", "support@example.test")
    _write(cfg, config.STORAGE_MARKER, [])
    _write(cfg, config.RESTORE_PROOF, {"ok": True, "at": None})
    problems = config.opening_problems(cfg)
    assert any("persistent" in p for p in problems)
    assert any("restore" in p for p in problems)
    assert not config.accounts_open(cfg)
    assert not config.real_uploads_open(cfg)


@pytest.mark.parametrize("value", [None, [], "status", 5, True])
def test_non_mapping_offsite_status_is_ignored(cfg, value):
    _write(cfg, offsite.STATUS_FILE, value)
    assert offsite.status(cfg.data_dir) == {}
    assert offsite.recent(cfg.data_dir, now=NOW) is False


@pytest.mark.parametrize("at", [None, [], {}, 5, True, "not-a-time", NOW.replace(tzinfo=None).isoformat(),
                               (NOW + timedelta(seconds=1)).isoformat(),
                               (NOW - timedelta(hours=offsite.MAX_AGE_HOURS)).isoformat()])
def test_invalid_future_or_expired_offsite_success_is_not_recent(cfg, at):
    _write(cfg, offsite.STATUS_FILE, {"last_success_at": at})
    assert offsite.recent(cfg.data_dir, now=NOW) is False


def test_recent_offsite_success_survives_a_later_failed_attempt(cfg):
    _write(cfg, offsite.STATUS_FILE, {"ok": False, "at": NOW.isoformat(),
                                    "last_success_at": (NOW - timedelta(hours=1)).isoformat()})
    assert offsite.recent(cfg.data_dir, now=NOW) is True


@pytest.mark.parametrize("value", [[], {"at": "not-a-time"}, {"at": NOW.replace(tzinfo=None).isoformat()},
                                  {"at": (NOW + timedelta(days=1)).isoformat()}])
def test_worker_retries_when_status_is_malformed_or_future(cfg, monkeypatch, value):
    _write(cfg, offsite.STATUS_FILE, value)
    monkeypatch.setattr(offsite, "datetime", FixedDatetime)
    ran = threading.Event()
    monkeypatch.setattr(offsite, "run_once", lambda *args: ran.set())
    worker = offsite.start_worker(cfg, every=3600, store=object())
    try:
        assert ran.wait(1), "Invalid status must not disable the backup worker"
    finally:
        worker.stop.set()
        worker.join(2)


def test_failed_status_write_does_not_kill_the_backup_worker(cfg, monkeypatch):
    attempts = []
    retried = threading.Event()

    def run(*args):
        attempts.append(1)
        if len(attempts) >= 2:
            retried.set()
        raise OSError("SYNTHETIC status write failure")

    def record(*args, **kwargs):
        raise OSError("SYNTHETIC status write failure")

    monkeypatch.setattr(offsite, "run_once", run)
    monkeypatch.setattr(offsite, "_record", record)
    worker = offsite.start_worker(cfg, every=.01, store=object())
    try:
        assert retried.wait(1), "A status write failure must leave later backup attempts running"
    finally:
        worker.stop.set()
        worker.join(2)


def test_failed_status_replacement_preserves_previous_complete_evidence(cfg, monkeypatch):
    before = {"ok": True, "at": NOW.isoformat(), "last_success_at": NOW.isoformat()}
    _write(cfg, offsite.STATUS_FILE, before)
    original_replace = Path.replace

    def fail_status_replace(path, target):
        if Path(target).name == offsite.STATUS_FILE:
            raise OSError("SYNTHETIC interrupted status replacement")
        return original_replace(path, target)

    monkeypatch.setattr(Path, "replace", fail_status_replace)
    with pytest.raises(OSError, match="SYNTHETIC interrupted"):
        offsite._record(cfg.data_dir, ok=False, at=NOW.isoformat(), error="SYNTHETIC")
    assert offsite.status(cfg.data_dir) == before
    assert sorted(p.name for p in cfg.data_dir.iterdir()) == [offsite.STATUS_FILE]
