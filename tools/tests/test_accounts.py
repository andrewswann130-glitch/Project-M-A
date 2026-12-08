"""Accounts, tokens, invitations, MFA and approval, mostly through their failure paths. CSRF stays ON here, as in production.
Everything is synthetic, and a fake transport stands in for email. Nothing is sent."""
from __future__ import annotations

import dataclasses
import io
import json
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pyotp
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import account_web, accounts, auth, config, notify, portal_db, store  # noqa: E402
from intake.web import create_app  # noqa: E402

PW = "synthetic long passphrase one"
PW2 = "synthetic long passphrase two"
CSV = b"Month,Revenue\nJan,100\n"          # text the site can read; PDF below has no readable text
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n" + b"Profit and loss statement 2025 " * 20


class Fake:
    name = "fake"
    delivers = True

    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append(msg)
        return f"ref-{len(self.sent)}"


class World:
    def __init__(self, d: Path, **change):
        fields = dict(secret_key="s" * 40, demo_mode=False, demo_allow_uploads=False, data_dir=d, port=0, admin_password=None,
                      database_url=None, secrets_key="k" * 40, accounts_enabled=True, mail_provider="capture", deployment="local")
        fields.update(change)
        self.cfg = config.Settings(**fields)
        self.d = d
        self.app = create_app(d / "intake.db", settings=self.cfg)
        self.conn = store.connect(d / "intake.db")
        self.fake = Fake()
        self.room_a = store.add_client(self.conn, "SYNTHETIC Room A", "setup")
        self.room_b = store.add_client(self.conn, "SYNTHETIC Room B", "setup")
        portal_db.seed_checklist(self.conn, self.room_a, "setup")
        portal_db.create_user(self.conn, "staff@example.test", "Staff One", "staff", auth.hash_password(PW))
        portal_db.create_user(self.conn, "boss@example.test", "Staff Two", "staff", auth.hash_password(PW))
        portal_db.create_user(self.conn, "owner.b@example.test", "Owner B", "owner", auth.hash_password(PW), client_id=self.room_b)

    def client(self):
        return self.app.test_client()

    def post(self, c, url, data=None, **kw):
        with c.session_transaction() as s:
            tok = s.get("_csrf")
        if not tok:
            c.get("/login")
            with c.session_transaction() as s:
                tok = s.get("_csrf")
        return c.post(url, data={**(data or {}), "csrf_token": tok}, **kw)

    def login(self, email, pw=PW):
        c = self.client()
        r = self.post(c, "/login", {"email": email, "password": pw})
        assert r.status_code == 302 and "/login" not in r.headers["Location"], (email, r.status_code, r.headers.get("Location"))
        return c

    def register(self, email="new@example.test", pw=PW, name="New Person", **more):
        return self.post(self.client(), "/register", {"name": name, "email": email, "password": pw, "confirm": pw, "ack_scope": "1", "ack_privacy": "1", **more})

    def deliver(self):
        notify.deliver_due(self.conn, self.cfg, self.fake)
        for row in self.conn.execute("SELECT id FROM outbox WHERE status='queued'").fetchall():
            self.conn.execute("UPDATE outbox SET next_attempt_at='2000-01-01' WHERE id=?", (row[0],))
        self.conn.commit()

    def link(self, to, path_part):
        self.deliver()
        for m in reversed(self.fake.sent):
            if m["To"] == to:
                hit = re.search(rf"https?://\S*/{path_part}/(\S+)", m.get_content())
                if hit:
                    return f"/{path_part}/{hit.group(1)}"
        raise AssertionError(f"no {path_part} link to {to}")

    def verified_pending(self, email="new@example.test"):
        self.register(email)
        c = self.client()
        assert self.post(c, self.link(email, "verify")).status_code == 302
        return portal_db.user_by_email(self.conn, email)

    def age_token(self, purpose):
        self.conn.execute("UPDATE account_tokens SET expires_at='2000-01-01T00:00:00+00:00' WHERE purpose=?", (purpose,))
        self.conn.commit()


@pytest.fixture
def w(tmp_path):
    world = World(tmp_path)
    yield world
    world.conn.close()
    notify.configure(dataclasses.replace(world.cfg, mail_provider="outbox"))


# ---------------------------------------------------------------- registration

def test_registering_creates_a_pending_identity_with_no_access(w):
    r = w.register()
    assert r.status_code == 302 and r.headers["Location"].endswith("/register/sent")
    u = portal_db.user_by_email(w.conn, "new@example.test")
    assert u["role"] == "pending" and u["client_id"] is None and not u["email_verified_at"] and u["password_hash"] != PW
    c = w.login("new@example.test")
    assert c.get("/account/status").status_code == 200
    for path in ("/demo", f"/demo/c/{store.client(w.conn, w.room_a)['uid']}/client", "/ops", "/pipeline"):
        assert c.get(path).status_code == 403, path
    assert "/account/status" in c.get("/portal").headers["Location"]
    assert "/account/status" in c.get("/portal/documents").headers["Location"]


def test_a_pending_account_cannot_post_into_a_room(w):
    u = w.verified_pending()
    assert u["role"] == "pending"
    c = w.login("new@example.test")
    r = w.post(c, "/portal/upload", {"files": (io.BytesIO(PDF), "x.pdf")}, content_type="multipart/form-data")
    assert r.status_code == 403
    assert not portal_db.files(w.conn, w.room_a)


def test_forged_registration_fields_are_ignored(w):
    room = store.client(w.conn, w.room_a)
    w.register(role="staff", client_id=str(w.room_a), room=room["uid"], active="1", email_verified_at="2020")
    u = portal_db.user_by_email(w.conn, "new@example.test")
    assert u["role"] == "pending" and u["client_id"] is None and u["email_verified_at"] is None


def test_a_company_email_domain_never_matches_a_room(w):
    conn = w.conn
    conn.execute("UPDATE clients SET name='Example Test' WHERE id=?", (w.room_a,))
    conn.commit()
    w.verified_pending("owner@example.test")
    assert portal_db.user_by_email(conn, "owner@example.test")["client_id"] is None


def test_registration_answers_the_same_for_new_and_existing_addresses(w):
    new, existing = w.register("fresh@example.test"), w.register("owner.b@example.test")
    assert (new.status_code, new.headers["Location"]) == (existing.status_code, existing.headers["Location"])
    assert w.client().get("/register/sent").get_data(as_text=True).count("If this email can be used") == 1
    before = portal_db.user_by_email(w.conn, "owner.b@example.test")
    assert auth.check_password(before, PW)        # no overwrite
    w.deliver()
    assert "already have" in next(m for m in w.fake.sent if m["To"] == "owner.b@example.test").get_content()


def test_registering_over_an_unconfirmed_account_never_replaces_its_password(w):
    """Someone can't plant a password on your address and have you confirm it for them: the second registration
    gets a reset link, so whoever controls the mailbox takes control."""
    w.register("target@example.test", pw=PW)
    first = portal_db.user_by_email(w.conn, "target@example.test")["password_hash"]
    w.register("target@example.test", pw=PW2)
    assert portal_db.user_by_email(w.conn, "target@example.test")["password_hash"] == first
    assert w.link("target@example.test", "reset")


@pytest.mark.parametrize("change, word", [
    ({"pw": "too short"}, "15 characters"), ({"name": ""}, "name"), ({"email": "not-an-email"}, "valid email"),
    ({"pw": "a" * 20}, "too easy"), ({"pw": "password" * 3}, "too easy"), ({"pw": "x" * 300}, "at most")])
def test_bad_registrations_say_why_and_create_nothing(w, change, word):
    n = w.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    r = w.register(**change)
    assert r.status_code == 400 and word in r.get_data(as_text=True)
    assert w.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == n


def test_acknowledgments_are_required(w):
    r = w.post(w.client(), "/register", {"name": "N", "email": "n@example.test", "password": PW, "confirm": PW})
    assert r.status_code == 400 and not portal_db.user_by_email(w.conn, "n@example.test")


