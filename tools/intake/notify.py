"""Email: one durable queue (the `outbox` table), and transports that deliver from it.

Web requests only ever enqueue. A separate worker delivers (start_worker, or `flask send-mail`), so a
response never takes longer because an email was sent: forgot-password can't reveal which addresses exist
through timing, and a slow mail server can't stall the site.

States, in the words staff see:
    not_sent   recorded only: this deployment has no mail provider. Never sent later, even if one is added.
    queued     waiting for the worker, including between retries.
    sending    claimed by the worker. Only one worker can claim a row, so a message can't go out twice in parallel.
    accepted   the mail provider took it. That is NOT delivery.
    delivered  the provider reported delivery (mark_event). Plain SMTP never reports this, so don't expect it there.
    failed     gave up after MAX_ATTEMPTS, or the provider refused it outright.

What email may contain: no figures, no file names, no message text, no question text. It says that something
is waiting and points at the sign-in page. An action link (verify, reset, invite) isn't stored in the body:
the body keeps a placeholder, and the link waits encrypted in action_sealed and is erased once accepted.
Staff reading the outbox can't lift a live link from it.
"""
from __future__ import annotations

import base64
import hashlib
import re
import smtplib
import sqlite3
import ssl
import threading
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from . import portal_db

ACTION_MARK = "[[ACTION_LINK]]"
HIDDEN_LINK = "[secure link, hidden]"
MAX_ATTEMPTS = 5
BACKOFF_MINUTES = (1, 5, 30, 120)      # then failed
STUCK_MINUTES = 10                     # a row left in `sending` by a crash
BATCH = 20
STATUS_WORDS = {"not_sent": "Not sent: no mail provider here", "queued": "Queued", "sending": "Sending",
                "accepted": "Accepted by the mail provider", "delivered": "Delivered", "failed": "Failed"}


class Permanent(Exception):
    """The provider refused this message for good; retrying won't help."""


# ---------------------------------------------------------------- sealing links and secrets

def box(cfg) -> Fernet:
    """Encrypts what must be readable later but useless in a stolen database or backup."""
    key = cfg.secrets_key or cfg.secret_key
    key = key if isinstance(key, bytes) else key.encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"tieout-account-secrets|" + key).digest()))


# ---------------------------------------------------------------- transports

class OutboxOnly:
    """Records the message and sends nothing."""
    name = "outbox"
    delivers = False

    def send(self, msg: EmailMessage) -> str | None:
        return None


class Capture:
    """Local rehearsal: each message becomes a .eml file. Refused on a server (config.deployment_problems),
    because the files contain live links."""
    name = "capture"
    delivers = True

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def send(self, msg: EmailMessage) -> str | None:
        self.folder.mkdir(parents=True, exist_ok=True)
        ref = uuid.uuid4().hex
        (self.folder / f"{ref}.eml").write_bytes(bytes(msg))
        return ref


class Smtp:
    """Any SMTP provider. Encrypted connection only, with the certificate checked. See docs/runbook-real-client.md."""
    name = "smtp"
    delivers = True
    TIMEOUT = 20

    def __init__(self, cfg):
        self.cfg = cfg

    def send(self, msg: EmailMessage) -> str | None:
        c = self.cfg
        context = ssl.create_default_context()
        try:
            if c.smtp_security == "ssl":
                server = smtplib.SMTP_SSL(c.smtp_host, c.smtp_port, timeout=self.TIMEOUT, context=context)
            else:
                server = smtplib.SMTP(c.smtp_host, c.smtp_port, timeout=self.TIMEOUT)
                server.starttls(context=context)
            with server:
                if c.smtp_username:
                    server.login(c.smtp_username, c.smtp_password or "")
                server.send_message(msg)
        except smtplib.SMTPRecipientsRefused as exc:
            raise Permanent("recipient refused") from exc
        except smtplib.SMTPResponseException as exc:
            if 500 <= exc.smtp_code < 600:
                raise Permanent(f"refused with code {exc.smtp_code}") from exc
            raise
        return msg["Message-ID"]


