"""Where someone is in getting started. Every step is read from a canonical record; nothing here is ticked by hand,
and nothing here can be completed from this page. An NDA is done when the owner e-signs it at /portal/agreement
(recorded with the text version and hash) or staff record one signed elsewhere.
"""
from __future__ import annotations

from . import portal_db, store


def _step(key: str, label: str, done: bool, detail: str, href: str | None = None, waiting_on: str = "you") -> dict:
    return {"key": key, "label": label, "done": done, "detail": detail, "href": href, "waiting_on": waiting_on, "now": False}


def steps(conn, user: dict) -> list[dict]:
    """In order. The first step not done is marked `now`. `href` values are endpoint names."""
    verified = bool(user.get("email_verified_at"))
    room = store.client(conn, user["client_id"]) if user.get("client_id") else None
    out = [_step("email", "Confirm your email", verified, "Done." if verified else "Use the link we sent you."),
           _step("access", "Tieout approves your access", bool(room),
                 "Done." if room else "A member of the team looks at each request and sets up your private workspace.", waiting_on="Tieout")]
    if room:
        cid = room["id"]
        e = store.engagement(conn, cid)
        signed = bool(room["is_synthetic"] or e.get("nda_signed_on"))
        answered = {r["field"] for r in conn.execute("SELECT field FROM questionnaire WHERE client_id=? AND COALESCE(value,'')<>''", (cid,))}
        fields = [f[0] for f in portal_db.QUESTIONNAIRE_FIELDS]
        items = portal_db.checklist(conn, cid)
        in_hand = sum(i["status"] in ("uploaded", "received", "accepted") for i in items)
        waiting = sum(r["status"] in ("sent", "open") for r in portal_db.sent_requests(conn, cid))
        out += [
            _step("agreements", "Confidentiality agreement", signed,
                  "Practice room: none needed." if room["is_synthetic"] else
                  ("Signed." if signed else "Read it and sign by typing your name. Uploads open as soon as it's signed."),
                  None if signed else "portal_agreement"),
            _step("questionnaire", "Tell us about the business", all(k in answered for k in fields),
                  f"{sum(k in answered for k in fields)} of {len(fields)} answered.", "portal_about"),
            _step("documents", "Send your documents", bool(items) and in_hand == len(items),
                  f"{in_hand} of {len(items)} sent.", "portal_documents"),
            _step("questions", "Answer our questions", waiting == 0,
                  "Nothing waiting." if not waiting else f"{waiting} waiting for your answer.", "portal_questions"),
        ]
    else:
        out += [_step(k, label, False, "Opens once you have access.", waiting_on="Tieout") for k, label in
                (("agreements", "Confidentiality agreement"), ("questionnaire", "Tell us about the business"),
                 ("documents", "Send your documents"), ("questions", "Answer our questions"))]
    for s in out:
        if not s["done"]:
            s["now"] = True
            break
    return out


def stage(conn, client_id: int) -> str:
    """The owner's plain-language stage, from releases and the checklist."""
    if portal_db.releases(conn, client_id, active_only=True):
        return "Your report is ready"
    items = portal_db.checklist(conn, client_id)
    if items and all(i["status"] in ("uploaded", "received", "accepted") for i in items):
        return "We're checking your records"
    if any(i["status"] != "requested" for i in items):
        return "Sending your documents"
    return "Getting set up"
