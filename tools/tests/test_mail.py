"""The mail queue: states, retries, duplicates, what email may contain. Uses a fake transport; nothing is sent.
All addresses are synthetic."""
from __future__ import annotations

import dataclasses
import smtplib
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import auth, config, notify, portal_db, store  # noqa: E402


class Fake:
    name = "fake"
    delivers = True

    def __init__(self, fail_with=None):
        self.sent, self.fail_with = [], fail_with

    def send(self, msg):
        if self.fail_with:
            raise self.fail_with
        self.sent.append(msg)
        return f"ref-{len(self.sent)}"


@pytest.fixture
def world(tmp_path):
    cfg = config.Settings(secret_key="s" * 40, demo_mode=False, demo_allow_uploads=False, data_dir=tmp_path, port=0,
                          admin_password=None, database_url=None, secrets_key="k" * 40, mail_provider="capture",
                          mail_from="SYNTHETIC <noreply@tieout.example>")
    notify.configure(cfg)
    conn = store.connect(tmp_path / "intake.db")
    yield conn, cfg
    conn.close()
    notify.configure(dataclasses.replace(cfg, mail_provider="outbox"))


def _row(conn, rid):
    return dict(conn.execute("SELECT * FROM outbox WHERE id=?", (rid,)).fetchone())


def _due_now(conn, rid):
    conn.execute("UPDATE outbox SET next_attempt_at=? WHERE id=?", ("2000-01-01T00:00:00+00:00", rid))
    conn.commit()


def test_acceptance_is_recorded_as_acceptance_not_delivery(world):
    conn, cfg = world
    rid = notify.send(conn, "x", "a@example.test", "Subject", "Body")[0]
    assert _row(conn, rid)["status"] == "queued"
    fake = Fake()
    assert notify.deliver_due(conn, cfg, fake)["accepted"] == 1
    r = _row(conn, rid)
    assert r["status"] == "accepted" and r["accepted_at"] and r["delivered_at"] is None and r["provider_ref"] == "ref-1"
    assert "Accepted" in notify.outbox(conn)[0]["status_words"] and "Delivered" not in notify.outbox(conn)[0]["status_words"]


def test_delivery_only_comes_from_a_provider_report(world):
    conn, cfg = world
    rid = notify.send(conn, "x", "a@example.test", "S", "B")[0]
    assert notify.mark_event(conn, rid, "delivered") is False       # not accepted yet
    notify.deliver_due(conn, cfg, Fake())
    assert notify.mark_event(conn, rid, "delivered") is True
    assert _row(conn, rid)["status"] == "delivered"


def test_a_bounce_after_acceptance_is_a_failure(world):
    conn, cfg = world
    rid = notify.send(conn, "x", "a@example.test", "S", "B")[0]
    notify.deliver_due(conn, cfg, Fake())
    assert notify.mark_event(conn, rid, "failed", "bounced") and _row(conn, rid)["status"] == "failed"


def test_temporary_failures_retry_with_a_bound_then_fail(world):
    conn, cfg = world
    rid = notify.send(conn, "x", "a@example.test", "S", "B")[0]
    fake = Fake(fail_with=smtplib.SMTPServerDisconnected("lost a@example.test secret-password"))
    for attempt in range(1, notify.MAX_ATTEMPTS + 1):
        _due_now(conn, rid)
        notify.deliver_due(conn, cfg, fake)
        r = _row(conn, rid)
        assert r["attempts"] == attempt
        assert r["status"] == ("failed" if attempt == notify.MAX_ATTEMPTS else "queued")
    assert notify.deliver_due(conn, cfg, fake) == {"accepted": 0, "retry": 0, "failed": 0}
    assert "secret-password" not in r["last_error"] and "a@example.test" not in r["last_error"]
    assert r["last_error"] == "SMTPServerDisconnected"


def test_a_retry_waits_instead_of_hammering(world):
    conn, cfg = world
    rid = notify.send(conn, "x", "a@example.test", "S", "B")[0]
    notify.deliver_due(conn, cfg, Fake(fail_with=OSError("down")))
    assert _row(conn, rid)["next_attempt_at"] > portal_db.now()
    fake = Fake()
    assert notify.deliver_due(conn, cfg, fake)["accepted"] == 0 and not fake.sent


def test_a_permanent_refusal_fails_at_once(world):
    conn, cfg = world
    rid = notify.send(conn, "x", "a@example.test", "S", "B")[0]
    notify.deliver_due(conn, cfg, Fake(fail_with=notify.Permanent("recipient refused")))
    r = _row(conn, rid)
    assert r["status"] == "failed" and r["attempts"] == 1