def test_the_hidden_field_stops_a_bot_quietly(w):
    assert w.register("bot@example.test", website="spam").status_code == 302
    assert not portal_db.user_by_email(w.conn, "bot@example.test")


def test_registration_is_closed_when_the_server_is_not_open(tmp_path):
    world = World(tmp_path, accounts_enabled=False)
    assert "aren't open" in world.client().get("/register").get_data(as_text=True)
    assert world.register().status_code == 403
    assert 'href="/register"' not in world.client().get("/login").get_data(as_text=True)   # no create-account button either
    assert not portal_db.user_by_email(world.conn, "new@example.test")
    world.conn.close()


# ---------------------------------------------------------------- tokens: every way one can be bad

def test_the_sign_in_page_offers_a_create_account_button_when_open(w):
    page = w.client().get("/login").get_data(as_text=True)
    assert 'class="btn secondary" href="/register"' in page and "Create an account" in page


def test_opening_a_verify_link_changes_nothing_and_posting_it_works_once(w):
    w.register()
    link = w.link("new@example.test", "verify")
    assert w.client().get(link).status_code == 200                       # a mail scanner opening it
    assert not portal_db.user_by_email(w.conn, "new@example.test")["email_verified_at"]
    r = w.post(w.client(), link)
    assert r.status_code == 302 and "/login" in r.headers["Location"]     # confirming doesn't sign anyone in
    assert portal_db.user_by_email(w.conn, "new@example.test")["email_verified_at"]
    assert w.post(w.client(), link).status_code == 410
    assert "already been used" in w.client().get(link).get_data(as_text=True)


def test_an_expired_token_is_refused(w):
    w.register()
    link = w.link("new@example.test", "verify")
    w.age_token("verify_email")
    assert w.post(w.client(), link).status_code == 410
    assert not portal_db.user_by_email(w.conn, "new@example.test")["email_verified_at"]


def test_a_newer_token_revokes_the_older_one(w):
    w.register()
    old = w.link("new@example.test", "verify")
    w.post(w.client(), "/verify/resend", {"email": "new@example.test"})
    new = w.link("new@example.test", "verify")
    assert old != new and w.post(w.client(), old).status_code == 410 and w.post(w.client(), new).status_code == 302


def test_tokens_cannot_cross_purposes(w):
    u = portal_db.user_by_email(w.conn, "owner.b@example.test")
    raw, _ = accounts.issue_token(w.conn, u["id"], "reset_password")
    assert w.post(w.client(), f"/verify/{raw}").status_code == 410
    assert w.post(w.client(), f"/account/email/{raw}").status_code == 410
    assert accounts.peek_token(w.conn, raw, "reset_password")             # untouched by those attempts


def test_only_a_hash_of_a_token_is_stored_anywhere(w):
    w.register()
    token = w.link("new@example.test", "verify").rsplit("/", 1)[1]
    dump = "\n".join(w.conn.iterdump())
    assert token not in dump


def test_of_many_simultaneous_uses_exactly_one_succeeds(w, tmp_path):
    u = portal_db.user_by_email(w.conn, "owner.b@example.test")
    raw, _ = accounts.issue_token(w.conn, u["id"], "reset_password")
    results, barrier = [], threading.Barrier(6)

    def go():
        c = sqlite3.connect(tmp_path / "intake.db", timeout=20)
        c.row_factory = sqlite3.Row
        c.execute(f"PRAGMA journal_mode={store.JOURNAL_MODE}")     # as store.connect and the mail worker do
        barrier.wait()
        results.append(accounts.consume_token(c, raw, "reset_password"))
        c.close()
    threads = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sum(r is not None for r in results) == 1


def test_an_invitation_used_at_once_makes_one_account(w, tmp_path):
    raw = portal_db.create_invite(w.conn, w.room_a, "race@example.test", "Race", "setup")
    inv, results, barrier = portal_db.invite_by_token(w.conn, raw), [], threading.Barrier(4)

    def go():
        c = sqlite3.connect(tmp_path / "intake.db", timeout=20)
        c.row_factory = sqlite3.Row
        c.execute(f"PRAGMA journal_mode={store.JOURNAL_MODE}")     # as store.connect and the mail worker do
        barrier.wait()
        try:
            results.append(portal_db.use_invite(c, inv, "hash"))
        except (ValueError, sqlite3.Error):
            pass
        c.close()
    threads = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(results) == 1 and w.conn.execute("SELECT COUNT(*) FROM users WHERE email='race@example.test'").fetchone()[0] == 1


# ---------------------------------------------------------------- forgotten passwords

def test_recovery_for_an_existing_account_works_without_an_invitation(w):
    """The old sign-in page sent people to ask for an invitation, which existing accounts can't use."""
    page = w.client().get("/login").get_data(as_text=True)
    assert "new invitation" not in page and "/forgot" in page
    other_device = w.login("owner.b@example.test")
    assert other_device.get("/portal").status_code == 200
    assert w.post(w.client(), "/forgot", {"email": "owner.b@example.test"}).status_code == 200
    link = w.link("owner.b@example.test", "reset")
    assert w.client().get(link).status_code == 200
    c = w.client()
    r = w.post(c, link, {"password": PW2, "confirm": PW2})
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    assert c.get("/account").status_code == 302                           # not signed in by the reset
    assert "/login" in other_device.get("/portal").headers["Location"]    # every old session ended
    assert w.post(w.client(), "/login", {"email": "owner.b@example.test", "password": PW}).status_code == 401
    assert w.login("owner.b@example.test", PW2).get("/portal").status_code == 200
    assert w.post(w.client(), link, {"password": PW, "confirm": PW}).status_code == 410   # one use
    w.deliver()
    assert any("was changed" in m["Subject"] for m in w.fake.sent)


def test_forgot_says_the_same_thing_and_sends_nothing_for_unknown_addresses(w):
    known = w.post(w.client(), "/forgot", {"email": "owner.b@example.test"}).get_data(as_text=True)
    unknown = w.post(w.client(), "/forgot", {"email": "nobody@example.test"}).get_data(as_text=True)
    strip = lambda t: re.sub(r'value="[^"]*"', "", t)  # noqa: E731
    assert strip(known) == strip(unknown)
    assert not w.conn.execute("SELECT 1 FROM outbox WHERE to_email='nobody@example.test'").fetchone()


def test_forgot_only_queues_and_never_delivers_during_the_request(w, monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "deliver_due", lambda *a, **k: calls.append(1))
    w.post(w.client(), "/forgot", {"email": "owner.b@example.test"})
    assert not calls


def test_forgot_is_throttled_per_address_without_saying_so(w):
    for _ in range(6):
        assert w.post(w.client(), "/forgot", {"email": "owner.b@example.test"}).status_code == 200
    assert w.conn.execute("SELECT COUNT(*) FROM outbox WHERE to_email='owner.b@example.test'").fetchone()[0] == auth.RateLimiter.LIMITS["send"][0]


def test_a_disabled_account_gets_no_reset(w):
    u = portal_db.user_by_email(w.conn, "owner.b@example.test")
    accounts.disable(w.conn, u["id"], "test")
    w.post(w.client(), "/forgot", {"email": "owner.b@example.test"})
    assert not w.conn.execute("SELECT 1 FROM outbox WHERE to_email='owner.b@example.test' AND kind='reset_password'").fetchone()


def test_an_expired_reset_is_refused_and_a_weak_new_password_keeps_the_token(w):
    w.post(w.client(), "/forgot", {"email": "owner.b@example.test"})
    link = w.link("owner.b@example.test", "reset")
    assert w.post(w.client(), link, {"password": "short", "confirm": "short"}).status_code == 400
    assert w.client().get(link).status_code == 200
    w.age_token("reset_password")
    assert w.post(w.client(), link, {"password": PW2, "confirm": PW2}).status_code == 410
    assert auth.check_password(portal_db.user_by_email(w.conn, "owner.b@example.test"), PW)


