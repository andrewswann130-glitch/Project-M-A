"""Identities: registration, single-use tokens, approval, MFA, and ending sessions. No web code here.

A registration creates a `pending` user: no engagement, no staff permission, no room, no uploads. Only an explicit
staff approval or an invitation issued by staff turns it into an owner, and the room always comes from that staff
decision: never from an email domain, a business name, or anything the registrant sends.

Tokens are random, and only a hash is stored, salted with the purpose so a reset token can't be replayed as a
verification token. Consuming one is a single conditional UPDATE, so of any number of simultaneous attempts
exactly one succeeds.
"""
from __future__ import annotations

import hashlib
import secrets
import time
from datetime import datetime, timedelta, timezone

import pyotp
from cryptography.fernet import InvalidToken

from . import notify, portal_db, store

TOKEN_HOURS = {"verify_email": 48, "reset_password": 1, "change_email": 1}
RECOVERY_CODES = 10
MFA_ISSUER = "Tieout"


class Refused(ValueError):
    """Plain words for staff or the account holder."""


def _utc_iso(delta_hours: float = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=delta_hours)).isoformat(timespec="seconds")


# ---------------------------------------------------------------- tokens

def _hash(purpose: str, raw: str) -> str:
    return hashlib.sha256(f"{purpose}:{raw}".encode()).hexdigest()


def issue_token(conn, user_id: int, purpose: str, new_email: str | None = None) -> tuple[str, str]:
    """A new token for this purpose cancels earlier ones. Returns (raw token, expiry); the raw token isn't stored."""
    conn.execute("UPDATE account_tokens SET revoked_at=? WHERE user_id=? AND purpose=? AND consumed_at IS NULL AND revoked_at IS NULL",
                 (portal_db.now(), user_id, purpose))
    raw = secrets.token_urlsafe(32)
    expires = _utc_iso(TOKEN_HOURS[purpose])
    conn.execute("INSERT INTO account_tokens (token_hash, purpose, user_id, new_email, created_at, expires_at) VALUES (?,?,?,?,?,?)",
                 (_hash(purpose, raw), purpose, user_id, new_email, portal_db.now(), expires))
    conn.commit()
    return raw, expires


def peek_token(conn, raw: str, purpose: str) -> dict | None:
    """Is this link good, without using it? GET pages use this, so a mail scanner opening a link changes nothing."""
    r = conn.execute("SELECT * FROM account_tokens WHERE token_hash=? AND purpose=? AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>?",
                     (_hash(purpose, raw or ""), purpose, portal_db.now())).fetchone()
    return dict(r) if r else None


def consume_token(conn, raw: str, purpose: str) -> dict | None:
    """Exactly one caller gets the row. Expired, revoked, reused or wrong-purpose tokens get None."""
    h = _hash(purpose, raw or "")
    n = conn.execute("UPDATE account_tokens SET consumed_at=? WHERE token_hash=? AND purpose=? AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>?",
                     (portal_db.now(), h, purpose, portal_db.now())).rowcount
    conn.commit()
    if n != 1:
        return None
    return dict(conn.execute("SELECT * FROM account_tokens WHERE token_hash=?", (h,)).fetchone())


def revoke_tokens(conn, user_id: int):
    conn.execute("UPDATE account_tokens SET revoked_at=? WHERE user_id=? AND consumed_at IS NULL AND revoked_at IS NULL", (portal_db.now(), user_id))
    conn.commit()


# ---------------------------------------------------------------- identity

def create_pending(conn, email: str, name: str, password_hash: str) -> int:
    cur = conn.execute("INSERT INTO users (email, name, role, password_hash, created_at, acknowledged_at, password_changed_at) "
                       "VALUES (?,?,'pending',?,?,?,?)", (email.strip().lower(), name.strip(), password_hash, portal_db.now(), portal_db.now(), portal_db.now()))
    conn.commit()
    return cur.lastrowid


