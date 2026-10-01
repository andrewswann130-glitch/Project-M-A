"""Email notifications. Nothing is actually emailed yet: every message goes to the `outbox`
table, which staff can read on a room's Client page.

To plug in a real provider later, write a class with `name` and `send(to, subject, body) -> str`
(return a provider message id, raise on failure), and return it from provider() when
MAIL_PROVIDER names it. Each message is still recorded in the outbox, with sent_at set once the
provider accepts it, so there's a single record of what was sent to whom.
"""
from __future__ import annotations

import os

from . import portal_db


class OutboxOnly:
    name = "outbox"

    def send(self, to: str, subject: str, body: str) -> str | None:
        return None                      # stays in the outbox; nobody is emailed


def provider():
    choice = os.environ.get("MAIL_PROVIDER", "outbox").strip().lower()
    if choice == "outbox":
        return OutboxOnly()
    raise RuntimeError(f"MAIL_PROVIDER={choice!r} is not set up yet; see tools/intake/notify.py")


def send(conn, kind: str, to: list[str] | str, subject: str, body: str, client_id: int | None = None):
    p = provider()
    for addr in ([to] if isinstance(to, str) else to):
        if not addr:
            continue
        cur = conn.execute("INSERT INTO outbox (client_id, to_email, subject, body, kind, created_at, provider) "
                           "VALUES (?,?,?,?,?,?,?)", (client_id, addr, subject, body, kind, portal_db.now(), p.name))
        if p.send(addr, subject, body) is not None:
            conn.execute("UPDATE outbox SET sent_at=? WHERE id=?", (portal_db.now(), cur.lastrowid))
    conn.commit()


def outbox(conn, client_id: int | None = None, limit: int = 50) -> list[dict]:
    q, args = "SELECT * FROM outbox", ()
    if client_id is not None:
        q, args = q + " WHERE client_id=?", (client_id,)
    return [dict(r) for r in conn.execute(q + " ORDER BY id DESC LIMIT ?", (*args, limit))]


# ---------------------------------------------------------------- the three messages we send

def new_upload(conn, room: dict, owner_name: str, names: list[str]):
    send(conn, "new_upload", portal_db.staff_emails(conn),
         f"[Tieout] {room['name']}: {len(names)} new file(s) from {owner_name}",
         f"{owner_name} uploaded:\n" + "\n".join(f"  - {n}" for n in names) + "\n\nOpen the room's Client page to review.",
         room["id"])


def new_request(conn, room: dict, text: str):
    owners = [o["email"] for o in portal_db.owners(conn, room["id"]) if o["active"]]
    send(conn, "new_request", owners, "Tieout has a question for you",
         f"Hello,\n\nWe have a new question about {room['name']}:\n\n  {text}\n\n"
         "Please sign in to your Tieout portal to answer it.\n\nThank you,\nThe Tieout team", room["id"])


def released(conn, room: dict, title: str):
    owners = [o["email"] for o in portal_db.owners(conn, room["id"]) if o["active"]]
    send(conn, "released", owners, f"Your {title} is ready",
         f"Hello,\n\nYour {title} for {room['name']} is ready to read in your Tieout portal, under Reports.\n\n"
         "Thank you,\nThe Tieout team", room["id"])
