"""Demo mode: build the SYNTHETIC Hollins Creek room so the public site is never empty.

Render's free plan wipes the disk on every deploy, restart and spin-down, so this runs at every
startup and only does work when the room isn't there yet. It builds the room exactly the way
tools/tests/test_intake.py does (files in answer-key order, profile filled in, the two add-backs
the answer key backs accepted), so the numbers the public sees are the numbers the tests check.
"""
from __future__ import annotations

import json
from datetime import date

from . import analysis, pipeline, store
from .config import REPO

PRACTICE = REPO / "practice" / "SYNTHETIC_Hollins_Creek_Lawn"
KEY_FILE = REPO / "practice" / "SYNTHETIC_Hollins_Creek_Lawn_answer_key.json"
ROOM_NAME = "SYNTHETIC Hollins Creek Lawn"
SEEDED_BY = "Tieout demo"
ACCEPT = ("Owner's salary", "Owner auto")


def as_of() -> date:
    """The date the practice company's answer key is written for. Demo rooms default to it so
    the checklist doesn't drift as real months pass."""
    return date.fromisoformat(json.loads(KEY_FILE.read_text(encoding="utf-8"))["as_of"])


def seed(conn) -> int:
    """Create the Hollins Creek room if it isn't there. Returns its client id."""
    for c in store.clients(conn):
        if c["name"] == ROOM_NAME and c["n_docs"]:
            return c["id"]
    key = json.loads(KEY_FILE.read_text(encoding="utf-8"))
    cid = store.add_client(conn, ROOM_NAME, SEEDED_BY)
    for name in key["files"]:
        pipeline.process(conn, cid, name, (PRACTICE / name).read_bytes(), SEEDED_BY, use_ai=False)
    store.save_profile(conn, cid, SEEDED_BY, industry="landscaping", founded="2004",
                       reason="Owner is retiring.", region="Virginia")
    a = analysis.run(conn, cid, as_of())
    for x in a["adjustments"]:
        if x["year"] == a["latest"] and x["label"] in ACCEPT:
            store.decide_adjustment(conn, x["id"], "accepted", SEEDED_BY)
    return cid


# ---------------------------------------------------------------- client portal demo (Oct 1)
# Logins for the demo room. Passwords come from config (DEMO_STAFF_PASSWORD / DEMO_OWNER_PASSWORD);
# the defaults are written in the README, never on a page.
DEMO_STAFF = ("demo-staff@tieout.example", "Demo Staff")
DEMO_OWNER = ("owner@hollinscreek.example", "Dana Hollins (demo owner)")

# Where each practice file sits on the owner's checklist: doc_type -> words in the item label
_ITEM_FOR = {"pnl": "profit & loss", "balance_sheet": "profit & loss", "tax_return": "business tax returns",
             "bank_statement": "bank statements", "payroll": "payroll", "lease": "lease",
             "contract": "key customer", "customer_list": "customer list"}
# A partly finished checklist, so every state shows up in the demo
_STATUS = {"business tax returns": "received", "bank statements": "received", "payroll": "accepted",
           "lease": "accepted", "key customer": "accepted", "customer list": "accepted", "year-to-date": "accepted",
           "profit & loss": "needs_replacement"}
REPLACE_REASON = ("We have two different 2024 profit & loss reports, both named “FINAL”, and they don't match. "
                  "Please send the one your accountant used to prepare the 2024 tax return.")
QUESTIONS = [
    ("missing:Tax return 2025",
     "We don't have your 2025 business tax return yet. If you filed an extension, please upload the extension "
     "form and tell us roughly when you expect to file."),
    ("lease",
     "Your shop lease ends in March 2027. Has the landlord agreed to extend it, or to let a new owner take it over? "
     "If you have anything in writing, please attach it."),
]


def seed_portal(conn, data_dir, staff_password: str, owner_password: str) -> int:
    """Demo logins plus a partly finished client portal for the Hollins Creek room. Idempotent."""
    from . import auth, portal_db, uploads
    cid = seed(conn)
    room = store.client(conn, cid)
    if not portal_db.user_by_email(conn, DEMO_STAFF[0]):
        portal_db.create_user(conn, *DEMO_STAFF, "staff", auth.hash_password(staff_password))
    if not portal_db.user_by_email(conn, DEMO_OWNER[0]):
        portal_db.create_user(conn, *DEMO_OWNER, "owner", auth.hash_password(owner_password), client_id=cid)
    portal_db.seed_checklist(conn, cid, SEEDED_BY)
    if portal_db.files(conn, cid, include_inactive=True):
        return cid                                     # already seeded on this disk
    items = portal_db.checklist(conn, cid)

    def item(words):
        return next((i for i in items if words in i["label"].lower()), None)

    owner = DEMO_OWNER[1]
    for d in store.documents(conn, cid):
        it = item("year-to-date") if "ytd" in d["original_name"].lower() else item(_ITEM_FOR.get(d["doc_type"], "~"))
        data = (PRACTICE / d["original_name"]).read_bytes()
        try:
            _, mime = uploads.check(d["original_name"], data)
        except uploads.Rejected:
            mime = "application/octet-stream"
        path = uploads.store_bytes(data_dir, room["uid"], d["sha256"][:32], data)
        fid = portal_db.add_file(conn, client_id=cid, item_id=it["id"] if it else None,
                                 year=max(d["years"]) if d["years"] else None, original_name=d["original_name"],
                                 stored_path=path, sha256=d["sha256"], bytes=d["bytes"], mime=mime,
                                 document_id=d["id"], uploaded_by=owner)
        conn.execute("UPDATE documents SET owner_file_id=?, uploaded_by=? WHERE id=?", (fid, owner, d["id"]))
    conn.commit()
    for words, st in _STATUS.items():
        it = item(words)
        if it:
            portal_db.set_item_status(conn, it["id"], st, SEEDED_BY, REPLACE_REASON if st == "needs_replacement" else None)
    for key, text in QUESTIONS:
        rid = portal_db.send_request(conn, cid, key, text, DEMO_STAFF[1])
        if key == "lease":
            portal_db.add_message(conn, cid, rid, DEMO_STAFF[1], "staff",
                                  "Thanks for sending the lease. This is the one open question on it.", "client")
            portal_db.add_message(conn, cid, rid, DEMO_STAFF[1], "staff",
                                  "Internal: landlord consent is a likely buyer condition; flag in the report if no answer.",
                                  "internal")
    store.add_adjustment(conn, cid, 2025, "Family beach trip on the company Amex", 6400.0,
                         "Owner-proposed. Needs supporting documents and a decision.",
                         "Owner explanation: July 2025 family vacation paid with the business card. "
                         f"Not a business expense.\nProposed by {owner}", "owner", owner)
    portal_db.save_answer(conn, cid, "history", "Started mowing lawns in 2004 with one truck. Added landscaping "
                          "installs in 2011 and HOA maintenance contracts in 2016.", owner)
    portal_db.save_answer(conn, cid, "why_selling", "I'm 63 and want to retire in the next two years.", owner)
    return cid
