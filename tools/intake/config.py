"""Settings for the Tieout site, all from environment variables (or the repo's .env locally).

    SECRET_KEY         signs the session cookie. Render generates one. Locally optional
                       (FLASK_SECRET_KEY is still accepted); without it a random key is made
                       at each start.
    DEMO_MODE          "true" on the public site: practice (SYNTHETIC) rooms only, uploads off,
                       and the Hollins Creek room is built at startup. Off by default, so
                       start_intake_site.bat behaves exactly as before.
    DEMO_ALLOW_UPLOADS "true" to let demo visitors upload into SYNTHETIC rooms. Off by default:
                       on a public site with no logins, anyone could drop a real owner's file
                       into a room just by calling it SYNTHETIC.
    DATA_DIR           folder for the SQLite files (intake.db, inquiries.db). Default: intake/.
    PORT               port to listen on. Render sets it; locally 5050.
    ADMIN_PASSWORD     password for /admin/inquiries on the demo. If unset, the admin page is switched off.
                       A real-client or staging server refuses it: named staff accounts only.
    SECURE_COOKIES     "true" to send session cookies over HTTPS only. On automatically in DEMO_MODE
                       (the hosted site is HTTPS); off locally so http://127.0.0.1 still works.
    DEMO_STAFF_PASSWORD, DEMO_OWNER_PASSWORD
                       passwords for the demo logins created in DEMO_MODE (see README). Defaults are
                       documented there; set your own on any server people outside the team can reach.
    DATABASE_URL       Postgres for website inquiries (Neon). If unset, inquiries go to
                       DATA_DIR/inquiries.db. Use Postgres anywhere the disk is wiped on
                       redeploy (Render free), or inquiries are lost.
    TIEOUT_DEPLOYMENT  "real-client" (render-real-client.yaml) or "staging" (render-staging.yaml). There, and on
                       any non-demo Render service, the app won't start unless deployment_problems() is empty.
    ACCOUNTS_ENABLED   "true" to open registration, invitations and real uploads. Turning off DEMO_MODE doesn't do
                       it, and neither does this on its own: see opening_problems().
    PUBLIC_BASE_URL    the site's own https address. Links in email are built from this, never from a request's
                       Host header, which a visitor controls.
    ACCOUNT_SECRETS_KEY  encrypts authenticator secrets and links waiting in the mail queue. Separate from
                       SECRET_KEY, so that one leaked setting doesn't expose both.
    MAIL_PROVIDER      outbox (records only, sends nothing) | capture (files, local only) | smtp. SMTP_HOST, SMTP_PORT,
                       SMTP_USERNAME, SMTP_PASSWORD, SMTP_SECURITY (starttls | ssl), MAIL_FROM: docs/runbook-real-client.md.
    BACKUP_S3_BUCKET, BACKUP_S3_ENDPOINT, BACKUP_S3_REGION, BACKUP_S3_ACCESS_KEY, BACKUP_S3_SECRET_KEY, BACKUP_ENCRYPTION_KEY, BACKUP_KEEP
                       automatic encrypted off-site backups (offsite.py). A real-client server stays closed without them.
    TRUSTED_PROXY_HOPS how many proxies in front of the app add to X-Forwarded-For. 0 ignores that header.
"""
from __future__ import annotations

import os
import tempfile
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import ai_assist

REPO = Path(__file__).resolve().parents[2]


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    secret_key: str | bytes
    demo_mode: bool
    demo_allow_uploads: bool
    data_dir: Path
    port: int
    admin_password: str | None
    database_url: str | None
    secure_cookies: bool = False
    demo_staff_password: str = "tieout-demo-staff"
    demo_owner_password: str = "hollins-demo-owner"
    deployment: str = "local"             # local | demo | staging | real-client
    accounts_enabled: bool = False
    public_url: str | None = None
    secrets_key: str | None = None
    mail_provider: str = "outbox"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_security: str = "starttls"
    mail_from: str | None = None
    trusted_proxy_hops: int = 0
    session_idle_minutes: int = 120
    session_max_hours: int = 24
    backup_bucket: str | None = None
    backup_endpoint: str | None = None
    backup_region: str | None = None
    backup_access_key: str | None = None
    backup_secret_key: str | None = None
    backup_key: str | None = None
    backup_keep: int = 30
    routine_provider: str | None = None
    routine_real_uploads_enabled: bool = False


