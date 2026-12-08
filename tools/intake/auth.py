"""Who may use what. Enforced on the server for every request.

Roles
  staff   the Tieout team: every room, every page.
  owner   one business owner: only the client portal (/portal) of their own room.
  pending registered, with no room and no permissions: only their own account pages.

Every view declares its audience with @access("public" | "signed_in" | "staff" | "owner"). A request hook
(enforce) checks the declaration before the view runs, and a view with NO declaration is refused
(default deny), so a forgotten decorator fails closed. tools/tests/test_portal.py walks every
registered route to prove it.

Also here: password hashing (Werkzeug scrypt), sign-in sessions (Flask-Login), CSRF tokens on
every POST, login rate limiting, and the room-ID converter that keeps numeric ids out of URLs.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from functools import wraps
from urllib.parse import urlsplit

from flask import abort, current_app, flash, redirect, request, session, url_for
from flask_login import AnonymousUserMixin, LoginManager, UserMixin, current_user, logout_user
from markupsafe import Markup
from werkzeug.routing import BaseConverter, ValidationError
from werkzeug.security import check_password_hash, generate_password_hash

from . import portal_db, store

LEVELS = ("public", "signed_in", "staff", "owner", "staff_or_admin")
MIN_PASSWORD = 15       # OWASP Authentication Cheat Sheet: at least 15 where MFA isn't required of everyone
MAX_PASSWORD = 256
FRESH_SECONDS = 15 * 60
COMMON_PASSWORDS = {"password", "qwerty", "letmein", "welcome", "123456", "tieout", "admin", "changeme"}


# ---------------------------------------------------------------- one shared database connection

def one_request_at_a_time(wsgi_app):
    """The app shares one SQLite connection, which can't serve two requests at once: a page and its stylesheet fetched
    together on a threaded server were reproduced returning 500s. Production already runs one thread (render*.yaml).
    This makes the same thing true on any server, including Flask's own, which is threaded by default."""
    lock = threading.Lock()

    def serve(environ, start_response):
        with lock:
            result = wsgi_app(environ, start_response)
            try:
                return [b"".join(result)]
            finally:
                if hasattr(result, "close"):
                    result.close()
    return serve


# ---------------------------------------------------------------- the declaration

def access(level: str):
    """Declare who may call a view. Must be the decorator nearest the function."""
    if level not in LEVELS:
        raise ValueError(f"access level must be one of {LEVELS}")

    def deco(fn):
        fn._access = level

        @wraps(fn)
        def inner(*a, **kw):
            return fn(*a, **kw)
        inner._access = level
        return inner
    return deco


def level_of(endpoint: str | None) -> str | None:
    view = current_app.view_functions.get(endpoint) if endpoint else None
    return getattr(view, "_access", None)


# ---------------------------------------------------------------- users

class User(UserMixin):
    def __init__(self, row: dict):
        self.row = row
        self.id = row["id"]
        self.email = row["email"]
        self.name = row["name"]
        self.role = row["role"]
        self.client_id = row["client_id"]
        self.session_version = row.get("session_version", 0)

    def get_id(self):
        # Carries the version: raising it in the database ends every session for this account at once.
        return f"{self.id}:{self.session_version}"

    @property
    def is_pending(self):
        return self.role == "pending"

    @property
    def is_staff(self):
        return self.role == "staff"

    @property
    def is_owner(self):
        return self.role == "owner"


class Anonymous(AnonymousUserMixin):
    name = None
    role = None
    client_id = None
    is_staff = False
    is_owner = False
    is_pending = False


def hash_password(pw: str) -> str:
    return generate_password_hash(pw, method="scrypt")


def password_problem(pw: str, confirm: str | None = None, email: str | None = None, name: str | None = None) -> str | None:
    """Length, not character rules (OWASP). Refuses the obvious and anything built on the person's own details."""
    pw = pw or ""
    if len(pw) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters. A short sentence is easy to remember."
    if len(pw) > MAX_PASSWORD:
        return f"Use at most {MAX_PASSWORD} characters."
    squeezed = re.sub(r"[^a-z0-9]", "", pw.lower())
    if len(set(squeezed)) < 5 or any(squeezed.replace(c, "") == "" for c in COMMON_PASSWORDS):
        return "That password is too easy to guess. Try a short sentence."
    for own in (email, (email or "").split("@")[0], name):
        if own and len(own) >= 4 and re.sub(r"[^a-z0-9]", "", own.lower()) == squeezed:
            return "Your password can't just be your name or email."
    if confirm is not None and pw != confirm:
        return "The two passwords don't match."
    return None