def test_email_links_use_the_configured_address_not_the_host_header(tmp_path):
    world = World(tmp_path, public_url="https://clients.tieout.example")
    c = world.app.test_client()
    c.get("/login", base_url="http://evil.example")
    with c.session_transaction(base_url="http://evil.example") as s:
        tok = s["_csrf"]
    assert c.post("/forgot", data={"email": "owner.b@example.test", "csrf_token": tok}, base_url="http://evil.example").status_code == 200
    world.deliver()
    body = world.fake.sent[-1].get_content()
    assert "https://clients.tieout.example/reset/" in body and "evil.example" not in body
    world.conn.close()


# ---------------------------------------------------------------- account settings and sessions

def test_changing_a_password_needs_the_current_one_and_ends_other_sessions(w):
    a, b = w.login("owner.b@example.test"), w.login("owner.b@example.test")
    w.post(a, "/account/password", {"current": "wrong wrong wrong", "password": PW2, "confirm": PW2})
    assert auth.check_password(portal_db.user_by_email(w.conn, "owner.b@example.test"), PW)
    w.post(a, "/account/password", {"current": PW, "password": PW2, "confirm": PW2})
    assert auth.check_password(portal_db.user_by_email(w.conn, "owner.b@example.test"), PW2)
    assert a.get("/portal").status_code == 200 and "/login" in b.get("/portal").headers["Location"]


def test_sign_out_everywhere(w):
    a, b = w.login("owner.b@example.test"), w.login("owner.b@example.test")
    w.post(a, "/account/sign-out-everywhere")
    assert "/login" in a.get("/portal").headers["Location"] and "/login" in b.get("/portal").headers["Location"]


def test_disabling_removes_access_immediately(w):
    owner, staff = w.login("owner.b@example.test"), w.login("staff@example.test")
    assert owner.get("/portal").status_code == 200
    u = portal_db.user_by_email(w.conn, "owner.b@example.test")
    assert w.post(staff, f"/ops/accounts/{u['id']}/disable").status_code == 302
    assert "/login" in owner.get("/portal").headers["Location"]
    assert w.post(w.client(), "/login", {"email": "owner.b@example.test", "password": PW}).status_code == 401
    assert w.conn.execute("SELECT 1 FROM access_log WHERE action='account disabled'").fetchone()


def test_staff_cannot_disable_themselves(w):
    staff = w.login("staff@example.test")
    u = portal_db.user_by_email(w.conn, "staff@example.test")
    w.post(staff, f"/ops/accounts/{u['id']}/disable")
    assert portal_db.user_by_id(w.conn, u["id"])["active"] == 1


@pytest.mark.parametrize("field, age", [("seen_at", 3 * 3600), ("auth_at", 25 * 3600)])
def test_sessions_expire_idle_and_absolute(w, field, age):
    c = w.login("owner.b@example.test")
    with c.session_transaction() as s:
        s[field] = time.time() - age
    assert "/login" in c.get("/portal").headers["Location"]
    assert "/login" in c.get("/account").headers["Location"]


def test_a_session_from_before_this_version_is_not_honored(w):
    c = w.login("owner.b@example.test")
    u = portal_db.user_by_email(w.conn, "owner.b@example.test")
    with c.session_transaction() as s:
        s["_user_id"] = str(u["id"])            # the older form, with no version
    assert "/login" in c.get("/portal").headers["Location"]


def test_a_new_email_only_takes_effect_through_the_link_sent_to_it(w):
    c = w.login("owner.b@example.test")
    w.post(c, "/account/email", {"email": "moved@example.test"})
    assert portal_db.user_by_email(w.conn, "owner.b@example.test")
    link = w.link("moved@example.test", "account/email")
    assert any(m["To"] == "owner.b@example.test" and "email" in m["Subject"] for m in w.fake.sent)     # the old address is told
    assert w.post(w.client(), link).status_code == 302
    assert portal_db.user_by_email(w.conn, "moved@example.test") and "/login" in c.get("/portal").headers["Location"]


def test_changing_email_to_one_in_use_is_silent_and_changes_nothing(w):
    c = w.login("owner.b@example.test")
    r = w.post(c, "/account/email", {"email": "staff@example.test"})
    assert r.status_code == 302
    assert not w.conn.execute("SELECT 1 FROM outbox WHERE kind='change_email'").fetchone()


def test_sensitive_changes_need_a_fresh_sign_in(w):
    c = w.login("owner.b@example.test")
    with c.session_transaction() as s:
        s["fresh_at"] = time.time() - 3600
    r = w.post(c, "/account/email", {"email": "moved@example.test"})
    assert "/account/confirm" in r.headers["Location"]
    assert "/account/confirm" in c.get("/account/mfa").headers["Location"]
    assert w.post(c, "/account/confirm", {"password": "wrong wrong wrong", "next": "/account/mfa"}).status_code == 401
    r = w.post(c, "/account/confirm", {"password": PW, "next": "/account/mfa"})
    assert r.headers["Location"].endswith("/account/mfa") and c.get("/account/mfa").status_code == 200


# ---------------------------------------------------------------- safe redirects, CSRF, throttling, proxies

@pytest.mark.parametrize("target", ["https://evil.example", "//evil.example", "/\\evil.example", "\\\\evil.example", "/\tevil", "http:evil", " /x", ""])
def test_unsafe_redirect_targets_fall_back(target):
    assert account_web.safe_next(target, "/home") == "/home"


def test_a_safe_redirect_target_is_kept():
    assert account_web.safe_next("/demo/c/abc?x=1", "/home") == "/demo/c/abc?x=1"


def test_login_never_redirects_off_site(w):
    r = w.post(w.client(), "/login", {"email": "staff@example.test", "password": PW, "next": "//evil.example/x"})
    assert "evil.example" not in r.headers["Location"]
    r = w.post(w.client(), "/account/confirm", {"password": PW})
    assert "evil.example" not in r.headers.get("Location", "")
    c = w.login("staff@example.test")
    r = w.post(c, "/account/confirm", {"password": PW, "next": "https://evil.example"})
    assert "evil.example" not in r.headers["Location"]


@pytest.mark.parametrize("path", ["/register", "/forgot", "/login", "/verify/resend", "/account/password", "/account/sign-out-everywhere", "/ops/accounts/1/disable"])
def test_posts_without_a_csrf_token_are_refused(w, path):
    assert w.client().post(path, data={"email": "x@example.test"}).status_code == 400
    assert w.login("staff@example.test").post(path, data={"email": "x@example.test"}).status_code == 400


def test_a_csrf_token_from_another_session_is_refused(w):
    other = w.login("owner.b@example.test")
    other.get("/account")
    with other.session_transaction() as s:
        foreign = s["_csrf"]
    staff = w.login("staff@example.test")
    u = portal_db.user_by_email(w.conn, "owner.b@example.test")
    assert staff.post(f"/ops/accounts/{u['id']}/disable", data={"csrf_token": foreign}).status_code == 400
    assert portal_db.user_by_id(w.conn, u["id"])["active"] == 1


def test_throttling_survives_a_restart(w, tmp_path):
    for _ in range(5):
        assert w.post(w.client(), "/login", {"email": "owner.b@example.test", "password": "wrong wrong wrong"}).status_code == 401
    assert w.post(w.client(), "/login", {"email": "owner.b@example.test", "password": PW}).status_code == 429
    again = create_app(tmp_path / "intake.db", settings=w.cfg).test_client()
    again.get("/login")
    with again.session_transaction() as s:
        tok = s["_csrf"]
    assert again.post("/login", data={"email": "owner.b@example.test", "password": PW, "csrf_token": tok}).status_code == 429


def test_nothing_identifying_is_stored_in_the_throttle(w):
    w.post(w.client(), "/login", {"email": "owner.b@example.test", "password": "wrong wrong wrong"})
    assert "owner.b" not in " ".join(r[0] for r in w.conn.execute("SELECT key FROM rate_events"))