def mark_verified(conn, user_id: int):
    conn.execute("UPDATE users SET email_verified_at=COALESCE(email_verified_at, ?) WHERE id=?", (portal_db.now(), user_id))
    conn.commit()


def end_all_sessions(conn, user_id: int):
    conn.execute("UPDATE users SET session_version=session_version+1 WHERE id=?", (user_id,))
    conn.commit()


def set_password(conn, user_id: int, password_hash: str):
    """Ends every session and cancels outstanding links for this account."""
    conn.execute("UPDATE users SET password_hash=?, password_changed_at=?, session_version=session_version+1 WHERE id=?",
                 (password_hash, portal_db.now(), user_id))
    conn.commit()
    revoke_tokens(conn, user_id)


def change_email(conn, user_id: int, new_email: str) -> bool:
    if portal_db.user_by_email(conn, new_email):
        return False
    conn.execute("UPDATE users SET email=?, email_verified_at=?, session_version=session_version+1 WHERE id=?",
                 (new_email.strip().lower(), portal_db.now(), user_id))
    conn.commit()
    return True


def approve(conn, user_id: int, client_id: int, who: str) -> str:
    """Staff attach a verified pending account to one room. Repeating it is harmless. Returns 'approved' or 'already'."""
    u = portal_db.user_by_id(conn, user_id)
    if not u:
        raise Refused("That account doesn't exist.")
    if u["role"] == "owner" and u["client_id"] == client_id:
        return "already"
    if u["role"] != "pending":
        raise Refused("That account already has access. An account belongs to one room, and staff accounts can't be assigned.")
    if not u["active"]:
        raise Refused("That account is disabled.")
    if not u["email_verified_at"]:
        raise Refused("That person hasn't confirmed their email yet.")
    if not store.client(conn, client_id):
        raise Refused("That room doesn't exist.")
    n = conn.execute("UPDATE users SET role='owner', client_id=?, approved_at=?, approved_by=?, session_version=session_version+1 "
                     "WHERE id=? AND role='pending' AND active=1 AND email_verified_at IS NOT NULL",
                     (client_id, portal_db.now(), who, user_id)).rowcount
    conn.commit()
    if n != 1:
        raise Refused("That account changed while you were looking. Reload and try again.")
    store.log(conn, who, "account approved and assigned", client_id, detail=f"user {user_id}")
    portal_db.seed_checklist(conn, client_id, who)
    return "approved"


def disable(conn, user_id: int, who: str):
    conn.execute("UPDATE users SET active=0, disabled_at=?, disabled_by=?, session_version=session_version+1 WHERE id=?",
                 (portal_db.now(), who, user_id))
    conn.commit()
    revoke_tokens(conn, user_id)
    store.log(conn, who, "account disabled", (portal_db.user_by_id(conn, user_id) or {}).get("client_id"), detail=f"user {user_id}")


def enable(conn, user_id: int, who: str):
    conn.execute("UPDATE users SET active=1, disabled_at=NULL, disabled_by=NULL WHERE id=?", (user_id,))
    conn.commit()
    store.log(conn, who, "account enabled", (portal_db.user_by_id(conn, user_id) or {}).get("client_id"), detail=f"user {user_id}")


def accept_existing_invite(conn, inv: dict, user: dict) -> None:
    """An account that has signed in takes up an invitation addressed to it. Credentials are never touched."""
    if user["email"].lower() != inv["email"].lower():
        raise Refused("This invitation is for a different email address.")
    if user["role"] == "owner" and user["client_id"] != inv["client_id"] or user["role"] == "staff":
        raise Refused("This account can't join that room. Ask Tieout to look at it.")
    with conn:
        n = conn.execute("UPDATE invites SET used_at=? WHERE id=? AND used_at IS NULL AND revoked_at IS NULL AND expires_at>?",
                         (portal_db.now(), inv["id"], portal_db.now())).rowcount
        if n != 1:
            raise Refused("This invitation can't be used. Ask Tieout for a new one.")
        if user["role"] == "pending":
            conn.execute("UPDATE users SET role='owner', client_id=?, approved_at=?, approved_by=?, email_verified_at=COALESCE(email_verified_at, ?), "
                         "session_version=session_version+1 WHERE id=? AND role='pending'",
                         (inv["client_id"], portal_db.now(), f"invitation from {inv['created_by']}", portal_db.now(), user["id"]))
    portal_db.seed_checklist(conn, inv["client_id"], inv["created_by"])


