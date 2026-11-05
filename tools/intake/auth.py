"""Who may use what. Enforced on the server for every request.

Roles
  staff   the Tieout team: every room, every page.
  owner   one business owner: only the client portal (/portal) of their own room.

Every view declares its audience with @access("public" | "staff" | "owner"). A request hook
(enforce) checks the declaration before the view runs, and a view with NO declaration is refused
(default deny), so a forgotten decorator fails closed. tools/tests/test_portal.py walks every
registered route to prove it.

Also here: password hashing (Werkzeug scrypt), sign-in sessions (Flask-Login), CSRF tokens on
every POST, login rate limiting, and the room-ID converter that keeps numeric ids out of URLs.
"""
from __future__ import annotations

import hmac
import re
import secrets
import time
from collections import defaultdict, deque
from functools import wraps

from flask import abort, current_app, redirect, request, session, url_for
from flask_login import AnonymousUserMixin, LoginManager, UserMixin, current_user
from markupsafe import Markup
from werkzeug.routing import BaseConverter, ValidationError
from werkzeug.security import check_password_hash, generate_password_hash

from . import portal_db, store

LEVELS = ("public", "staff", "owner", "staff_or_admin")
MIN_PASSWORD = 10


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


def hash_password(pw: str) -> str:
    return generate_password_hash(pw, method="scrypt")


def password_problem(pw: str, confirm: str | None = None) -> str | None:
    if len(pw or "") < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters. A short sentence is easy to remember."
    if confirm is not None and pw != confirm:
        return "The two passwords don't match."
    return None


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
        row = portal_db.user_by_id(conn, int(uid)) if str(uid).isdigit() else None
        return User(row) if row and row["active"] else None
    return lm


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
    if level == "staff_or_admin":     # the inquiry queue: staff, or the admin password checked by the view. Never an owner.
        if current_user.is_authenticated and current_user.is_owner:
            abort(403)
        return None
    if not current_user.is_authenticated:
        return redirect(url_for("login", next=request.full_path.rstrip("?") if request.method == "GET" else None))
    if level == "staff":
        if not current_user.is_staff:
            abort(403)
        return None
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
    """Failed sign-ins per `window` seconds: 5 per email (one account can't be guessed at), 20 per
    IP address (one machine can't spray many accounts, but one person's typos don't lock out a whole
    office behind the same address). In memory, so it resets on restart and is per server process
    (fine for one gunicorn worker; see build note)."""

    LIMITS = {"email": 5, "ip": 20}

    def __init__(self, window=15 * 60):
        self.window = window
        self.fails: dict[str, deque] = defaultdict(deque)

    def _prune(self, key):
        q, cut = self.fails[key], time.monotonic() - self.window
        while q and q[0] < cut:
            q.popleft()
        return q

    def blocked(self, *keys) -> bool:
        return any(len(self._prune(k)) >= self.LIMITS.get(k.split(":", 1)[0], 5) for k in keys if k)

    def fail(self, *keys):
        for k in keys:
            if k:
                self._prune(k).append(time.monotonic())

    def clear(self, *keys):
        for k in keys:
            self.fails.pop(k, None)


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
    # Render puts the visitor's address first in X-Forwarded-For.
    fwd = request.headers.get("X-Forwarded-For", "")
    return (fwd.split(",")[0].strip() if fwd else request.remote_addr) or "?"