def check_password(row: dict, pw: str) -> bool:
    return check_password_hash(row["password_hash"], pw or "")


def verify(conn, email: str, pw: str) -> dict | None:
    u = portal_db.user_by_email(conn, email or "")
    # Hash even when the email is unknown, so response time doesn't reveal which emails exist.
    ok = check_password_hash(u["password_hash"] if u else _DUMMY_HASH, pw or "")
    return u if (u and ok and u["active"]) else None


_DUMMY_HASH = generate_password_hash("not-a-real-password-xx", method="scrypt")


def init_login(app, conn) -> LoginManager:
    lm = LoginManager(app)
    lm.anonymous_user = Anonymous
    lm.login_view = "login"
    lm.login_message = None
    lm.session_protection = "strong"

    @lm.user_loader
    def load(uid):
        # Checked on every request: a disabled account or a raised session version takes effect at once.
        ident, _, version = str(uid).partition(":")
        row = portal_db.user_by_id(conn, int(ident)) if ident.isdigit() else None
        return User(row) if row and row["active"] and version == str(row["session_version"]) else None
    return lm


# ---------------------------------------------------------------- session lifetime and fresh sign-in

def stamp_session():
    t = time.time()
    session.update(auth_at=t, seen_at=t, fresh_at=t)


def expire_sessions():
    """before_request hook: too long idle, or too long since signing in, ends the session."""
    if not current_user.is_authenticated:
        return None
    cfg = current_app.config["TIEOUT"]
    t = time.time()
    if t - session.get("seen_at", 0) > cfg.session_idle_minutes * 60 or t - session.get("auth_at", 0) > cfg.session_max_hours * 3600:
        logout_user()
        session.clear()
        flash("You were signed out to keep your account safe. Please sign in again.")
        return None if request.endpoint == "login" else redirect(url_for("login"))
    if t - session.get("seen_at", 0) > 60:      # rewrite the cookie at most once a minute
        session["seen_at"] = t
    return None


def fresh_required(fn):
    """Sensitive changes need a recent password (and code, with MFA on), not just an open session."""
    @wraps(fn)
    def inner(*a, **kw):
        if time.time() - session.get("fresh_at", 0) > FRESH_SECONDS:
            if request.method == "GET":
                target = request.full_path.rstrip("?")
            else:     # a POST can't be replayed: go back to the page it came from, to try again
                ref = urlsplit(request.referrer or "")
                target = ref.path if ref.netloc == request.host and ref.path else url_for("account")
                flash("Please confirm it's you, then try that again.")
            return redirect(url_for("account_confirm", next=target))
        return fn(*a, **kw)
    inner._access = getattr(fn, "_access", None)
    return inner


def staff_must_have_mfa() -> bool:
    from . import config
    # shortcut: STAFF_MFA_OPTIONAL=true lets staff sign in with a password alone; delete the variable to require MFA again.
    if os.environ.get("STAFF_MFA_OPTIONAL", "").lower() == "true":
        return False
    return config.must_be_strict(current_app.config["TIEOUT"])


# ---------------------------------------------------------------- the gate (runs before every view)

def enforce(conn):
    """before_request hook. Returns a response to stop the request, or None to let it through."""
    if request.endpoint is None:          # 404 / 405: let Flask answer
        return None
    level = level_of(request.endpoint)
    if level is None:
        abort(403)                        # default deny: no declaration, no access
    if level == "public":
        return None
    if level == "staff_or_admin":     # the inquiry queue: staff, or the admin password checked by the view. Never an owner or a pending account.
        if current_user.is_authenticated and not current_user.is_staff:
            abort(403)
        if current_user.is_staff and staff_must_have_mfa() and not current_user.row.get("mfa_enabled_at"):
            return redirect(url_for("account_mfa"))
        return None
    if not current_user.is_authenticated:
        return redirect(url_for("login", next=request.full_path.rstrip("?") if request.method == "GET" else None))
    if level == "signed_in":
        return None
    if current_user.is_staff and staff_must_have_mfa() and not current_user.row.get("mfa_enabled_at"):
        return redirect(url_for("account_mfa"))   # on a server, staff do nothing else until two-step sign-in is on
    if level == "staff":
        if not current_user.is_staff:
            abort(403)
        return None
    if current_user.is_pending:           # no room yet: their status page says where they stand
        return redirect(url_for("account_status")) if request.method == "GET" else abort(403)
    # owner level: an owner, or staff using "View as client" (read-only, see portal_room())
    if current_user.is_owner:
        if not current_user.client_id or not store.client(conn, current_user.client_id):
            abort(403)
        return None
    if current_user.is_staff and session.get("view_as"):
        if request.method != "GET":
            abort(403)                    # staff viewing as the client can look, not act
        return None
    abort(403)