# ---------------------------------------------------------------- authenticator app (MFA)

def begin_mfa(conn, sealer, user: dict) -> str:
    """A new secret, kept encrypted and inactive until the first code proves the app has it. Returns the setup URI."""
    secret = pyotp.random_base32()
    conn.execute("UPDATE users SET mfa_pending_sealed=? WHERE id=?", (sealer.encrypt(secret.encode()).decode(), user["id"]))
    conn.commit()
    return pyotp.TOTP(secret).provisioning_uri(name=user["email"], issuer_name=MFA_ISSUER)


def pending_uri(sealer, user: dict) -> str | None:
    if not user.get("mfa_pending_sealed"):
        return None
    secret = _open(sealer, user["mfa_pending_sealed"])
    return pyotp.TOTP(secret).provisioning_uri(name=user["email"], issuer_name=MFA_ISSUER) if secret else None


def _open(sealer, sealed: str) -> str | None:
    try:
        return sealer.decrypt(sealed.encode()).decode()
    except InvalidToken:
        return None


def _step_for(secret: str, code: str) -> int | None:
    code = "".join((code or "").split())
    if not (code.isdigit() and len(code) == 6):
        return None
    totp, now_step = pyotp.TOTP(secret), int(time.time()) // 30
    for step in (now_step, now_step - 1, now_step + 1):        # one step either way for a slow clock
        if secrets.compare_digest(totp.at(step * 30), code):
            return step
    return None


def confirm_mfa(conn, sealer, user: dict, code: str) -> list[str] | None:
    """First correct code turns MFA on and ends other sessions. Returns recovery codes (shown once), or None."""
    secret = _open(sealer, user.get("mfa_pending_sealed") or "")
    step = _step_for(secret, code) if secret else None
    if step is None:
        return None
    conn.execute("UPDATE users SET mfa_secret_sealed=mfa_pending_sealed, mfa_pending_sealed=NULL, mfa_enabled_at=?, mfa_last_step=?, "
                 "session_version=session_version+1 WHERE id=?", (portal_db.now(), step, user["id"]))
    conn.commit()
    return new_recovery_codes(conn, user["id"])


def check_code(conn, sealer, user: dict, code: str) -> bool:
    """A current code, used once: the conditional UPDATE means a code seen on the wire can't be replayed."""
    secret = _open(sealer, user.get("mfa_secret_sealed") or "")
    step = _step_for(secret, code) if secret else None
    if step is None:
        return False
    n = conn.execute("UPDATE users SET mfa_last_step=? WHERE id=? AND COALESCE(mfa_last_step, 0) < ?", (step, user["id"], step)).rowcount
    conn.commit()
    return n == 1


def _code_hash(user_id: int, code: str) -> str:
    return hashlib.sha256(f"{user_id}:{code.replace('-', '').strip().lower()}".encode()).hexdigest()


def new_recovery_codes(conn, user_id: int) -> list[str]:
    """Replaces any earlier set. Only hashes are stored; codes are long and random, so a plain hash is enough."""
    codes = []
    conn.execute("DELETE FROM recovery_codes WHERE user_id=?", (user_id,))
    for _ in range(RECOVERY_CODES):
        raw = secrets.token_hex(8)
        codes.append(f"{raw[:4]}-{raw[4:8]}-{raw[8:12]}-{raw[12:]}")
        conn.execute("INSERT INTO recovery_codes (user_id, code_hash, created_at) VALUES (?,?,?)", (user_id, _code_hash(user_id, raw), portal_db.now()))
    conn.commit()
    return codes


