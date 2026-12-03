"""The whole intake in one function: file in -> read -> hide sensitive numbers -> sort -> save.

    upload --> extract.py --> redact.py --> classify.py --(unsure?)--> ai_assist.py
                                                     |
                                                     v
                                               store.py (intake/intake.db)
"""
from __future__ import annotations

import hashlib

from . import ai_assist, store
from .classify import Classified, classify
from .extract import extract
from .redact import leftovers, redact


def process(conn, client_id: int, filename: str, data: bytes, who: str, use_ai: bool = True,
            ai_client=None, routine_client=None) -> int:
    sha = hashlib.sha256(data).hexdigest()
    same = store.find_same_file(conn, client_id, sha)

    ex = extract(filename, data)
    clean, counts = redact(ex.text)
    still = leftovers(clean)
    if still:  # should never happen; refuse to store rather than keep a sensitive number
        clean = ""
        ex.readable = False
        ex.note = f"Safety check found something that still looked like a {', '.join(still)} after hiding; text not saved."

    needs_human, human_reason = (not ex.readable), ex.note
    sorted_by = "rules"
    if ex.readable:
        result = classify(filename, clean)
        if (result.doc_type == "other" or result.confidence == "low") and use_ai:
            # Hybrid sort: the cheap routine (open-weight) model goes first; Claude
            # handles only what the routine model can't confidently and verifiably
            # place. Both see only redacted text and must quote the document, so
            # neither can invent a type. With no routine model configured, ask_routine
            # returns nothing and this falls straight through to Claude, as before.
            routine, _ = ai_assist.ask_routine(filename, clean, routine_client=routine_client)
            if routine and routine.doc_type != "other":
                result, sorted_by = routine, "routine"
            else:
                ai, note = ai_assist.ask(filename, clean, client=ai_client)
                if ai and ai.doc_type != "other":
                    result, sorted_by = ai, "claude"
        if result.doc_type == "other":
            needs_human, human_reason = True, "Document type not recognized."
        elif result.confidence == "low":
            needs_human, human_reason = True, "Low-confidence classification; confirm type."
    else:
        result = Classified("other", "low", ex.note)

    doc_id = store.add_document(
        conn, client_id=client_id, original_name=filename, sha256=sha, bytes=len(data),
        doc_type=result.doc_type, confidence=result.confidence, reason=result.reason,
        sorted_by=sorted_by, years=result.years, months=result.months, lease_end=result.lease_end,
        needs_human=int(needs_human), human_reason=human_reason if needs_human else None,
        redacted_text=clean, redactions=counts, duplicate_of=same, uploaded_by=who)
    hidden = sum(counts.values())
    store.log(conn, who, "upload", client_id, doc_id,
              f"{filename} · {len(data) / 1024:,.1f} KB · {hidden} redaction{'s' if hidden != 1 else ''}")
    return doc_id


MAX_SORT_PER_RUN = 10


def sort_pending(conn, client_id: int, who: str, ai_client=None, routine_client=None,
                 limit: int = MAX_SORT_PER_RUN) -> dict:
    """Run the hybrid sort (routine model first, then Claude) over a room's documents the rules
    couldn't place. sorted_by is set only from a model answer that passed the quote check; a
    document no model could place is left untouched. Documents a person sorted are never touched."""
    pending = [d for d in store.documents(conn, client_id)
               if d["sorted_by"] == "rules" and d["needs_human"] and d["redacted_text"]]
    out = {"tried": 0, "routine": 0, "claude": 0, "unplaced": 0, "remaining": max(0, len(pending) - limit)}
    for d in pending[:limit]:
        out["tried"] += 1
        text = d["redacted_text"]
        result, sorted_by = None, None
        routine, _ = ai_assist.ask_routine(d["original_name"], text, routine_client=routine_client)
        if routine and routine.doc_type != "other":
            result, sorted_by = routine, "routine"
        else:
            ai, _ = ai_assist.ask(d["original_name"], text, client=ai_client)
            if ai and ai.doc_type != "other":
                result, sorted_by = ai, "claude"
        if result:
            store.set_ai_sort(conn, d["id"], result, sorted_by, who)
            out[sorted_by] += 1
        else:
            out["unplaced"] += 1
    return out