def test_the_same_event_cannot_queue_twice(world):
    conn, cfg = world
    assert len(notify.send(conn, "x", "a@example.test", "S", "B", dedupe="release:7")) == 1
    assert notify.send(conn, "x", "a@example.test", "S", "B", dedupe="release:7") == []
    assert len(notify.send(conn, "x", "b@example.test", "S", "B", dedupe="release:7")) == 1


def test_a_row_can_be_claimed_only_once_across_connections(world, tmp_path):
    conn, cfg = world
    rid = notify.send(conn, "x", "a@example.test", "S", "B")[0]
    other = sqlite3.connect(tmp_path / "intake.db", timeout=10)
    assert notify._claim(conn, rid) is True
    assert notify._claim(other, rid) is False
    other.close()


def test_two_workers_send_one_message_once(world, tmp_path):
    conn, cfg = world
    notify.send(conn, "x", "a@example.test", "S", "B")
    other = sqlite3.connect(tmp_path / "intake.db", timeout=10)
    other.row_factory = sqlite3.Row
    f1, f2 = Fake(), Fake()
    notify.deliver_due(conn, cfg, f1)
    notify.deliver_due(other, cfg, f2)
    other.close()
    assert len(f1.sent) + len(f2.sent) == 1


def test_a_crash_mid_send_returns_the_row_to_the_queue(world):
    conn, cfg = world
    rid = notify.send(conn, "x", "a@example.test", "S", "B")[0]
    notify._claim(conn, rid)
    conn.execute("UPDATE outbox SET claimed_at=? WHERE id=?",
                 ((datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds"), rid))
    conn.commit()
    fake = Fake()
    notify.deliver_due(conn, cfg, fake)
    assert len(fake.sent) == 1 and _row(conn, rid)["status"] == "accepted"
    assert fake.sent[0]["Message-ID"].startswith(f"<tieout-{rid}-")     # stable, so a receiver can spot a resend


def test_an_action_link_is_never_stored_readably(world):
    conn, cfg = world
    link = "https://clients.tieout.example/reset/SECRET-TOKEN-VALUE"
    rid = notify.send(conn, "reset", "a@example.test", "Reset", f"Use this: {notify.ACTION_MARK}\n", action=link, sealer=notify.box(cfg))[0]
    raw = _row(conn, rid)
    assert "SECRET-TOKEN-VALUE" not in " ".join(str(v) for v in raw.values())
    assert "SECRET-TOKEN-VALUE" not in " ".join(str(v) for v in notify.outbox(conn)[0].values())
    fake = Fake()
    notify.deliver_due(conn, cfg, fake)
    assert link in fake.sent[0].get_content()
    assert _row(conn, rid)["action_sealed"] is None                      # erased once accepted


def test_a_link_can_expire_in_the_queue(world):
    conn, cfg = world
    rid = notify.send(conn, "reset", "a@example.test", "Reset", notify.ACTION_MARK, action="https://x/reset/t", sealer=notify.box(cfg),
                      action_expires="2000-01-01T00:00:00+00:00")[0]
    fake = Fake()
    notify.deliver_due(conn, cfg, fake)
    r = _row(conn, rid)
    assert not fake.sent and r["status"] == "failed" and "expired" in r["last_error"] and r["action_sealed"] is None


def test_a_changed_key_fails_visibly_rather_than_sending_garbage(world):
    conn, cfg = world
    rid = notify.send(conn, "reset", "a@example.test", "Reset", notify.ACTION_MARK, action="https://x/reset/t", sealer=notify.box(cfg))[0]
    fake = Fake()
    notify.deliver_due(conn, dataclasses.replace(cfg, secrets_key="z" * 40), fake)
    assert not fake.sent and "ACCOUNT_SECRETS_KEY" in _row(conn, rid)["last_error"]


def test_staff_retry_resends_plain_notices_but_never_a_lost_link(world):
    conn, cfg = world
    plain = notify.send(conn, "x", "a@example.test", "S", "B")[0]
    linked = notify.send(conn, "reset", "b@example.test", "R", notify.ACTION_MARK, action="https://x/r/t", sealer=notify.box(cfg))[0]
    notify.deliver_due(conn, cfg, Fake(fail_with=notify.Permanent("refused")))
    assert notify.retry(conn, plain) is None and _row(conn, plain)["status"] == "queued"
    assert "new invitation" in notify.retry(conn, linked)


def test_without_a_provider_nothing_is_ever_sent_later(world):
    conn, cfg = world
    notify.configure(dataclasses.replace(cfg, mail_provider="outbox"))
    rid = notify.send(conn, "x", "a@example.test", "S", "B")[0]
    assert _row(conn, rid)["status"] == "not_sent"
    notify.configure(cfg)
    fake = Fake()
    notify.deliver_due(conn, cfg, fake)
    assert not fake.sent and _row(conn, rid)["status"] == "not_sent"


def test_notices_carry_no_private_content(world):
    conn, cfg = world
    cid = store.add_client(conn, "SYNTHETIC Private Name LLC", "setup")
    portal_db.create_user(conn, "owner@example.test", "Owner", "owner", auth.hash_password("synthetic-password-1"), client_id=cid)
    portal_db.create_user(conn, "staff@example.test", "Staff", "staff", auth.hash_password("synthetic-password-1"))
    room = store.client(conn, cid)
    notify.new_request(conn, room, "What was the $482,113 payment to the lender?")
    notify.released(conn, room, "Sell-Ready Report")
    notify.new_upload(conn, room, "Owner", ["2025 tax return.pdf"])
    notify.new_answer(conn, room)
    text = " ".join(f"{r['subject']} {r['body']}" for r in notify.outbox(conn))
    for private in ("482,113", "Private Name", "tax return", "lender"):
        assert private not in text


def test_notification_preferences_are_honored_for_notices(world):
    conn, cfg = world
    cid = store.add_client(conn, "SYNTHETIC Prefs", "setup")
    uid = portal_db.create_user(conn, "owner@example.test", "Owner", "owner", auth.hash_password("synthetic-password-1"), client_id=cid)
    conn.execute("UPDATE users SET notify_questions=0 WHERE id=?", (uid,))
    conn.commit()
    notify.new_request(conn, store.client(conn, cid))
    notify.released(conn, store.client(conn, cid))
    assert [r["kind"] for r in notify.outbox(conn)] == ["released"]


def test_a_header_injection_address_is_dropped(world):
    conn, cfg = world
    assert notify.send(conn, "x", "a@example.test\r\nBcc: b@example.test", "S", "B") == []


def test_smtp_requires_an_encrypted_connection_with_the_certificate_checked(world, monkeypatch):
    conn, cfg = world
    seen = {}

    class Conn:
        def __init__(self, host, port, timeout=None):
            seen["host"] = host

        def starttls(self, context=None):
            seen["verify"] = context.check_hostname

        def login(self, u, p):
            seen["login"] = u

        def send_message(self, m):
            seen["sent"] = True

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(notify.smtplib, "SMTP", Conn)
    smtp_cfg = dataclasses.replace(cfg, mail_provider="smtp", smtp_host="smtp.example.test", smtp_username="synthetic", smtp_password="synthetic")
    notify.send(conn, "x", "a@example.test", "S", "B")
    assert notify.deliver_due(conn, smtp_cfg)["accepted"] == 1
    assert seen == {"host": "smtp.example.test", "verify": True, "login": "synthetic", "sent": True}


def test_old_outbox_rows_are_scrubbed_and_never_sent(tmp_path):
    db = tmp_path / "intake.db"
    conn = store.connect(db)
    conn.execute("ALTER TABLE outbox RENAME COLUMN status TO status_old")
    conn.execute("INSERT INTO outbox (to_email, subject, body, kind, created_at, provider, status_old) VALUES "
                 "('a@example.test','Invite','Use http://x/invite/RAWTOKEN within 7 days','invite','2026-10-01','outbox','x')")
    conn.commit()
    conn.close()
    conn = store.connect(db)
    r = dict(conn.execute("SELECT * FROM outbox").fetchone())
    assert r["status"] == "not_sent" and "RAWTOKEN" not in r["body"] and "within 7 days" in r["body"]
    conn.close()


def test_the_worker_thread_delivers_on_its_own_connection(world, tmp_path):
    """The path a server uses: queued by a request, sent by the worker, no help from the test. Capture writes a file."""
    conn, cfg = world
    rid = notify.send(conn, "x", "worker@example.test", "SYNTHETIC worker check", "Body")[0]
    worker = notify.start_worker(tmp_path / "intake.db", cfg, every=0.05)
    assert worker is not None
    for _ in range(100):
        if _row(conn, rid)["status"] == "accepted":
            break
        time.sleep(0.05)
    worker.stop.set()
    worker.join(5)
    assert _row(conn, rid)["status"] == "accepted"
    captured = list((tmp_path / "mail_capture").glob("*.eml"))
    assert len(captured) == 1 and b"SYNTHETIC worker check" in captured[0].read_bytes()


def test_no_worker_starts_where_mail_cannot_go_out(world):
    _, cfg = world
    assert notify.start_worker("unused", dataclasses.replace(cfg, mail_provider="outbox")) is None