def use_recovery_code(conn, user_id: int, code: str) -> bool:
    n = conn.execute("UPDATE recovery_codes SET used_at=? WHERE user_id=? AND code_hash=? AND used_at IS NULL",
                     (portal_db.now(), user_id, _code_hash(user_id, code or ""))).rowcount
    conn.commit()
    return n == 1


def recovery_codes_left(conn, user_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM recovery_codes WHERE user_id=? AND used_at IS NULL", (user_id,)).fetchone()[0]


def remove_mfa(conn, user_id: int, who: str, why: str):
    """Used by the account holder, by another staff member after checking identity, or by `flask reset-mfa`.
    Always logged, and it ends every session. There is no other way around MFA."""
    conn.execute("UPDATE users SET mfa_secret_sealed=NULL, mfa_pending_sealed=NULL, mfa_enabled_at=NULL, mfa_last_step=NULL, "
                 "session_version=session_version+1 WHERE id=?", (user_id,))
    conn.execute("DELETE FROM recovery_codes WHERE user_id=?", (user_id,))
    conn.commit()
    store.log(conn, who, "MFA removed", (portal_db.user_by_id(conn, user_id) or {}).get("client_id"), detail=f"user {user_id}: {why}"[:200])


# ---------------------------------------------------------------- what email an account action sends

def link(cfg, path: str, fallback_root: str) -> str:
    """Built from PUBLIC_BASE_URL on a server. A request's Host header is only a fallback on a laptop."""
    return (cfg.public_url or fallback_root).rstrip("/") + path


def mail_verify(conn, cfg, user: dict, url_for_token, root: str):
    raw, exp = issue_token(conn, user["id"], "verify_email")
    notify.send(conn, "verify_email", user["email"], "Confirm your email for Tieout",
                f"Hello,\n\nPlease confirm this email address for your Tieout account. The link works once, for "
                f"{TOKEN_HOURS['verify_email']} hours:\n\n{notify.ACTION_MARK}\n\n"
                "If you didn't create an account, ignore this message and nothing will happen.\n",
                action=link(cfg, url_for_token(raw), root), action_expires=exp, sealer=notify.box(cfg))


def mail_reset(conn, cfg, user: dict, url_for_token, root: str, kind: str = "reset_password"):
    raw, exp = issue_token(conn, user["id"], "reset_password")
    intro = ("Someone tried to create a Tieout account with this email, and one was already started. Choose a password "
             "with this link to take it over" if kind == "registration_collision"
             else "Use this link to choose a new Tieout password")
    notify.send(conn, kind, user["email"], "Your Tieout password",
                f"Hello,\n\n{intro}. It works once, for {TOKEN_HOURS['reset_password']} hour:\n\n{notify.ACTION_MARK}\n\n"
                "If this wasn't you, ignore this message. Your password stays as it is.\n",
                action=link(cfg, url_for_token(raw), root), action_expires=exp, sealer=notify.box(cfg))


def mail_existing_account(conn, cfg, user: dict, root: str):
    notify.send(conn, "registration_existing", user["email"], "You already have a Tieout account",
                "Hello,\n\nSomeone tried to create a Tieout account with this email, but you already have one, so nothing "
                f"changed. To sign in, or reset a forgotten password, go to {link(cfg, '/login', root)}\n\n"
                "If this wasn't you, you don't need to do anything.\n")


def mail_notice(conn, user: dict, subject: str, text: str, email: str | None = None):
    notify.send(conn, "security_notice", email or user["email"], subject,
                f"Hello,\n\n{text}\n\nIf this wasn't you, contact your Tieout contact right away.\n")