def transport(cfg):
    choice = (cfg.mail_provider or "outbox").strip().lower()
    if choice == "outbox":
        return OutboxOnly()
    if choice == "capture":
        return Capture(Path(cfg.data_dir) / "mail_capture")
    if choice == "smtp":
        return Smtp(cfg)
    raise RuntimeError(f"MAIL_PROVIDER={choice!r} isn't a provider; use outbox, capture or smtp.")


def _provider_name() -> str:
    return _configured_provider["name"]


_configured_provider = {"name": "outbox"}


def configure(cfg):
    """The provider that new messages are recorded against. Called once at startup."""
    _configured_provider["name"] = transport(cfg).name


# ---------------------------------------------------------------- the queue

def _utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.isoformat(timespec="seconds")


def send(conn, kind: str, to: list[str] | str, subject: str, body: str, client_id: int | None = None, *,
         action: str | None = None, action_expires: str | None = None, sealer: Fernet | None = None,
         dedupe: str | None = None) -> list[int]:
    """Queue one message per address. Commits. A `dedupe` key already used for an address adds nothing.
    `action` is a secret link: the body must contain ACTION_MARK, and it needs a sealer."""
    if action and (not sealer or ACTION_MARK not in body):
        raise ValueError("an action link needs a sealer and a place in the body")
    if not action and ACTION_MARK in body:
        raise ValueError("this body expects an action link")
    name = _provider_name()
    status = "not_sent" if name == "outbox" else "queued"
    ids = []
    for addr in ([to] if isinstance(to, str) else to):
        if not addr or re.search(r"[\r\n]", addr):
            continue
        sealed = sealer.encrypt(action.encode()).decode() if action else None
        key = f"{dedupe}|{addr.lower()}" if dedupe else None
        cur = conn.execute("INSERT OR IGNORE INTO outbox (client_id, to_email, subject, body, kind, created_at, provider, status, "
                           "next_attempt_at, dedupe_key, action_sealed, action_expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (client_id, addr, subject, body, kind, portal_db.now(), name, status, portal_db.now(), key,
                            sealed if status == "queued" else None, action_expires))
        if cur.rowcount:
            ids.append(cur.lastrowid)
    conn.commit()
    return ids


def _message(row: dict, link: str | None, cfg) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = cfg.mail_from or "Tieout <noreply@tieout.example>"
    msg["To"] = row["to_email"]
    msg["Subject"] = row["subject"]
    # Stable per row: if a crash forces a resend, a receiving server can recognize the duplicate.
    msg["Message-ID"] = f"<tieout-{row['id']}-{hashlib.sha256(str(row['created_at']).encode()).hexdigest()[:16]}@tieout.invalid>"
    msg.set_content(row["body"].replace(ACTION_MARK, link or ""))
    return msg


def _claim(conn, row_id: int) -> bool:
    n = conn.execute("UPDATE outbox SET status='sending', claimed_at=?, attempts=attempts+1 WHERE id=? AND status='queued'",
                     (portal_db.now(), row_id)).rowcount
    conn.commit()
    return n == 1


def _settle_failure(conn, row: dict, why: str, permanent: bool):
    attempts = row["attempts"] + 1              # row was read before the claim counted this attempt
    if permanent or attempts >= MAX_ATTEMPTS:
        conn.execute("UPDATE outbox SET status='failed', failed_at=?, last_error=?, action_sealed=NULL WHERE id=?",
                     (portal_db.now(), why[:200], row["id"]))
    else:
        wait = BACKOFF_MINUTES[min(attempts - 1, len(BACKOFF_MINUTES) - 1)]
        conn.execute("UPDATE outbox SET status='queued', last_error=?, next_attempt_at=? WHERE id=?",
                     (why[:200], _iso(_utc() + timedelta(minutes=wait)), row["id"]))
    conn.commit()