def test_a_spoofed_forwarded_header_does_not_change_who_the_limit_counts(tmp_path):
    world = World(tmp_path, trusted_proxy_hops=1)
    seen = []
    with world.app.test_request_context("/", headers={"X-Forwarded-For": "1.1.1.1, 2.2.2.2, 203.0.113.9"}):
        seen.append(auth.client_ip())
    with world.app.test_request_context("/", headers={"X-Forwarded-For": "9.9.9.9, 203.0.113.9"}):
        seen.append(auth.client_ip())
    assert seen == ["203.0.113.9", "203.0.113.9"]
    world.conn.close()


def test_with_no_trusted_proxy_the_header_is_ignored(w):
    with w.app.test_request_context("/", headers={"X-Forwarded-For": "1.1.1.1"}, environ_base={"REMOTE_ADDR": "198.51.100.7"}):
        assert auth.client_ip() == "198.51.100.7"


def test_secure_pages_tell_browsers_not_to_leak_their_address(w):
    assert w.client().get("/forgot").headers["Referrer-Policy"] == "same-origin"


# ---------------------------------------------------------------- invitations

def _invite(w, staff, email="invited@example.test", name="Invited Person", room=None):
    uid = store.client(w.conn, room or w.room_a)["uid"]
    return w.post(staff, f"/demo/c/{uid}/invite", {"name": name, "email": email})


def test_an_invitation_makes_a_new_owner_with_a_confirmed_email(w):
    staff = w.login("staff@example.test")
    _invite(w, staff)
    link = w.link("invited@example.test", "invite")
    c = w.client()
    assert w.post(c, link, {"password": "short", "confirm": "short"}).status_code == 400
    r = w.post(c, link, {"password": PW, "confirm": PW})
    assert r.status_code == 302 and c.get("/portal").status_code == 200
    u = portal_db.user_by_email(w.conn, "invited@example.test")
    assert u["role"] == "owner" and u["client_id"] == w.room_a and u["email_verified_at"]
    assert w.post(w.client(), link, {"password": PW2, "confirm": PW2}).status_code == 410


def test_the_invitation_link_is_not_readable_by_staff_or_in_the_database(w):
    staff = w.login("staff@example.test")
    _invite(w, staff)
    token = w.link("invited@example.test", "invite").rsplit("/", 1)[1]
    assert token not in "\n".join(w.conn.iterdump())
    uid = store.client(w.conn, w.room_a)["uid"]
    assert token not in staff.get(f"/demo/c/{uid}/client").get_data(as_text=True)


def test_an_existing_pending_account_must_sign_in_and_keeps_its_password(w):
    u = w.verified_pending("invited@example.test")
    staff = w.login("staff@example.test")
    assert "already has" not in _invite(w, staff).get_data(as_text=True)
    link = w.link("invited@example.test", "invite")
    anon = w.client()
    assert "Sign in to accept" in anon.get(link).get_data(as_text=True)
    assert w.post(anon, link, {"password": PW2, "confirm": PW2, "accept": "1"}).status_code == 409
    assert auth.check_password(portal_db.user_by_id(w.conn, u["id"]), PW)
    assert portal_db.user_by_id(w.conn, u["id"])["role"] == "pending"
    c = w.client()
    r = w.post(c, "/login", {"email": "invited@example.test", "password": PW, "next": link})
    assert r.headers["Location"].endswith(link)
    assert "Join" in c.get(link).get_data(as_text=True)
    assert w.post(c, link, {"accept": "1"}).status_code == 302
    after = portal_db.user_by_id(w.conn, u["id"])
    assert after["role"] == "owner" and after["client_id"] == w.room_a and auth.check_password(after, PW)
    assert c.get("/portal").status_code == 200


def test_a_different_signed_in_account_cannot_take_someone_elses_invitation(w):
    w.verified_pending("invited@example.test")
    w.verified_pending("other@example.test")
    _invite(w, w.login("staff@example.test"))
    link = w.link("invited@example.test", "invite")
    other = w.login("other@example.test")
    assert w.post(other, link, {"accept": "1"}).status_code == 409
    assert portal_db.user_by_email(w.conn, "other@example.test")["role"] == "pending"
    assert portal_db.user_by_email(w.conn, "invited@example.test")["role"] == "pending"


def test_invitations_refuse_staff_and_owners(w):
    staff = w.login("staff@example.test")
    for email in ("boss@example.test", "owner.b@example.test"):
        _invite(w, staff, email=email)
        assert not w.conn.execute("SELECT 1 FROM invites WHERE email=?", (email,)).fetchone()
    tok = portal_db.create_invite(w.conn, w.room_a, "boss@example.test", "Takeover", "setup")
    r = w.post(w.client(), f"/invite/{tok}", {"password": PW2, "confirm": PW2})
    assert r.status_code == 409 and auth.check_password(portal_db.user_by_email(w.conn, "boss@example.test"), PW)
    u = portal_db.user_by_email(w.conn, "owner.b@example.test")
    with pytest.raises(accounts.Refused):
        accounts.accept_existing_invite(w.conn, portal_db.invite_by_token(w.conn, portal_db.create_invite(w.conn, w.room_a, u["email"], "x", "setup")), u)
    assert portal_db.user_by_id(w.conn, u["id"])["client_id"] == w.room_b


def test_the_room_comes_from_the_invitation_never_from_the_browser(w):
    w.verified_pending("invited@example.test")
    _invite(w, w.login("staff@example.test"))
    link = w.link("invited@example.test", "invite")
    c = w.login("invited@example.test")
    w.post(c, link, {"accept": "1", "client_id": str(w.room_b), "room": store.client(w.conn, w.room_b)["uid"]})
    assert portal_db.user_by_email(w.conn, "invited@example.test")["client_id"] == w.room_a


def test_revoked_expired_and_resent_invitations(w):
    staff = w.login("staff@example.test")
    _invite(w, staff)
    link = w.link("invited@example.test", "invite")
    iid = w.conn.execute("SELECT id FROM invites WHERE email='invited@example.test'").fetchone()[0]
    w.post(staff, f"/ops/invites/{iid}/resend")
    assert w.client().get(link).status_code == 410                         # the old link stops
    new = w.link("invited@example.test", "invite")
    assert new != link and w.client().get(new).status_code == 200
    new_id = w.conn.execute("SELECT MAX(id) FROM invites").fetchone()[0]
    w.post(staff, f"/ops/invites/{new_id}/revoke")
    assert w.client().get(new).status_code == 410
    tok = portal_db.create_invite(w.conn, w.room_a, "late@example.test", "Late", "setup", days=-1)
    assert w.post(w.client(), f"/invite/{tok}", {"password": PW, "confirm": PW}).status_code == 410


def test_a_revoked_invitation_cannot_be_used_even_if_the_page_was_already_open(w):
    tok = portal_db.create_invite(w.conn, w.room_a, "x@example.test", "X", "setup")
    inv = portal_db.invite_by_token(w.conn, tok)
    w.conn.execute("UPDATE invites SET revoked_at=? WHERE id=?", (portal_db.now(), inv["id"]))
    w.conn.commit()
    with pytest.raises(ValueError):
        portal_db.use_invite(w.conn, inv, "hash")


# ---------------------------------------------------------------- approval

def _approve(w, staff, uid, room):
    return w.post(staff, f"/ops/accounts/{uid}/approve", {"room": store.client(w.conn, room)["uid"]})


def test_approval_can_create_the_clients_own_room(tmp_path, monkeypatch):
    world = World(tmp_path)
    monkeypatch.setattr(config, "real_uploads_open", lambda cfg: True)
    u = world.verified_pending()
    staff = world.login("staff@example.test")
    before = len(store.clients(world.conn))
    world.post(staff, f"/ops/accounts/{u['id']}/approve", {"room": "new", "business": "  Acme   Plumbing LLC "})
    rooms = store.clients(world.conn)
    assert len(rooms) == before + 1
    room = next(r for r in rooms if r["name"] == "Acme Plumbing LLC")
    after = portal_db.user_by_id(world.conn, u["id"])
    assert after["role"] == "owner" and after["client_id"] == room["id"] and not room["is_synthetic"]
    world.conn.close()


