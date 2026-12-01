"""Sign-in and everything an account holder does for themselves. Rules: accounts.py. Who may reach what: auth.py.

Public responses don't reveal whether an email has an account: registration, resend and forgot-password all
answer the same way, always hash a password where a password is involved, and only ever queue mail, which a
separate worker sends (so response time doesn't differ either).
"""
from __future__ import annotations

import re
import time
from urllib.parse import urlsplit

import segno
from flask import Response, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user, logout_user
from markupsafe import Markup

from . import accounts, auth, config, notify, onboarding, portal_db, store
from .auth import access

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MFA_STEP_SECONDS = 300
NO_MFA_DEMO = "Account settings are switched off on the public demo, because everyone shares its logins."


def safe_next(target: str | None, fallback: str) -> str:
    """Only a path on this site. Backslashes and control characters are refused because browsers treat '/\\\\x' as '//x'."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target or re.search(r"[\x00-\x1f]", target):
        return fallback
    parts = urlsplit(target)
    return target if not parts.scheme and not parts.netloc else fallback


def register(app, conn, cfg, limiter):
    sealer = notify.box(cfg)

    def root() -> str:
        return request.url_root

    def is_open() -> bool:
        return config.accounts_open(cfg)

    def me_row() -> dict:
        return portal_db.user_by_id(conn, current_user.id)

    def home_for(user: dict) -> str:
        if user["role"] == "owner":
            return url_for("portal_home")
        if user["role"] == "pending":
            return url_for("account_status")
        return url_for("home")

    def finish_login(row: dict, next_target: str | None = None):
        session.clear()                                   # new session on sign-in
        login_user(auth.User(row))
        auth.stamp_session()
        conn.execute("UPDATE users SET last_login=? WHERE id=?", (portal_db.now(), row["id"]))
        conn.commit()
        store.log(conn, row["name"], "login", row["client_id"])
        if next_target and (row["role"] == "staff" or next_target.startswith("/invite/")):
            return redirect(safe_next(next_target, home_for(row)))
        return redirect(home_for(row))

    def refresh_session(user_id: int):
        """After raising session_version: this browser stays signed in, every other one doesn't."""
        fresh = session.get("fresh_at")
        login_user(auth.User(portal_db.user_by_id(conn, user_id)))
        if fresh:
            session["fresh_at"] = fresh

    def demo_locked():
        if cfg.demo_mode:
            flash(NO_MFA_DEMO)
            return redirect(url_for("account"))
        return None

    # ---------- sign in / sign out ----------
    @app.route("/login", methods=["GET", "POST"])
    @access("public")
    def login():
        ctx = {"accounts_open": is_open(), "demo": cfg.demo_mode}
        if request.method == "GET":
            return render_template("login.html", error=None, email="", next=request.args.get("next") or "", **ctx)
        email = (request.form.get("email") or "").strip().lower()
        keys = ("ip:" + auth.client_ip(), "email:" + email)
        if limiter.blocked(*keys):
            store.log(conn, email or "?", "login blocked (rate limit)", detail=auth.client_ip())
            return render_template("login.html", error="Too many attempts. Wait 15 minutes and try again.",
                                   email=email, next=request.form.get("next") or "", **ctx), 429
        row = auth.verify(conn, email, request.form.get("password") or "")
        if not row:
            limiter.fail(*keys)
            store.log(conn, email or "?", "login failed", detail=auth.client_ip())
            return render_template("login.html", error="That email and password don't match.", email=email,
                                   next=request.form.get("next") or "", **ctx), 401
        limiter.clear(*keys)
        if row["mfa_enabled_at"]:
            target = request.form.get("next") or ""
            session.clear()
            session.update(mfa_uid=row["id"], mfa_at=time.time(), mfa_next=target)   # not signed in yet
            return redirect(url_for("login_mfa"))
        return finish_login(row, request.form.get("next"))

    @app.route("/login/demo", methods=["POST"])
    @access("public")
    def login_demo():
        """One-click sign-in for the shared demo logins, so a presenter doesn't type a password.
        Still a real sign-in: it verifies the configured demo credentials. Demo servers only."""
        if not cfg.demo_mode:
            abort(404)
        from . import demo
        # Only an explicit choice signs anyone in: a bare POST (no role) changes nothing.
        who = {"staff": (demo.DEMO_STAFF[0], cfg.demo_staff_password),
               "owner": (demo.DEMO_OWNER[0], cfg.demo_owner_password)}.get(request.form.get("role"))
        if who is None:
            abort(400)
        row = auth.verify(conn, *who)
        if not row:
            flash("That demo login isn't set up on this server.")
            return redirect(url_for("login"))
        return finish_login(row, request.form.get("next"))

    @app.route("/login/mfa", methods=["GET", "POST"])
    @access("public")
    def login_mfa():
        uid = session.get("mfa_uid")
        if not uid or time.time() - session.get("mfa_at", 0) > MFA_STEP_SECONDS:
            session.pop("mfa_uid", None)
            flash("Please sign in again.")
            return redirect(url_for("login"))
        row = portal_db.user_by_id(conn, uid)
        if not row or not row["active"] or not row["mfa_enabled_at"]:
            session.clear()
            return redirect(url_for("login"))
        if request.method == "GET":
            return render_template("account/login_mfa.html", error=None, use_recovery=request.args.get("recovery"))
        key = f"mfa:{uid}"
        if limiter.blocked(key, "ip:" + auth.client_ip()):
            store.log(conn, row["name"], "MFA blocked (rate limit)", row["client_id"], detail=auth.client_ip())
            return render_template("account/login_mfa.html", error="Too many attempts. Wait 15 minutes and try again.", use_recovery=None), 429
        recovery = (request.form.get("recovery") or "").strip()
        ok = accounts.use_recovery_code(conn, uid, recovery) if recovery else accounts.check_code(conn, sealer, row, request.form.get("code") or "")
        if not ok:
            limiter.fail(key, "ip:" + auth.client_ip())
            store.log(conn, row["name"], "MFA failed", row["client_id"], detail=auth.client_ip())
            return render_template("account/login_mfa.html", error="That code didn't work.", use_recovery=bool(recovery)), 401
        limiter.clear(key)
        if recovery:
            store.log(conn, row["name"], "recovery code used", row["client_id"], detail=f"{accounts.recovery_codes_left(conn, uid)} left")
            accounts.mail_notice(conn, row, "A Tieout recovery code was used", "A recovery code was just used to sign in to your account.")
        return finish_login(row, session.get("mfa_next"))

    @app.post("/logout")
    @access("public")
    def logout():
        if current_user.is_authenticated:
            store.log(conn, current_user.name, "logout", current_user.client_id)
        logout_user()
        session.clear()
        return redirect(url_for("login"))

    # ---------- create an account ----------
    @app.route("/register", methods=["GET", "POST"])
    @access("public")
    def register_account():
        if not is_open():
            return render_template("account/register_closed.html", demo=cfg.demo_mode), 403 if request.method == "POST" else 200
        if request.method == "GET":
            return render_template("account/register.html", error=None, form={})
        f = request.form
        name, email = (f.get("name") or "").strip()[:100], (f.get("email") or "").strip().lower()[:254]
        pw = f.get("password") or ""
        ip_key = "register:" + auth.client_ip()
        if limiter.blocked(ip_key):
            return render_template("account/register.html", error="Too many attempts from this connection. Please try again later.", form=f), 429
        limiter.fail(ip_key)
        if f.get("website"):                              # the field people can't see
            return redirect(url_for("register_sent"))
        error = None
        if not name:
            error = "Please enter your name."
        elif not EMAIL_RE.match(email):
            error = "Please enter a valid email address."
        else:
            error = auth.password_problem(pw, f.get("confirm"), email=email, name=name)
        if not error and not (f.get("ack_scope") and f.get("ack_privacy")):
            error = "Please read and tick both boxes."
        if error:
            return render_template("account/register.html", error=error, form=f), 400
        hashed = auth.hash_password(pw)                   # always, so existing and new emails take the same time
        existing = portal_db.user_by_email(conn, email)
        send_key = "send:" + email
        if not limiter.blocked(send_key):
            limiter.fail(send_key)
            if not existing:
                uid = accounts.create_pending(conn, email, name, hashed)
                store.log(conn, name, "account registered", detail=f"user {uid}")
                accounts.mail_verify(conn, cfg, portal_db.user_by_id(conn, uid), _verify_path, root())
            elif existing["active"] and not existing["email_verified_at"]:
                # Someone registered this address before and never confirmed it. Their password isn't replaced;
                # a reset link goes to the address, so whoever controls the mailbox ends up in control of the account.
                accounts.mail_reset(conn, cfg, existing, _reset_path, root(), kind="registration_collision")
            elif existing["active"]:
                accounts.mail_existing_account(conn, cfg, existing, root())
        return redirect(url_for("register_sent"))

    def _verify_path(raw):
        return url_for("verify_email", token=raw)

    def _reset_path(raw):
        return url_for("reset_password", token=raw)

    @app.get("/register/sent")
    @access("public")
    def register_sent():
        return render_template("account/sent.html", title="Check your email",
                               text="If this email can be used for a Tieout account, we've sent a link to it. It may take a few minutes. "
                                    "Check your spam folder too.")

    @app.route("/verify/<token>", methods=["GET", "POST"])
    @access("public")
    def verify_email(token):
        if request.method == "GET":        # opening the link changes nothing, so a mail scanner can't use it up
            return render_template("account/token.html", ok=bool(accounts.peek_token(conn, token, "verify_email")),
                                   title="Confirm your email", button="Confirm my email",
                                   bad="This link has expired or has already been used.")
        t = accounts.consume_token(conn, token, "verify_email")
        if not t:
            return render_template("account/token.html", ok=False, title="Confirm your email", bad="This link has expired or has already been used."), 410
        u = portal_db.user_by_id(conn, t["user_id"])
        accounts.mark_verified(conn, u["id"])
        store.log(conn, u["name"], "email verified", u["client_id"], detail=f"user {u['id']}")
        if u["role"] == "pending":
            notify.new_registration(conn, dedupe=f"registration:{u['id']}")
        flash("Your email is confirmed. Please sign in.")
        return redirect(url_for("login"))

    @app.route("/verify/resend", methods=["GET", "POST"])
    @access("public")
    def resend_verification():
        if not is_open():
            return render_template("account/register_closed.html", demo=cfg.demo_mode)
        if request.method == "GET":
            return render_template("account/email_form.html", title="Send the confirmation again", action=url_for("resend_verification"),
                                   intro="Enter your email and we'll send a new link if it's waiting to be confirmed.", button="Send link")
        email = (request.form.get("email") or "").strip().lower()
        keys = ("send:" + email, "sendip:" + auth.client_ip())
        if not limiter.blocked(*keys):
            limiter.fail(*keys)
            u = portal_db.user_by_email(conn, email)
            if u and u["active"] and not u["email_verified_at"]:
                accounts.mail_verify(conn, cfg, u, _verify_path, root())
        return redirect(url_for("register_sent"))

    # ---------- forgotten passwords ----------
    @app.route("/forgot", methods=["GET", "POST"])
    @access("public")
    def forgot_password():
        if not is_open():
            return render_template("account/forgot_closed.html", demo=cfg.demo_mode)
        if request.method == "GET":
            return render_template("account/email_form.html", title="Forgot your password?", action=url_for("forgot_password"),
                                   intro="Enter your email. If it has a Tieout account, we'll send a link to choose a new password.", button="Send link")
        email = (request.form.get("email") or "").strip().lower()
        keys = ("send:" + email, "sendip:" + auth.client_ip())
        if not limiter.blocked(*keys):
            limiter.fail(*keys)
            u = portal_db.user_by_email(conn, email)
            if u and u["active"]:
                accounts.mail_reset(conn, cfg, u, _reset_path, root())
                store.log(conn, u["name"], "password reset requested", u["client_id"], detail=auth.client_ip())
        return render_template("account/sent.html", title="Check your email",
                               text="If that email has a Tieout account, we've sent a link to choose a new password. It works for one hour.")

    @app.route("/reset/<token>", methods=["GET", "POST"])
    @access("public")
    def reset_password(token):
        t = accounts.peek_token(conn, token, "reset_password")
        if not t:
            return render_template("account/token.html", ok=False, title="Choose a new password", bad="This link has expired or has already been used. Ask for a new one."), 410
        u = portal_db.user_by_id(conn, t["user_id"])
        if request.method == "GET":
            return render_template("account/reset.html", error=None)
        pw = request.form.get("password") or ""
        bad = auth.password_problem(pw, request.form.get("confirm"), email=u["email"], name=u["name"])
        if bad:
            return render_template("account/reset.html", error=bad), 400
        if not accounts.consume_token(conn, token, "reset_password"):
            return render_template("account/token.html", ok=False, title="Choose a new password", bad="This link has already been used."), 410
        accounts.set_password(conn, u["id"], auth.hash_password(pw))
        accounts.mark_verified(conn, u["id"])             # the link reached the mailbox, which is what confirming proves
        store.log(conn, u["name"], "password reset", u["client_id"], detail=f"user {u['id']}")
        accounts.mail_notice(conn, u, "Your Tieout password was changed", "Your Tieout password was just changed, and every device was signed out.")
        logout_user()
        session.clear()
        flash("Your password is changed, and every device was signed out. Please sign in.")
        return redirect(url_for("login"))              # a reset never signs anyone in

    # ---------- invitations ----------
    @app.route("/invite/<token>", methods=["GET", "POST"])
    @access("public")
    def accept_invite(token):
        inv = portal_db.invite_by_token(conn, token)
        problem = portal_db.invite_problem(inv)
        if problem:
            return render_template("invite.html", error=problem, inv=None), 410 if inv else 404
        c = store.client(conn, inv["client_id"])
        existing = portal_db.user_by_email(conn, inv["email"])
        if existing:
            return _invite_for_existing(token, inv, c, existing)
        if request.method == "GET":
            return render_template("invite.html", error=None, inv=inv, room=c["name"], mode="new")
        pw = request.form.get("password") or ""
        bad = auth.password_problem(pw, request.form.get("confirm"), email=inv["email"], name=inv["name"])
        if bad:
            return render_template("invite.html", error=bad, inv=inv, room=c["name"], mode="new"), 400
        try:
            uid = portal_db.use_invite(conn, inv, auth.hash_password(pw))
        except ValueError:
            return render_template("invite.html", error="This invitation can't be used. Ask Tieout for a new one.", inv=None), 409
        portal_db.seed_checklist(conn, inv["client_id"], inv["created_by"])
        store.log(conn, inv["name"], "invite accepted", inv["client_id"], detail=inv["email"])
        return finish_login(portal_db.user_by_id(conn, uid))

    def _invite_for_existing(token, inv, c, existing):
        """An account already exists: it must sign in, and its password is never touched."""
        mine = current_user.is_authenticated and current_user.id == existing["id"]
        if request.method == "GET":
            return render_template("invite.html", error=None, inv=inv, room=c["name"], mode="confirm" if mine else "signin", token=token)
        if not mine or not request.form.get("accept"):
            return render_template("invite.html", error="This invitation can't be used. Ask Tieout for a new one.", inv=None), 409
        try:
            accounts.accept_existing_invite(conn, inv, existing)
        except accounts.Refused as exc:
            return render_template("invite.html", error=str(exc), inv=None), 409
        store.log(conn, existing["name"], "invite accepted (existing account)", inv["client_id"], detail=inv["email"])
        refresh_session(existing["id"])
        return redirect(url_for("portal_home"))

    # ---------- the account page ----------
    @app.get("/account/status")
    @access("signed_in")
    def account_status():
        if current_user.is_owner:
            return redirect(url_for("portal_home"))
        if current_user.is_staff:
            return redirect(url_for("home"))
        return render_template("account/status.html", steps=onboarding.steps(conn, me_row()), me_row=me_row())

    @app.post("/account/status/resend")
    @access("signed_in")
    def account_resend():
        u = me_row()
        key = "send:" + u["email"]
        if u["email_verified_at"]:
            flash("Your email is already confirmed.")
        elif limiter.blocked(key):
            flash("We've sent several links already. Please wait an hour, and check your spam folder.")
        else:
            limiter.fail(key)
            accounts.mail_verify(conn, cfg, u, _verify_path, root())
            flash("We've sent a new link.")
        return redirect(url_for("account_status"))

    @app.get("/account")
    @access("signed_in")
    def account():
        u = me_row()
        return render_template("account/settings.html", u=u, codes_left=accounts.recovery_codes_left(conn, u["id"]),
                               staff_must_mfa=current_user.is_staff and auth.staff_must_have_mfa(), demo=cfg.demo_mode)

    @app.post("/account/profile")
    @access("signed_in")
    def account_profile():
        if (r := demo_locked()):
            return r
        name = (request.form.get("name") or "").strip()[:100]
        if not name:
            flash("Your name can't be empty.")
            return redirect(url_for("account"))
        conn.execute("UPDATE users SET name=? WHERE id=?", (name, current_user.id))
        conn.commit()
        store.log(conn, name, "profile updated", current_user.client_id)
        flash("Saved.")
        return redirect(url_for("account"))

    @app.post("/account/notifications")
    @access("signed_in")
    def account_notifications():
        if (r := demo_locked()):
            return r
        conn.execute("UPDATE users SET notify_questions=?, notify_reports=?, notify_staff=? WHERE id=?",
                     (int(bool(request.form.get("questions"))), int(bool(request.form.get("reports"))),
                      int(bool(request.form.get("staff"))), current_user.id))
        conn.commit()
        flash("Saved. Security messages, like a changed password, always go out.")
        return redirect(url_for("account"))

    @app.post("/account/password")
    @access("signed_in")
    def account_password():
        if (r := demo_locked()):
            return r
        u = me_row()
        key = f"email:{u['email']}"
        if limiter.blocked(key):
            flash("Too many attempts. Wait 15 minutes and try again.")
            return redirect(url_for("account"))
        if not auth.check_password(u, request.form.get("current") or ""):
            limiter.fail(key)
            store.log(conn, u["name"], "password change failed", u["client_id"])
            flash("Your current password wasn't right.")
            return redirect(url_for("account"))
        pw = request.form.get("password") or ""
        bad = auth.password_problem(pw, request.form.get("confirm"), email=u["email"], name=u["name"])
        if bad:
            flash(bad)
            return redirect(url_for("account"))
        accounts.set_password(conn, u["id"], auth.hash_password(pw))
        store.log(conn, u["name"], "password changed", u["client_id"])
        accounts.mail_notice(conn, u, "Your Tieout password was changed", "Your Tieout password was just changed.")
        refresh_session(u["id"])
        flash("Password changed. Other devices were signed out.")
        return redirect(url_for("account"))

    @app.post("/account/email")
    @access("signed_in")
    @auth.fresh_required
    def account_email():
        if (r := demo_locked()):
            return r
        u = me_row()
        new = (request.form.get("email") or "").strip().lower()[:254]
        if not EMAIL_RE.match(new) or new == u["email"].lower():
            flash("Please enter a different, valid email address.")
            return redirect(url_for("account"))
        key = "send:" + new
        if not limiter.blocked(key):
            limiter.fail(key)
            if not portal_db.user_by_email(conn, new):
                raw, exp = accounts.issue_token(conn, u["id"], "change_email", new_email=new)
                notify.send(conn, "change_email", new, "Confirm your new email for Tieout",
                            f"Hello,\n\nConfirm this as your new Tieout email. The link works once, for 1 hour:\n\n{notify.ACTION_MARK}\n\nIf this wasn't you, ignore this message.\n",
                            action=accounts.link(cfg, url_for("confirm_email_change", token=raw), root()), action_expires=exp, sealer=sealer)
            accounts.mail_notice(conn, u, "A change to your Tieout email was requested", "Someone signed in to your account and asked to change its email.")
            store.log(conn, u["name"], "email change requested", u["client_id"])
        flash("If that address can be used, we've sent it a link. Your email stays the same until the link is used.")
        return redirect(url_for("account"))

    @app.route("/account/email/<token>", methods=["GET", "POST"])
    @access("public")
    def confirm_email_change(token):
        if request.method == "GET":
            return render_template("account/token.html", ok=bool(accounts.peek_token(conn, token, "change_email")), title="Confirm your new email",
                                   button="Confirm new email", bad="This link has expired or has already been used.")
        t = accounts.consume_token(conn, token, "change_email")
        if not t or not accounts.change_email(conn, t["user_id"], t["new_email"]):
            return render_template("account/token.html", ok=False, title="Confirm your new email", bad="This link can't be used."), 410
        u = portal_db.user_by_id(conn, t["user_id"])
        store.log(conn, u["name"], "email changed", u["client_id"], detail=f"user {u['id']}")
        logout_user()
        session.clear()
        flash("Your email is changed, and every device was signed out. Please sign in with the new address.")
        return redirect(url_for("login"))

    @app.post("/account/sign-out-everywhere")
    @access("signed_in")
    def account_signout_all():
        if (r := demo_locked()):
            return r
        accounts.end_all_sessions(conn, current_user.id)
        store.log(conn, current_user.name, "signed out everywhere", current_user.client_id)
        logout_user()
        session.clear()
        flash("You're signed out on every device.")
        return redirect(url_for("login"))

    @app.route("/account/confirm", methods=["GET", "POST"])
    @access("signed_in")
    def account_confirm():
        """Prove it's still you before a sensitive change."""
        target = safe_next(request.values.get("next"), url_for("account"))
        u = me_row()
        if request.method == "GET":
            return render_template("account/confirm.html", next=target, needs_code=bool(u["mfa_enabled_at"]), error=None)
        key = f"email:{u['email']}"
        if limiter.blocked(key):
            return render_template("account/confirm.html", next=target, needs_code=bool(u["mfa_enabled_at"]), error="Too many attempts. Wait 15 minutes and try again."), 429
        ok = auth.check_password(u, request.form.get("password") or "") and (
            not u["mfa_enabled_at"] or accounts.check_code(conn, sealer, u, request.form.get("code") or ""))
        if not ok:
            limiter.fail(key)
            store.log(conn, u["name"], "re-authentication failed", u["client_id"])
            return render_template("account/confirm.html", next=target, needs_code=bool(u["mfa_enabled_at"]), error="That didn't match."), 401
        session["fresh_at"] = time.time()
        return redirect(target)

    # ---------- authenticator app ----------
    def _qr(uri: str) -> Markup:
        return Markup(segno.make(uri, error="m").svg_inline(scale=4, title="Scan this with your authenticator app", dark="#111", light="#fff"))

    def _no_store(page) -> Response:
        r = Response(page)
        r.headers["Cache-Control"] = "no-store"
        return r

    @app.get("/account/mfa")
    @access("signed_in")
    @auth.fresh_required
    def account_mfa():
        if (r := demo_locked()):
            return r
        u = me_row()
        uri = accounts.pending_uri(sealer, u)
        secret = uri.split("secret=")[1].split("&")[0] if uri else None
        return _no_store(render_template("account/mfa.html", u=u, uri=uri, qr=_qr(uri) if uri else None, secret=secret, error=None,
                                         codes_left=accounts.recovery_codes_left(conn, u["id"]),
                                         staff_must_mfa=current_user.is_staff and auth.staff_must_have_mfa()))

    @app.post("/account/mfa/start")
    @access("signed_in")
    @auth.fresh_required
    def account_mfa_start():
        if (r := demo_locked()):
            return r
        u = me_row()
        if u["mfa_enabled_at"]:
            flash("An authenticator app is already set up.")
        else:
            accounts.begin_mfa(conn, sealer, u)
        return redirect(url_for("account_mfa"))

    @app.post("/account/mfa/confirm")
    @access("signed_in")
    @auth.fresh_required
    def account_mfa_confirm():
        if (r := demo_locked()):
            return r
        u = me_row()
        key = f"mfa:{u['id']}"
        if limiter.blocked(key):
            flash("Too many attempts. Wait 15 minutes and try again.")
            return redirect(url_for("account_mfa"))
        codes = accounts.confirm_mfa(conn, sealer, u, request.form.get("code") or "")
        if codes is None:
            limiter.fail(key)
            flash("That code didn't work. Check the time on your phone and try the next code.")
            return redirect(url_for("account_mfa"))
        limiter.clear(key)
        store.log(conn, u["name"], "MFA enabled", u["client_id"])
        accounts.mail_notice(conn, u, "Two-step sign-in is on", "An authenticator app was just added to your Tieout account.")
        refresh_session(u["id"])
        return _no_store(render_template("account/recovery_codes.html", codes=codes))

    @app.post("/account/mfa/recovery-codes")
    @access("signed_in")
    @auth.fresh_required
    def account_mfa_codes():
        if (r := demo_locked()):
            return r
        u = me_row()
        if not u["mfa_enabled_at"]:
            abort(400)
        codes = accounts.new_recovery_codes(conn, u["id"])
        store.log(conn, u["name"], "recovery codes replaced", u["client_id"])
        return _no_store(render_template("account/recovery_codes.html", codes=codes))

    @app.post("/account/mfa/remove")
    @access("signed_in")
    @auth.fresh_required
    def account_mfa_remove():
        if (r := demo_locked()):
            return r
        u = me_row()
        if current_user.is_staff and auth.staff_must_have_mfa():
            flash("Staff accounts must keep two-step sign-in on this server. Add the new app by having another staff member reset it.")
            return redirect(url_for("account_mfa"))
        accounts.remove_mfa(conn, u["id"], u["name"], "removed by the account holder")
        accounts.mail_notice(conn, u, "Two-step sign-in is off", "The authenticator app was just removed from your Tieout account.")
        refresh_session(u["id"])
        flash("Two-step sign-in is off.")
        return redirect(url_for("account"))