TEMP_ROOTS = ("/tmp", "/var/tmp", "/dev/shm")


STORAGE_MARKER = ".tieout-storage"
RESTORE_PROOF = ".restore-proof.json"
RESTORE_PROOF_MAX_DAYS = 90
SERVER_DEPLOYMENTS = ("staging", "real-client")


def must_be_strict(cfg: Settings) -> bool:
    """A non-demo server. Local use (the site on your laptop, create-staff) stays unchecked."""
    return not cfg.demo_mode and (cfg.deployment in SERVER_DEPLOYMENTS or os.environ.get("TIEOUT_DEPLOYMENT") in SERVER_DEPLOYMENTS
                                  or bool(os.environ.get("RENDER")))


def synthetic_only(cfg: Settings) -> bool:
    """The demo and staging hold made-up companies and nothing else."""
    return cfg.demo_mode or cfg.deployment == "staging"


def _system_temp() -> str:
    return tempfile.gettempdir().replace("\\", "/")


def deployment_problems(cfg: Settings, temp_roots: tuple[str, ...] | None = None) -> list[str]:
    """What would make a real-client deployment unsafe, each in words that say what to set."""
    out = []
    if cfg.demo_mode:
        out.append("DEMO_MODE is on; a real-client deployment must turn it off.")
    if isinstance(cfg.secret_key, bytes) or len(cfg.secret_key) < 32:
        out.append("SECRET_KEY must be set to at least 32 characters, or every restart signs everyone out.")
    data = str(cfg.data_dir).replace("\\", "/")
    roots = temp_roots if temp_roots is not None else (*TEMP_ROOTS, _system_temp())
    if not (data.startswith("/") or (len(data) > 2 and data[1] == ":")):
        out.append(f"DATA_DIR must be an absolute path on a persistent disk, not {data!r}.")
    elif any(data == r or data.startswith(r.rstrip("/") + "/") for r in (*roots, *TEMP_ROOTS)):
        out.append(f"DATA_DIR is temporary ({data}); records there are lost on restart. Point it at a persistent disk.")
    else:
        try:
            Path(cfg.data_dir).mkdir(parents=True, exist_ok=True)
            probe = Path(cfg.data_dir) / ".write-check"
            probe.write_text("ok")
            probe.unlink()
        except OSError as exc:
            out.append(f"DATA_DIR isn't writable ({exc}).")
    if not cfg.secure_cookies:
        out.append("SECURE_COOKIES must be true: session cookies go over HTTPS only.")
    if cfg.admin_password:
        out.append("ADMIN_PASSWORD must be unset: on this server inquiries are read through named staff accounts with MFA.")
    if cfg.demo_allow_uploads:
        out.append("DEMO_ALLOW_UPLOADS must be off.")
    if not (cfg.public_url or "").startswith("https://"):
        out.append("PUBLIC_BASE_URL must be this site's https address; links in email are built from it.")
    if not cfg.secrets_key or len(cfg.secrets_key) < 32 or cfg.secrets_key == cfg.secret_key:
        out.append("ACCOUNT_SECRETS_KEY must be set to at least 32 characters and differ from SECRET_KEY.")
    if cfg.mail_provider == "capture":
        out.append("MAIL_PROVIDER=capture writes secure links to disk and is for a laptop only.")
    if cfg.trusted_proxy_hops < 1:
        out.append("TRUSTED_PROXY_HOPS must be set for the proxies in front of this server, or every visitor shares one rate limit.")
    return out