def test_a_new_room_needs_a_name_and_a_server_open_for_real_records(tmp_path, monkeypatch):
    world = World(tmp_path)
    monkeypatch.setattr(config, "real_uploads_open", lambda cfg: False)
    u = world.verified_pending()
    staff = world.login("staff@example.test")
    before = len(store.clients(world.conn))
    world.post(staff, f"/ops/accounts/{u['id']}/approve", {"room": "new", "business": "   "})
    world.post(staff, f"/ops/accounts/{u['id']}/approve", {"room": "new", "business": "Acme Plumbing LLC"})   # closed for real records
    assert len(store.clients(world.conn)) == before and portal_db.user_by_id(world.conn, u["id"])["role"] == "pending"
    world.post(staff, f"/ops/accounts/{u['id']}/approve", {"room": "new", "business": "SYNTHETIC Practice Plumbing"})
    assert portal_db.user_by_id(world.conn, u["id"])["role"] == "owner"
    world.conn.close()


def test_a_refused_approval_never_leaves_a_room_behind(tmp_path, monkeypatch):
    """Review finding 2026-12-01: an unverified applicant got a new room on every attempt and stayed pending."""
    world = World(tmp_path)
    monkeypatch.setattr(config, "real_uploads_open", lambda cfg: True)
    world.register("late@example.test")                       # registered, email not confirmed
    u = portal_db.user_by_email(world.conn, "late@example.test")
    staff = world.login("staff@example.test")
    before = len(store.clients(world.conn))
    for _ in range(2):
        world.post(staff, f"/ops/accounts/{u['id']}/approve", {"room": "new", "business": "Acme Plumbing LLC"})
    assert len(store.clients(world.conn)) == before and portal_db.user_by_id(world.conn, u["id"])["role"] == "pending"
    world.conn.close()


def test_an_owner_cannot_create_a_room_through_approval(w):
    u = w.verified_pending()
    owner = w.login("owner.b@example.test")
    before = len(store.clients(w.conn))
    assert w.post(owner, f"/ops/accounts/{u['id']}/approve", {"room": "new", "business": "SYNTHETIC X"}).status_code == 403
    assert len(store.clients(w.conn)) == before


def test_approval_assigns_one_room_is_logged_and_is_idempotent(w):
    u = w.verified_pending()
    staff = w.login("staff@example.test")
    assert _approve(w, staff, u["id"], w.room_a).status_code == 302
    after = portal_db.user_by_id(w.conn, u["id"])
    assert after["role"] == "owner" and after["client_id"] == w.room_a and after["approved_by"] == "Staff One"
    assert _approve(w, staff, u["id"], w.room_a).status_code == 302
    assert w.conn.execute("SELECT COUNT(*) FROM access_log WHERE action='account approved and assigned'").fetchone()[0] == 1
    assert w.conn.execute("SELECT COUNT(*) FROM outbox WHERE kind='approved'").fetchone()[0] == 1
    assert _approve(w, staff, u["id"], w.room_b).status_code == 302        # refused: one room
    assert portal_db.user_by_id(w.conn, u["id"])["client_id"] == w.room_a
    c = w.login("new@example.test")
    assert c.get("/portal").status_code == 200


def test_an_unconfirmed_email_cannot_be_approved(w):
    w.register()
    u = portal_db.user_by_email(w.conn, "new@example.test")
    _approve(w, w.login("staff@example.test"), u["id"], w.room_a)
    assert portal_db.user_by_id(w.conn, u["id"])["role"] == "pending"


def test_only_staff_can_approve(w):
    u = w.verified_pending()
    for c in (w.client(), w.login("owner.b@example.test"), w.login("new@example.test")):
        r = _approve(w, c, u["id"], w.room_a)
        assert r.status_code in (302, 403) and "/ops" not in r.headers.get("Location", "/")
        assert portal_db.user_by_id(w.conn, u["id"])["role"] == "pending"


def test_approval_needs_a_fresh_sign_in(w):
    u = w.verified_pending()
    staff = w.login("staff@example.test")
    with staff.session_transaction() as s:
        s["fresh_at"] = 0
    assert "/account/confirm" in _approve(w, staff, u["id"], w.room_a).headers["Location"]
    assert portal_db.user_by_id(w.conn, u["id"])["role"] == "pending"


def test_a_real_room_cannot_be_assigned_on_a_server_not_open_for_real_records(tmp_path, monkeypatch):
    world = World(tmp_path, deployment="staging", accounts_enabled=True)
    monkeypatch.setattr(config, "accounts_open", lambda cfg: True)
    real = store.add_client(world.conn, "Acme Real LLC", "setup")
    pending = accounts.create_pending(world.conn, "p@example.test", "P", auth.hash_password(PW))
    accounts.mark_verified(world.conn, pending)
    staff = world.login("staff@example.test")
    _approve(world, staff, pending, real)
    assert portal_db.user_by_id(world.conn, pending)["role"] == "pending"
    world.conn.close()


# ---------------------------------------------------------------- MFA

def _enroll(w, c, email):
    w.post(c, "/account/mfa/start")
    u = portal_db.user_by_email(w.conn, email)
    secret = notify.box(w.cfg).decrypt(u["mfa_pending_sealed"].encode()).decode()
    code = pyotp.TOTP(secret).now()
    page = w.post(c, "/account/mfa/confirm", {"code": code})
    assert page.status_code == 200 and "Save your recovery codes" in page.get_data(as_text=True)
    assert page.headers["Cache-Control"] == "no-store"
    return secret, re.findall(r"<code>([0-9a-f-]{19})</code>", page.get_data(as_text=True))


def _next_code(secret, u):
    return pyotp.TOTP(secret).at((u["mfa_last_step"] + 1) * 30)


def test_mfa_enrollment_challenge_replay_and_recovery(w):
    c = w.login("owner.b@example.test")
    secret, codes = _enroll(w, c, "owner.b@example.test")
    assert len(codes) == accounts.RECOVERY_CODES
    u = portal_db.user_by_email(w.conn, "owner.b@example.test")
    assert u["mfa_enabled_at"] and secret not in str(u["mfa_secret_sealed"])
    dump = "\n".join(w.conn.iterdump())
    assert secret not in dump and codes[0] not in dump and codes[0].replace("-", "") not in dump
    assert c.get("/portal").status_code == 200                              # this browser stays signed in

    # a password alone isn't a session
    a = w.client()
    r = w.post(a, "/login", {"email": u["email"], "password": PW})
    assert r.headers["Location"].endswith("/login/mfa")
    assert "/login" in a.get("/portal").headers["Location"]
    assert w.post(a, "/login/mfa", {"code": "000000"}).status_code == 401

    # the code used at enrollment can't be replayed; the next one works once
    assert w.post(a, "/login/mfa", {"code": pyotp.TOTP(secret).at(u["mfa_last_step"] * 30)}).status_code == 401
    good = _next_code(secret, u)
    assert w.post(a, "/login/mfa", {"code": good}).status_code == 302
    assert a.get("/portal").status_code == 200
    b = w.client()
    w.post(b, "/login", {"email": u["email"], "password": PW})
    assert w.post(b, "/login/mfa", {"code": good}).status_code == 401

    # recovery: one use each, and the owner is told
    assert w.post(b, "/login/mfa", {"recovery": codes[0]}).status_code == 302
    assert b.get("/portal").status_code == 200
    d = w.client()
    w.post(d, "/login", {"email": u["email"], "password": PW})
    assert w.post(d, "/login/mfa", {"recovery": codes[0]}).status_code == 401
    assert accounts.recovery_codes_left(w.conn, u["id"]) == accounts.RECOVERY_CODES - 1
    assert w.conn.execute("SELECT 1 FROM outbox WHERE subject LIKE '%recovery code%'").fetchone()