def _public_error(exc: BaseException) -> str:
    """Enough to act on, and nothing that could carry an address, a link or a credential."""
    code = getattr(exc, "smtp_code", None)
    return type(exc).__name__ + (f" {code}" if code else "")


def deliver_due(conn, cfg, carrier=None, limit: int = BATCH) -> dict:
    """Send what is due. Safe to run from several places: each row is claimed atomically first."""
    carrier = carrier or transport(cfg)
    done = {"accepted": 0, "retry": 0, "failed": 0}
    if not carrier.delivers:
        return done
    cutoff = _iso(_utc() - timedelta(minutes=STUCK_MINUTES))
    if conn.execute("SELECT 1 FROM outbox WHERE status='sending' AND claimed_at < ? LIMIT 1", (cutoff,)).fetchone():
        conn.execute("UPDATE outbox SET status='queued', next_attempt_at=? WHERE status='sending' AND claimed_at < ?",
                     (portal_db.now(), cutoff))
        conn.commit()
    due = conn.execute("SELECT * FROM outbox WHERE status='queued' AND next_attempt_at <= ? ORDER BY id LIMIT ?",
                       (portal_db.now(), limit)).fetchall()
    sealer = box(cfg)
    for r in due:
        row = dict(r)
        if not _claim(conn, row["id"]):
            continue
        link = None
        try:
            if row["action_expires_at"] and row["action_expires_at"] < portal_db.now():
                raise Permanent("the link expired before it could be sent")
            if row["action_sealed"]:
                link = sealer.decrypt(row["action_sealed"].encode()).decode()
            elif ACTION_MARK in row["body"]:
                raise Permanent("the link can't be recovered; issue a new one")
            ref = carrier.send(_message(row, link, cfg))
        except InvalidToken:
            _settle_failure(conn, row, "the link can't be decrypted; ACCOUNT_SECRETS_KEY changed", True)
            done["failed"] += 1
        except Permanent as exc:
            _settle_failure(conn, row, str(exc), True)
            done["failed"] += 1
        except Exception as exc:  # noqa: BLE001  a mail failure must never take the worker down
            _settle_failure(conn, row, _public_error(exc), False)
            done["failed" if row["attempts"] + 1 >= MAX_ATTEMPTS else "retry"] += 1
        else:
            t = portal_db.now()
            conn.execute("UPDATE outbox SET status='accepted', accepted_at=?, sent_at=?, provider_ref=?, last_error=NULL, "
                         "action_sealed=NULL WHERE id=?", (t, t, ref, row["id"]))
            conn.commit()
            done["accepted"] += 1
    return done


def mark_event(conn, row_id: int, event: str, detail: str | None = None) -> bool:
    """A provider's report about a message it accepted: delivered or failed (bounced). Never inferred."""
    if event not in ("delivered", "failed"):
        raise ValueError("event must be delivered or failed")
    col = "delivered_at" if event == "delivered" else "failed_at"
    n = conn.execute(f"UPDATE outbox SET status=?, {col}=?, last_error=? WHERE id=? AND status='accepted'",
                     (event, portal_db.now(), (detail or None) and detail[:200], row_id)).rowcount
    conn.commit()
    return n == 1


def retry(conn, row_id: int) -> str | None:
    """Staff retry of a failed message. Returns why it can't be retried, or None."""
    r = conn.execute("SELECT * FROM outbox WHERE id=?", (row_id,)).fetchone()
    if not r or r["status"] != "failed":
        return "Only a failed message can be retried."
    if ACTION_MARK in r["body"]:
        return "This message carried a secure link, which isn't kept. Issue a new invitation or reset instead."
    conn.execute("UPDATE outbox SET status='queued', attempts=0, failed_at=NULL, next_attempt_at=? WHERE id=?", (portal_db.now(), row_id))
    conn.commit()
    return None