def opening_problems(cfg: Settings) -> list[str]:
    """What keeps accounts, invitations and real uploads closed on a server that has started. Separate from
    deployment_problems() because these can only be fixed from a shell on the running server."""
    if cfg.demo_mode:
        return ["This is the public demo. It holds a made-up company and takes no real accounts."]
    out = []
    if not cfg.accounts_enabled:
        out.append("ACCOUNTS_ENABLED isn't on.")
    if cfg.deployment == "local":
        if cfg.mail_provider != "capture":
            out.append("On a laptop, accounts need MAIL_PROVIDER=capture.")
        return out
    out += deployment_problems(cfg)
    if cfg.mail_provider != "smtp" or not cfg.smtp_host or not cfg.mail_from:
        out.append("MAIL_PROVIDER=smtp with SMTP_HOST and MAIL_FROM is needed: without email, nobody can verify an address.")
    if not os.environ.get("TIEOUT_CONTACT_EMAIL"):
        out.append("TIEOUT_CONTACT_EMAIL must be a confirmed, monitored address; clients are told to use it for help.")
    if cfg.mail_provider == "smtp" and cfg.smtp_security not in ("starttls", "ssl"):
        out.append("SMTP_SECURITY must be starttls or ssl.")
    if not storage_marker_ok(cfg):
        out.append(f"This storage hasn't been confirmed as persistent: run `python -m intake.backup init-storage --deployment {cfg.deployment}` "
                   "after checking the disk. If this appears later, the disk isn't attached.")
    if cfg.deployment == "real-client":
        if not restore_proof_ok(cfg):
            out.append(f"No restore has been proved in the last {RESTORE_PROOF_MAX_DAYS} days: run `python -m intake.offsite prove-restore`.")
        out += _offsite_problems(cfg)
    return out


def _offsite_problems(cfg: Settings) -> list[str]:
    from . import offsite
    if not (cfg.backup_bucket and cfg.backup_access_key and cfg.backup_secret_key):
        return ["Off-site backups aren't set up: BACKUP_S3_BUCKET, BACKUP_S3_ACCESS_KEY and BACKUP_S3_SECRET_KEY are needed."]
    if not cfg.backup_key or len(cfg.backup_key) < 32 or cfg.backup_key in (cfg.secret_key, cfg.secrets_key):
        return ["BACKUP_ENCRYPTION_KEY must be at least 32 characters and differ from the other keys."]
    if not offsite.recent(cfg.data_dir):
        return [f"No off-site backup has succeeded in the last {offsite.MAX_AGE_HOURS} hours. The staff hub shows the latest result."]
    return []


def accounts_open(cfg: Settings) -> bool:
    return not opening_problems(cfg)


def real_uploads_open(cfg: Settings) -> bool:
    """May this server take a real business's file? A laptop stays as it was. A server only after opening."""
    if cfg.demo_mode or cfg.deployment == "staging":
        return False
    if not must_be_strict(cfg):
        return True
    return accounts_open(cfg)


def routine_disclosure_provider(cfg: Settings) -> str | None:
    """Provider name shown in agreement/privacy text when routine-model use is approved."""
    if not cfg.routine_real_uploads_enabled:
        return None
    return (cfg.routine_provider or "").strip() or None


def _routine_destination_configured() -> bool:
    """Whether a routine-model destination is configured in this environment."""
    ai_assist._load_env()
    return bool((os.environ.get("OPENWEIGHT_BASE_URL") or "").strip()
                and (os.environ.get("OPENWEIGHT_API_KEY") or "").strip()
                and (os.environ.get("OPENWEIGHT_MODEL") or "").strip())


def routine_real_uploads_allowed(cfg: Settings) -> bool:
    """May real-room owner uploads send redacted text to the routine model?"""
    return bool(routine_disclosure_provider(cfg) and _routine_destination_configured())


def storage_marker_ok(cfg: Settings) -> bool:
    try:
        marker = json.loads((Path(cfg.data_dir) / STORAGE_MARKER).read_text(encoding="utf-8"))
        return isinstance(marker, dict) and marker.get("deployment") == cfg.deployment
    except (OSError, ValueError, KeyError):
        return False