def test_mfa_guesses_are_throttled(w):
    c = w.login("owner.b@example.test")
    _enroll(w, c, "owner.b@example.test")
    a = w.client()
    w.post(a, "/login", {"email": "owner.b@example.test", "password": PW})
    for _ in range(5):
        assert w.post(a, "/login/mfa", {"code": "000000"}).status_code == 401
    assert w.post(a, "/login/mfa", {"code": "000000"}).status_code == 429


def test_the_mfa_step_expires(w):
    c = w.login("owner.b@example.test")
    secret, _ = _enroll(w, c, "owner.b@example.test")
    a = w.client()
    w.post(a, "/login", {"email": "owner.b@example.test", "password": PW})
    with a.session_transaction() as s:
        s["mfa_at"] = time.time() - 3600
    u = portal_db.user_by_email(w.conn, "owner.b@example.test")
    r = w.post(a, "/login/mfa", {"code": _next_code(secret, u)})
    assert r.status_code == 302 and "/login" in r.headers["Location"] and "/mfa" not in r.headers["Location"]


def test_a_wrong_enrollment_code_leaves_mfa_off(w):
    c = w.login("owner.b@example.test")
    w.post(c, "/account/mfa/start")
    w.post(c, "/account/mfa/confirm", {"code": "000000"})
    assert not portal_db.user_by_email(w.conn, "owner.b@example.test")["mfa_enabled_at"]


def test_reset_keeps_mfa_on(w):
    c = w.login("owner.b@example.test")
    _enroll(w, c, "owner.b@example.test")
    w.post(w.client(), "/forgot", {"email": "owner.b@example.test"})
    w.post(w.client(), w.link("owner.b@example.test", "reset"), {"password": PW2, "confirm": PW2})
    assert portal_db.user_by_email(w.conn, "owner.b@example.test")["mfa_enabled_at"]
    r = w.post(w.client(), "/login", {"email": "owner.b@example.test", "password": PW2})
    assert r.headers["Location"].endswith("/login/mfa")


def test_staff_recovery_for_a_lost_phone_is_logged_and_needs_a_reason(w):
    c = w.login("boss@example.test")
    _enroll(w, c, "boss@example.test")
    staff = w.login("staff@example.test")
    u = portal_db.user_by_email(w.conn, "boss@example.test")
    w.post(staff, f"/ops/accounts/{u['id']}/reset-mfa", {"reason": ""})
    assert portal_db.user_by_id(w.conn, u["id"])["mfa_enabled_at"]
    w.post(staff, f"/ops/accounts/{u['id']}/reset-mfa", {"reason": "Called them back on the number we have"})
    assert not portal_db.user_by_id(w.conn, u["id"])["mfa_enabled_at"]
    assert w.conn.execute("SELECT detail FROM access_log WHERE action='MFA removed'").fetchone()[0].endswith("number we have")
    assert "/login" in c.get("/ops").headers["Location"]


def test_nobody_can_reset_their_own_mfa_through_the_staff_screen(w):
    c = w.login("staff@example.test")
    _enroll(w, c, "staff@example.test")
    u = portal_db.user_by_email(w.conn, "staff@example.test")
    w.post(c, f"/ops/accounts/{u['id']}/reset-mfa", {"reason": "me"})
    assert portal_db.user_by_id(w.conn, u["id"])["mfa_enabled_at"]


def test_the_documented_shell_recovery_works_and_is_logged(w):
    c = w.login("staff@example.test")
    _enroll(w, c, "staff@example.test")
    result = w.app.test_cli_runner().invoke(args=["reset-mfa", "staff@example.test", "--reason", "SYNTHETIC identity checked in person"])
    assert result.exit_code == 0
    assert not portal_db.user_by_email(w.conn, "staff@example.test")["mfa_enabled_at"]
    assert w.conn.execute("SELECT 1 FROM access_log WHERE who='server shell' AND action='MFA removed'").fetchone()


def test_no_secret_reaches_the_activity_log(w):
    c = w.login("owner.b@example.test")
    secret, codes = _enroll(w, c, "owner.b@example.test")
    w.post(c, "/account/password", {"current": PW, "password": PW2, "confirm": PW2})
    log = " ".join(str(tuple(r)) for r in w.conn.execute("SELECT * FROM access_log"))
    for s in (secret, codes[0], PW, PW2):
        assert s not in log


def _strict_world(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "must_be_strict", lambda cfg: True)
    return World(tmp_path)


def test_on_a_server_staff_can_do_nothing_until_mfa_is_on(tmp_path, monkeypatch):
    world = _strict_world(tmp_path, monkeypatch)
    c = world.login("staff@example.test")
    for path in ("/demo", "/ops", "/pipeline"):
        assert "/account/mfa" in c.get(path).headers["Location"], path
    assert c.get("/account/mfa").status_code == 200
    secret, _ = _enroll(world, c, "staff@example.test")
    assert c.get("/ops").status_code == 200
    # and can't turn it off again
    world.post(c, "/account/mfa/remove")
    assert portal_db.user_by_email(world.conn, "staff@example.test")["mfa_enabled_at"] and secret
    world.conn.close()


def test_staff_mfa_optional_lets_staff_in_with_a_password_alone(tmp_path, monkeypatch):
    world = _strict_world(tmp_path, monkeypatch)
    monkeypatch.setenv("STAFF_MFA_OPTIONAL", "true")
    c = world.login("staff@example.test")
    for path in ("/demo", "/ops", "/pipeline"):
        assert c.get(path).status_code == 200, path
    monkeypatch.delenv("STAFF_MFA_OPTIONAL")     # removing the variable turns the requirement back on
    assert "/account/mfa" in c.get("/ops").headers["Location"]
    world.conn.close()


def test_the_shared_admin_password_opens_nothing_on_a_server(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "must_be_strict", lambda cfg: True)
    world = World(tmp_path, admin_password="SYNTHETIC-admin-password")
    import base64
    head = {"Authorization": "Basic " + base64.b64encode(b"x:SYNTHETIC-admin-password").decode()}
    assert world.client().get("/admin/inquiries", headers=head).status_code == 404
    r = world.client().get("/pipeline", headers=head)
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    world.conn.close()


def test_demo_accounts_cannot_change_shared_credentials_or_enroll_mfa(tmp_path):
    world = World(tmp_path, demo_mode=True, deployment="demo", demo_staff_password=PW, demo_owner_password=PW)
    from intake import demo as demo_mod
    c = world.login(demo_mod.DEMO_STAFF[0], PW)
    world.post(c, "/account/password", {"current": PW, "password": PW2, "confirm": PW2})
    assert auth.check_password(portal_db.user_by_email(world.conn, demo_mod.DEMO_STAFF[0]), PW)
    world.post(c, "/account/mfa/start")
    assert not portal_db.user_by_email(world.conn, demo_mod.DEMO_STAFF[0])["mfa_pending_sealed"]
    u = portal_db.user_by_email(world.conn, demo_mod.DEMO_OWNER[0])
    world.post(c, f"/ops/accounts/{u['id']}/disable")
    assert portal_db.user_by_id(world.conn, u["id"])["active"] == 1
    world.conn.close()


def test_the_demo_invites_only_made_up_addresses(tmp_path):
    world = World(tmp_path, demo_mode=True, deployment="demo", demo_staff_password=PW, demo_owner_password=PW)
    from intake import demo as demo_mod
    c = world.login(demo_mod.DEMO_STAFF[0], PW)
    uid = store.client(world.conn, world.room_a)["uid"]
    world.post(c, f"/demo/c/{uid}/invite", {"name": "Real", "email": "someone@gmail.test.com"})
    assert not world.conn.execute("SELECT 1 FROM invites WHERE email='someone@gmail.test.com'").fetchone()
    world.conn.close()


# ---------------------------------------------------------------- portal details