def start_worker(db_path, cfg, every: int = 20) -> threading.Thread | None:
    """A daemon thread with its own database connection. Only where mail actually goes out."""
    if not transport(cfg).delivers:
        return None

    stop = threading.Event()

    def loop():
        from . import store
        conn = sqlite3.connect(db_path, timeout=store.BUSY_TIMEOUT)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA journal_mode={store.JOURNAL_MODE}")     # the same mode as the site's connection (store.connect)
        while not stop.is_set():
            try:
                deliver_due(conn, cfg)
            except sqlite3.Error:
                conn.rollback()
            stop.wait(every)
        conn.close()
    t = threading.Thread(target=loop, name="tieout-mail", daemon=True)
    t.stop = stop
    t.start()
    return t


def outbox(conn, client_id: int | None = None, limit: int = 50) -> list[dict]:
    """For staff screens. Never includes a link, sealed or otherwise."""
    q, args = "SELECT * FROM outbox", ()
    if client_id is not None:
        q, args = q + " WHERE client_id=?", (client_id,)
    return [_public_row(dict(r)) for r in conn.execute(q + " ORDER BY id DESC LIMIT ?", (*args, limit))]


def failed(conn, limit: int = 50) -> list[dict]:
    return [_public_row(dict(r)) for r in conn.execute("SELECT * FROM outbox WHERE status='failed' ORDER BY id DESC LIMIT ?", (limit,))]


def _public_row(row: dict) -> dict:
    row.pop("action_sealed", None)
    row["body"] = row["body"].replace(ACTION_MARK, HIDDEN_LINK)
    row["status_words"] = STATUS_WORDS.get(row["status"], row["status"])
    return row


# ---------------------------------------------------------------- the messages

def _wants(conn, addresses: list[str], pref: str) -> list[str]:
    out = []
    for addr in addresses:
        u = portal_db.user_by_email(conn, addr)
        if not u or u["active"] and u[pref]:
            out.append(addr)
    return out


def new_upload(conn, room: dict, owner_name: str, names: list[str], dedupe: str | None = None):
    n = len(names)
    send(conn, "new_upload", _wants(conn, portal_db.staff_emails(conn), "notify_staff"), "[Tieout] New files in a client room",
         f"{n} new file{'' if n == 1 else 's'} arrived in a client room. Sign in and open the staff hub to review.\n", room["id"], dedupe=dedupe)


def new_answer(conn, room: dict, dedupe: str | None = None):
    send(conn, "new_answer", _wants(conn, portal_db.staff_emails(conn), "notify_staff"), "[Tieout] A client answered a question",
         "A client replied to a question. Sign in and open the staff hub to read it.\n", room["id"], dedupe=dedupe)


def new_registration(conn, dedupe: str | None = None):
    send(conn, "new_registration", _wants(conn, portal_db.staff_emails(conn), "notify_staff"), "[Tieout] An account is waiting for approval",
         "Someone confirmed their email and is waiting for access. Sign in and open the staff hub to decide.\n", dedupe=dedupe)


def new_request(conn, room: dict, text: str | None = None, dedupe: str | None = None):
    """`text` isn't sent: the question itself stays behind sign-in."""
    owners = [o["email"] for o in portal_db.owners(conn, room["id"]) if o["active"]]
    send(conn, "new_request", _wants(conn, owners, "notify_questions"), "Tieout has a question for you",
         "Hello,\n\nWe have a new question for you. Please sign in to your Tieout portal to read and answer it.\n\n"
         "Thank you,\nThe Tieout team\n", room["id"], dedupe=dedupe)


def released(conn, room: dict, title: str | None = None, dedupe: str | None = None):
    owners = [o["email"] for o in portal_db.owners(conn, room["id"]) if o["active"]]
    send(conn, "released", _wants(conn, owners, "notify_reports"), "Something new is ready in your Tieout portal",
         "Hello,\n\nA report is ready for you. Please sign in to your Tieout portal and open Reports to read it.\n\n"
         "Thank you,\nThe Tieout team\n", room["id"], dedupe=dedupe)
