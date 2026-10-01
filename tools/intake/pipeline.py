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
            ai_client=None) -> int:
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