def _ready_owner(w):
    u = w.verified_pending()
    _approve(w, w.login("staff@example.test"), u["id"], w.room_a)
    return w.login("new@example.test")


def _upload(w, c, name="pl.pdf", data=PDF, **form):
    return w.post(c, "/portal/upload", {"files": (io.BytesIO(data), name), **form}, content_type="multipart/form-data")


def test_the_home_page_shows_each_onboarding_step_from_the_records(w):
    c = _ready_owner(w)
    page = c.get("/portal").get_data(as_text=True)
    for label in ("Confirm your email", "Tieout approves your access", "Confidentiality agreement", "Tell us about the business", "Send your documents", "Answer our questions"):
        assert label in page
    assert "Practice room" in page and "Where things stand" in page


def _real_owner(tmp_path, monkeypatch):
    world = World(tmp_path)
    monkeypatch.setattr(config, "real_uploads_open", lambda cfg: True)
    real = store.add_client(world.conn, "Acme Real LLC", "setup")
    uid = accounts.create_pending(world.conn, "p@example.test", "P", auth.hash_password(PW))
    accounts.mark_verified(world.conn, uid)
    accounts.approve(world.conn, uid, real, "test")
    return world, real, world.login("p@example.test")


def test_a_real_room_refuses_uploads_until_the_owner_signs_the_agreement(tmp_path, monkeypatch):
    world, real, c = _real_owner(tmp_path, monkeypatch)
    assert 'href="/portal/agreement"' in c.get("/portal").get_data(as_text=True)
    assert "Read and sign the agreement" in c.get("/portal/upload").get_data(as_text=True)
    _upload(world, c)
    assert not portal_db.files(world.conn, real)
    world.conn.close()


def test_signing_needs_a_typed_name_and_the_box_ticked(tmp_path, monkeypatch):
    world, real, c = _real_owner(tmp_path, monkeypatch)
    assert 'name="signature"' in c.get("/portal/agreement").get_data(as_text=True)
    world.post(c, "/portal/agreement", {"signature": "Pat Owner"})                 # no tick
    world.post(c, "/portal/agreement", {"signature": " ", "agree": "1"})          # no name
    assert not store.engagement(world.conn, real).get("nda_signed_on")
    _upload(world, c)
    assert not portal_db.files(world.conn, real)
    world.conn.close()


def test_an_e_signed_agreement_is_recorded_with_its_version_and_opens_uploads(tmp_path, monkeypatch):
    from intake import nda
    world, real, c = _real_owner(tmp_path, monkeypatch)
    r = world.post(c, "/portal/agreement", {"signature": "Pat  Owner", "agree": "1", "agreement_hash": nda.text_hash()})
    assert r.status_code == 302 and r.headers["Location"].endswith("/portal/upload")
    e = store.engagement(world.conn, real)
    assert e["nda_signed_on"] and e["nda_signer"] == "Pat Owner (e-signed)"
    detail = world.conn.execute("SELECT detail FROM access_log WHERE action='NDA e-signed' AND client_id=?", (real,)).fetchone()[0]
    assert nda.VERSION in detail and nda.text_hash() in detail and "p@example.test" in detail
    _upload(world, c)
    assert len(portal_db.files(world.conn, real)) == 1
    signed_on = e["nda_signed_on"]
    world.post(c, "/portal/agreement", {"signature": "Someone Else", "agree": "1"})   # a second signature changes nothing
    assert store.engagement(world.conn, real)["nda_signer"] == "Pat Owner (e-signed)"
    assert store.engagement(world.conn, real)["nda_signed_on"] == signed_on
    world.conn.close()


def test_staff_viewing_as_the_client_cannot_sign_for_them(tmp_path, monkeypatch):
    world, real, _ = _real_owner(tmp_path, monkeypatch)
    staff = world.login("staff@example.test")
    room_uid = store.client(world.conn, real)["uid"]
    world.post(staff, f"/demo/c/{room_uid}/view-as-client")
    page = staff.get("/portal/agreement").get_data(as_text=True)
    assert "Only the business owner can sign" in page and 'name="signature"' not in page
    assert world.post(staff, "/portal/agreement", {"signature": "Staff One", "agree": "1"}).status_code == 403
    assert not store.engagement(world.conn, real).get("nda_signed_on")
    world.conn.close()



def test_an_owner_can_sign_the_current_agreement_after_signing_an_older_version(tmp_path, monkeypatch):
    from intake import nda
    world, real, c = _real_owner(tmp_path, monkeypatch)
    current_version = nda.VERSION
    monkeypatch.setattr(nda, "VERSION", "2026-11-30")
    previous_hash = nda.text_hash()
    form = {"signature": "Pat Owner", "agree": "1", "agreement_hash": previous_hash}
    world.post(c, "/portal/agreement", form)

    monkeypatch.setattr(nda, "VERSION", current_version)
    assert "Review updated agreement" in c.get("/portal").get_data(as_text=True)
    assert 'name="signature"' in c.get("/portal/agreement").get_data(as_text=True)
    _upload(world, c)
    assert len(portal_db.files(world.conn, real)) == 1

    outdated = world.post(c, "/portal/agreement", form)
    assert outdated.headers["Location"].endswith("/portal/agreement")
    current = world.post(c, "/portal/agreement", {**form, "agreement_hash": nda.text_hash()})
    assert current.headers["Location"].endswith("/portal/upload")
    assert 'name="signature"' not in c.get("/portal/agreement").get_data(as_text=True)
    assert "Review updated agreement" not in c.get("/portal").get_data(as_text=True)
    signatures = world.conn.execute(
        "SELECT detail FROM access_log WHERE action='NDA e-signed' AND client_id=? ORDER BY id", (real,),
    ).fetchall()
    assert len(signatures) == 2
    assert previous_hash in signatures[0][0] and nda.text_hash() in signatures[1][0]
    world.conn.close()


def test_a_practice_room_needs_no_agreement(w):
    c = _ready_owner(w)
    page = c.get("/portal/agreement").get_data(as_text=True)
    assert "practice room" in page and 'name="signature"' not in page
    assert w.post(c, "/portal/agreement", {"signature": "X Y", "agree": "1"}).status_code == 302
    assert not store.engagement(w.conn, w.room_a).get("nda_signed_on")


def test_folder_batch_reports_accepted_and_skipped_files(w):
    c = _ready_owner(w)
    page = c.get("/portal/upload").get_data(as_text=True)
    assert 'id="folder" webkitdirectory' in page
    first = w.post(c, "/portal/upload", {
        "folder_batch": "1",
        "files": [(io.BytesIO(b"Month,Revenue\nJan,100\n"), "P&L 2024.csv"),
                  (io.BytesIO(b"ignore"), "desktop.ini")],
    }, content_type="multipart/form-data")
    assert first.status_code == 200
    assert first.json["received"] == 1
    assert "desktop.ini" in first.json["problems"][0]
    saved = portal_db.files(w.conn, w.room_a)
    assert len(saved) == 1 and saved[0]["year"] == 2024
    retry = w.post(c, "/portal/upload", {
        "folder_batch": "1",
        "files": [(io.BytesIO(b"Month,Revenue\nJan,100\n"), "Copied P&L 2024.csv"),
                  (io.BytesIO(b"Month,Deposits\nJan,300\n"), "Bank 2024.csv")],
    }, content_type="multipart/form-data")
    assert retry.json["received"] == 1 and "same file" in retry.json["problems"][0]
    assert len(portal_db.files(w.conn, w.room_a)) == 2


def test_upload_and_replacement_keep_the_reason_and_the_history(w):
    c = _ready_owner(w)
    _upload(w, c, "first.csv", CSV)
    first = portal_db.files(w.conn, w.room_a)[0]
    other = CSV + b"Feb,200\n"
    _upload(w, c, "second.csv", other, replace=first["id"], replace_reason="The first copy was missing a page")
    now = portal_db.files(w.conn, w.room_a)
    assert len(now) == 1 and now[0]["version"] == 2 and now[0]["replace_reason"].startswith("The first copy")
    page = c.get("/portal/documents").get_data(as_text=True)
    assert "missing a page" in page and "Uploaded and read" in page
    assert c.get(f"/portal/files/{now[0]['id']}/history").status_code == 200