def portal_room(conn) -> dict:
    """The one room the current portal request is about: the owner's own, never from the URL."""
    if current_user.is_owner:
        return store.client(conn, current_user.client_id)
    cid = session.get("view_as")
    c = store.client(conn, cid) if cid else None
    if not c:
        abort(403)
    return c


# ---------------------------------------------------------------- CSRF

def csrf_token() -> str:
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


def check_csrf():
    """before_request hook: every state-changing request carries the session's token."""
    if request.method in ("GET", "HEAD", "OPTIONS") or not current_app.config.get("CSRF_ENABLED", True):
        return None
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
    if not (session.get("_csrf") and hmac.compare_digest(sent, session["_csrf"])):
        abort(400, description="This form expired. Go back, reload the page and try again.")
    return None


_FORM_RE = re.compile(r"(<form\b[^>]*\bmethod=[\"']?post[\"']?[^>]*>)", re.I)


def inject_csrf(response):
    """after_request: add the hidden token field to every POST form in every HTML page, so no
    template can forget it."""
    if response.mimetype == "text/html" and not response.direct_passthrough:
        try:
            html = response.get_data(as_text=True)
        except RuntimeError:
            return response
        if "<form" in html:
            field = Markup('<input type="hidden" name="csrf_token" value="{}">').format(csrf_token())
            response.set_data(_FORM_RE.sub(lambda m: m.group(1) + str(field), html))
    return response


# ---------------------------------------------------------------- login rate limiting

class RateLimiter:
    """Attempts per window, kept in the database so a restart doesn't reset them. Keys are hashed, so no email or
    address is stored here. Sign-in: 5 failures per email (one account can't be guessed at), 20 per IP address
    (one machine can't spray many accounts, but one person's typos don't lock out a whole office)."""

    LIMITS = {"email": (5, 900), "ip": (20, 900), "mfa": (5, 900), "send": (3, 3600), "sendip": (20, 3600), "register": (20, 3600)}

    def __init__(self, conn):
        self.conn = conn

    @staticmethod
    def _key(k: str) -> str:
        return hashlib.sha256(k.encode()).hexdigest()

    def _limit(self, k: str) -> tuple[int, int]:
        return self.LIMITS.get(k.split(":", 1)[0], (5, 900))

    def blocked(self, *keys) -> bool:
        now = time.time()
        for k in keys:
            if k:
                n, window = self._limit(k)
                if self.conn.execute("SELECT COUNT(*) FROM rate_events WHERE key=? AND at>?", (self._key(k), now - window)).fetchone()[0] >= n:
                    return True
        return False

    def fail(self, *keys):
        now = time.time()
        self.conn.execute("DELETE FROM rate_events WHERE at<?", (now - 86400,))
        self.conn.executemany("INSERT INTO rate_events VALUES (?,?)", [(self._key(k), now) for k in keys if k])
        self.conn.commit()

    def clear(self, *keys):
        self.conn.executemany("DELETE FROM rate_events WHERE key=?", [(self._key(k),) for k in keys if k])
        self.conn.commit()


# ---------------------------------------------------------------- unguessable room ids in URLs

def room_converter(conn):
    class RoomConverter(BaseConverter):
        """URL <room:cid>: the URL shows the room's uuid; the view receives the numeric id."""
        regex = r"[0-9a-f]{32}"

        def to_python(self, value):
            c = store.client_by_uid(conn, value)
            if not c:
                raise ValidationError()
            return c["id"]

        def to_url(self, value):
            if isinstance(value, int) or str(value).isdigit():
                c = store.client(conn, int(value))
                if not c:
                    raise ValueError(f"no room {value}")
                return c["uid"]
            return str(value)
    return RoomConverter


def display_name() -> str | None:
    return current_user.name if current_user.is_authenticated else None


def client_ip() -> str:
    """The address our own proxies saw. Anyone can put anything at the front of X-Forwarded-For, so only the
    entries added by the TRUSTED_PROXY_HOPS proxies we run behind count. With 0 hops the header is ignored."""
    hops = current_app.config["TIEOUT"].trusted_proxy_hops
    parts = [p.strip() for p in request.headers.get("X-Forwarded-For", "").split(",") if p.strip()]
    if hops > 0 and len(parts) >= hops:
        return parts[-hops]
    return request.remote_addr or "?"
