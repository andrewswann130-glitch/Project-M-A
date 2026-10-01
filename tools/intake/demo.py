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