def test_a_file_with_no_readable_text_is_described_honestly(w):
    c = _ready_owner(w)
    _upload(w, c, "scan.pdf")
    assert portal_db.files(w.conn, w.room_a)[0]["processing_error"] == "no readable text"
    assert "read this file automatically" in c.get("/portal/documents").get_data(as_text=True)


def test_a_duplicate_is_not_added_and_says_why(w):
    c = _ready_owner(w)
    _upload(w, c)
    r = _upload(w, c, "same.pdf")
    assert len(portal_db.files(w.conn, w.room_a)) == 1
    assert "same file" in c.get(r.headers["Location"]).get_data(as_text=True)


def test_the_script_path_returns_where_to_go_and_keeps_the_messages(w):
    c = _ready_owner(w)
    r = w.post(c, "/portal/upload", {"files": (io.BytesIO(PDF), "x.pdf")}, content_type="multipart/form-data", headers={"X-Upload-Progress": "1"})
    assert json.loads(r.data)["redirect"].endswith("/portal/documents")
    assert "A person at Tieout checks" in c.get("/portal/documents").get_data(as_text=True)


def test_a_file_that_cannot_be_read_is_kept_and_described_honestly(w, monkeypatch):
    c = _ready_owner(w)
    from intake import pipeline

    def boom(*a, **k):
        raise ValueError("unreadable")
    monkeypatch.setattr(pipeline, "process", boom)
    _upload(w, c, "scan.pdf")
    f = portal_db.files(w.conn, w.room_a)[0]
    assert f["processing_error"] == "ValueError" and f["stored_path"] and Path(f["stored_path"]).exists()
    assert "read this file automatically" in c.get("/portal/documents").get_data(as_text=True)
    staff = w.login("staff@example.test")
    assert "be read automatically" in staff.get("/ops").get_data(as_text=True)


def test_a_rejected_file_can_be_unsupported_and_says_why(w):
    c = _ready_owner(w)
    r = _upload(w, c, "virus.pdf", b"MZ not a pdf at all")
    assert not portal_db.files(w.conn, w.room_a)
    assert r.status_code == 302


def test_unread_questions_are_marked_and_view_as_changes_nothing(w):
    c = _ready_owner(w)
    u = portal_db.user_by_email(w.conn, "new@example.test")
    rid = portal_db.send_request(w.conn, w.room_a, "k1", "SYNTHETIC question?", "Staff One", "auto")
    assert rid in portal_db.unread_requests(w.conn, u["id"], w.room_a)
    assert ">New<" in c.get("/portal/questions").get_data(as_text=True)
    staff = w.login("staff@example.test")
    room = store.client(w.conn, w.room_a)
    w.post(staff, f"/demo/c/{room['uid']}/view-as-client")
    assert staff.get(f"/portal/questions/{rid}").status_code == 200
    assert rid in portal_db.unread_requests(w.conn, u["id"], w.room_a)     # staff looking isn't the owner reading
    assert w.post(staff, f"/portal/questions/{rid}", {"body": "forged answer"}).status_code == 403
    assert c.get(f"/portal/questions/{rid}").status_code == 200
    assert rid not in portal_db.unread_requests(w.conn, u["id"], w.room_a)


def test_an_answer_tells_staff_without_saying_what_it_was(w):
    c = _ready_owner(w)
    rid = portal_db.send_request(w.conn, w.room_a, "k1", "SYNTHETIC question?", "Staff One", "auto")
    w.post(c, f"/portal/questions/{rid}", {"body": "PRIVATE-ANSWER-TEXT"})
    w.deliver()
    assert any("answered" in m["Subject"] for m in w.fake.sent)
    assert not any("PRIVATE-ANSWER-TEXT" in m.get_content() for m in w.fake.sent)


def test_cross_client_files_and_questions_stay_out_of_reach(w):
    c = _ready_owner(w)
    _upload(w, c)
    fid = portal_db.files(w.conn, w.room_a)[0]["id"]
    rid = portal_db.send_request(w.conn, w.room_a, "k1", "SYNTHETIC question?", "Staff One", "auto")
    other = w.login("owner.b@example.test")
    assert other.get(f"/portal/files/{fid}").status_code == 404
    assert other.get(f"/portal/questions/{rid}").status_code == 404
    assert w.post(other, f"/portal/questions/{rid}", {"body": "x"}).status_code == 404
    assert other.get(f"/demo/c/{store.client(w.conn, w.room_a)['uid']}/client").status_code == 403
    assert other.get(f"/portal/documents?client_id={w.room_a}").get_data(as_text=True).count("pl.pdf") == 0


def test_the_staff_hub_is_staff_only(w):
    assert "/login" in w.client().get("/ops").headers["Location"]
    assert w.login("owner.b@example.test").get("/ops").status_code == 403
    page = w.login("staff@example.test").get("/ops").get_data(as_text=True)
    assert "Accounts waiting" in page and "password_hash" not in page


def test_failed_mail_shows_on_the_hub_and_can_be_retried(w):
    notify.send(w.conn, "x", "z@example.test", "SYNTHETIC notice", "Body")
    w.conn.execute("UPDATE outbox SET status='failed', last_error='SMTPServerDisconnected' WHERE to_email='z@example.test'")
    w.conn.commit()
    mid = w.conn.execute("SELECT id FROM outbox WHERE to_email='z@example.test'").fetchone()[0]
    staff = w.login("staff@example.test")
    assert "SMTPServerDisconnected" in staff.get("/ops").get_data(as_text=True)
    w.post(staff, f"/ops/mail/{mid}/retry")
    assert w.conn.execute("SELECT status FROM outbox WHERE id=?", (mid,)).fetchone()[0] == "queued"


def test_the_help_and_privacy_pages_are_public_and_avoid_restricted_words(w):
    for path in ("/help", "/privacy", "/register", "/forgot"):
        page = w.client().get(path)
        assert page.status_code == 200
        text = re.sub(r"<[^>]+>", " ", page.get_data(as_text=True)).lower()
        for word in ("audit", "compilation"):
            assert word not in text, (path, word)
        assert " review" not in text, path


# ---------------------------------------------------------------- issue #8: owner template drafts stay in their room

DRAFT_MARK = "SYNTHETIC-DRAFT-MARK-7731"


def _owner_draft(w):
    c = _ready_owner(w)           # an owner of room A (a SYNTHETIC room, so no NDA gate)
    w.post(c, "/portal/templates/customer_revenue", {"customers.0.customer": DRAFT_MARK, "customers.0.rev_2024": "1,000"})
    assert DRAFT_MARK in json.dumps(portal_db.template_draft(w.conn, w.room_a, "customer_revenue")["data"])
    return c


def test_an_owners_draft_resumes_for_that_owner(w):
    c = _owner_draft(w)
    assert DRAFT_MARK in c.get("/portal/templates/customer_revenue").get_data(as_text=True)


def test_another_rooms_owner_never_sees_the_draft(w):
    _owner_draft(w)
    other = w.login("owner.b@example.test")
    for url in ("/portal", "/portal/templates", "/portal/templates/customer_revenue", "/portal/documents"):
        assert DRAFT_MARK not in other.get(url).get_data(as_text=True), url
    assert portal_db.template_draft(w.conn, w.room_b, "customer_revenue") is None


def test_public_pages_never_carry_draft_text(w):
    _owner_draft(w)
    anon = w.client()
    for url in ("/", "/marketplace", "/sample-report", "/login", "/register", "/help", "/privacy"):
        r = anon.get(url)
        assert DRAFT_MARK not in r.get_data(as_text=True), url
    r = anon.get("/portal/templates/customer_revenue")
    assert r.status_code in (302, 401, 403) and DRAFT_MARK not in r.get_data(as_text=True)
