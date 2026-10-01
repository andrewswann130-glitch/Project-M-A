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
    ADMIN_PASSWORD     password for /admin/inquiries. If unset, the admin page is switched off.
    SECURE_COOKIES     "true" to send session cookies over HTTPS only. On automatically in DEMO_MODE
                       (the hosted site is HTTPS); off locally so http://127.0.0.1 still works.
    DEMO_STAFF_PASSWORD, DEMO_OWNER_PASSWORD
                       passwords for the demo logins created in DEMO_MODE (see README). Defaults are
                       documented there; set your own on any server people outside the team can reach.
    DATABASE_URL       Postgres for website inquiries (Neon). If unset, inquiries go to
                       DATA_DIR/inquiries.db. Use Postgres anywhere the disk is wiped on
                       redeploy (Render free), or inquiries are lost.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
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
    )
