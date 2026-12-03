"""Repro of the December 3, 2026 sign-in outage: two connections on one SQLite file, as in production.

The site holds one long-lived connection; the mail worker (notify.start_worker) holds another and begins a
write transaction every 20 seconds even when the outbox is empty. With a rollback journal (TRUNCATE), the
worker's commit needs an exclusive lock and waits on any read statement the site has left open; the site's
next write (the login rate limiter) then fails at once with "database is locked", because SQLite refuses to
let a reader wait for a pending writer. In WAL mode the two never block each other that way.
"""
from __future__ import annotations

import sqlite3
import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

from intake import store  # noqa: E402


def _site_and_worker(db, journal_mode, monkeypatch):
    monkeypatch.setattr(store, "JOURNAL_MODE", journal_mode)
    site = store.connect(db)
    worker = sqlite3.connect(db, timeout=store.BUSY_TIMEOUT, check_same_thread=False)
    worker.execute(f"PRAGMA journal_mode={journal_mode}")
    for i in range(3):
        store.log(site, "SYNTHETIC setup", f"row {i}")
    return site, worker


def _worker_commit_in_background(worker):
    done = threading.Event()

    def go():
        worker.execute("UPDATE outbox SET status='queued' WHERE status='sending' AND claimed_at < '0'")   # matches no row
        worker.commit()
        done.set()
    threading.Thread(target=go, daemon=True).start()
    return done


def test_wal_lets_the_site_write_while_the_worker_commits(tmp_path, monkeypatch):
    site, worker = _site_and_worker(tmp_path / "intake.db", "WAL", monkeypatch)
    assert site.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    open_read = site.execute("SELECT * FROM access_log")     # a statement left mid-way, as a view can
    open_read.fetchone()
    done = _worker_commit_in_background(worker)
    assert done.wait(5), "the worker's commit must not wait on the site's open read"
    store.log(site, "SYNTHETIC owner", "login")              # the write that failed in production
    assert site.execute("SELECT COUNT(*) FROM access_log").fetchone()[0] == 4
    site.close()
    worker.close()


def test_rollback_journal_reproduces_the_outage(tmp_path, monkeypatch):
    """Kept so the failure stays visible: this is what production did before JOURNAL_MODE became WAL."""
    site, worker = _site_and_worker(tmp_path / "intake.db", "TRUNCATE", monkeypatch)
    open_read = site.execute("SELECT * FROM access_log")
    open_read.fetchone()
    done = _worker_commit_in_background(worker)
    assert not done.wait(0.5), "with a rollback journal the worker's commit waits on the open read"
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        store.log(site, "SYNTHETIC owner", "login")
    # The failed write leaves the site inside a transaction that still holds its read lock, so the worker stays
    # blocked and every later write fails the same way: the loop production was in. Rolling back (as the app's
    # teardown now does on an error) and finishing the read releases it.
    assert site.in_transaction
    open_read.close()
    assert not done.wait(0.5), "the open transaction alone keeps the worker waiting"
    site.rollback()
    assert done.wait(5)
    site.close()
    worker.close()


def test_successful_request_releases_an_unfinished_write(tmp_path, monkeypatch):
    from flask import g
    from intake.web import create_app

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DEMO_MODE", "false")
    db = tmp_path / "intake.db"
    app = create_app(db)

    @app.after_request
    def simulate_unfinished_write(response):
        g.room_db.execute("INSERT INTO rate_events VALUES (?,?)", ("unfinished", 0))
        return response

    assert app.test_client().get("/healthz").status_code == 200
    other = sqlite3.connect(db, timeout=0)
    try:
        other.execute("BEGIN IMMEDIATE")
        assert other.execute("SELECT COUNT(*) FROM rate_events WHERE key='unfinished'").fetchone()[0] == 0
    finally:
        other.close()