def _recent_timestamp(value, max_age: timedelta, now: datetime | None = None) -> bool:
    """Only an aware timestamp in the elapsed evidence window is valid."""
    if not isinstance(value, str):
        return False
    try:
        at = datetime.fromisoformat(value)
        now = now or datetime.now(timezone.utc)
        return at.tzinfo is not None and now - max_age < at <= now
    except (TypeError, ValueError):
        return False


def restore_proof_ok(cfg: Settings) -> bool:
    try:
        proof = json.loads((Path(cfg.data_dir) / RESTORE_PROOF).read_text(encoding="utf-8"))
        return (isinstance(proof, dict) and proof.get("ok") is True
                and _recent_timestamp(proof.get("at"), timedelta(days=RESTORE_PROOF_MAX_DAYS)))
    except (OSError, ValueError, KeyError):
        return False


def load() -> Settings:
    ai_assist._load_env()   # .env -> os.environ; real environment variables win
    data_dir = Path(os.environ.get("DATA_DIR") or REPO / "intake")
    return Settings(
        secret_key=os.environ.get("SECRET_KEY") or os.environ.get("FLASK_SECRET_KEY") or os.urandom(24),
        demo_mode=_flag("DEMO_MODE"),
        demo_allow_uploads=_flag("DEMO_ALLOW_UPLOADS"),
        data_dir=data_dir,
        port=int(os.environ.get("PORT") or 5050),
        admin_password=os.environ.get("ADMIN_PASSWORD") or None,
        database_url=os.environ.get("DATABASE_URL") or None,
        secure_cookies=_flag("SECURE_COOKIES") or _flag("DEMO_MODE"),
        demo_staff_password=os.environ.get("DEMO_STAFF_PASSWORD") or "tieout-demo-staff",
        demo_owner_password=os.environ.get("DEMO_OWNER_PASSWORD") or "hollins-demo-owner",
        deployment="demo" if _flag("DEMO_MODE") else (os.environ.get("TIEOUT_DEPLOYMENT") or "local").strip().lower(),
        accounts_enabled=_flag("ACCOUNTS_ENABLED"),
        public_url=(os.environ.get("PUBLIC_BASE_URL") or "").rstrip("/") or None,
        secrets_key=os.environ.get("ACCOUNT_SECRETS_KEY") or None,
        mail_provider=(os.environ.get("MAIL_PROVIDER") or "outbox").strip().lower(),
        smtp_host=os.environ.get("SMTP_HOST") or None,
        smtp_port=int(os.environ.get("SMTP_PORT") or 587),
        smtp_username=os.environ.get("SMTP_USERNAME") or None,
        smtp_password=os.environ.get("SMTP_PASSWORD") or None,
        smtp_security=(os.environ.get("SMTP_SECURITY") or "starttls").strip().lower(),
        mail_from=os.environ.get("MAIL_FROM") or None,
        trusted_proxy_hops=int(os.environ.get("TRUSTED_PROXY_HOPS") or 0),
        backup_bucket=os.environ.get("BACKUP_S3_BUCKET") or None,
        backup_endpoint=os.environ.get("BACKUP_S3_ENDPOINT") or None,
        backup_region=os.environ.get("BACKUP_S3_REGION") or None,
        backup_access_key=os.environ.get("BACKUP_S3_ACCESS_KEY") or None,
        backup_secret_key=os.environ.get("BACKUP_S3_SECRET_KEY") or None,
        backup_key=os.environ.get("BACKUP_ENCRYPTION_KEY") or None,
        backup_keep=int(os.environ.get("BACKUP_KEEP") or 30),
        routine_provider=(os.environ.get("ROUTINE_MODEL_PROVIDER") or "").strip() or None,
        routine_real_uploads_enabled=_flag("ROUTINE_MODEL_REAL_UPLOADS_ENABLED"),
    )
