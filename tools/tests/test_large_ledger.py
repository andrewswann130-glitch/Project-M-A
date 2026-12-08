"""Repro of the December 8, 2026 freeze: a ledger-sized workbook sorted as a P&L.

Every row whose label matched an add-back rule ("vehicle", "meals") was saved as a proposed add-back, thousands of
them, and each page of the room then compared every one with every other. One request ran past gunicorn's timeout
and the whole site returned 502. All data here is SYNTHETIC.
"""
from __future__ import annotations

import io
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

from intake import adjust, analysis, pipeline, store, tieout  # noqa: E402

AS_OF = date(2026, 12, 8)
NAME = "SYNTHETIC_FY2025_Financials.xlsx"


def _room(tmp_path, detail_rows=400):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Profit and Loss"
    ws.append(["SYNTHETIC Ledgerlike Co", "Profit and Loss", "October 2024 - September 2025"])
    for label, value in (("4000 Sales Revenue", 900000), ("6200 Rent", 48000), ("6400 Owner Vehicle", 9600), ("6500 Meals", 4200)):
        ws.append([label, value])
    ws.append(["Total Income", 900000])
    ws.append(["Net Income", 120000])
    detail = wb.create_sheet("GL Detail")
    for i in range(detail_rows):
        detail.append(["6400 Owner Vehicle" if i % 2 else "6500 Meals", f"SYNTHETIC Vendor {i}", 100 + i])
    buf = io.BytesIO()
    wb.save(buf)
    conn = store.connect(tmp_path / "intake.db")
    cid = store.add_client(conn, "SYNTHETIC large ledger", "test-runner")
    pipeline.process(conn, cid, NAME, buf.getvalue(), "test-runner", use_ai=False)
    return conn, cid


def test_a_ledger_sized_document_proposes_no_add_backs_and_says_so(tmp_path):
    conn, cid = _room(tmp_path)
    docs = store.documents(conn, cid)
    assert docs[0]["doc_type"] == "pnl", "the repro needs the workbook sorted as a P&L, as it was in production"
    a = analysis.run(conn, cid, AS_OF)
    assert len(store.adjustments(conn, cid)) <= adjust.MAX_AUTO_PER_DOC
    assert not [x for x in a["adjustments"] if (x["source"] or "").startswith(NAME)]
    assert any(NAME in w and "no add-backs were proposed" in w for w in a["warnings"])
    conn.close()


def test_proposals_an_earlier_version_saved_stay_in_the_database_but_off_the_pages(tmp_path, monkeypatch):
    conn, cid = _room(tmp_path)
    docs = store.documents(conn, cid)
    monkeypatch.setattr(adjust, "MAX_AUTO_PER_DOC", 10**9)          # what the code did before the cap
    adjust.sync(conn, cid, tieout.build(docs), docs)
    saved = len(store.adjustments(conn, cid))
    assert saved > 300
    monkeypatch.undo()
    a = analysis.run(conn, cid, AS_OF)
    assert a["pending"] == 0 and a["overlaps"] == []
    assert len(store.adjustments(conn, cid)) == saved               # nothing was deleted
    conn.close()


def test_overlap_checks_are_bounded_per_year(monkeypatch):
    calls = []
    monkeypatch.setattr(adjust, "_overlap_why", lambda a, b: calls.append(1))
    rows = [{"id": i, "year": 2025, "kind": "manual", "label": f"Item {i}", "amount": 100.0, "source": None,
             "status": "proposed", "reason": "", "basis": None, "evidence_doc_id": None} for i in range(1, 1201)]
    adjust.annotate(rows, [], [])
    n = adjust.OVERLAP_MAX
    assert len(calls) == n * (n - 1) // 2


def test_sentence_patterns_stay_fast_on_a_long_line_with_no_full_stops(tmp_path):
    """The patterns used to begin with "any run of non-stop characters", retried from every character: quadratic
    on a long line. 400,000 characters took minutes; one pass takes well under a second."""
    import time

    from intake import issues, tieout as tie_mod
    conn = store.connect(tmp_path / "intake.db")
    cid = store.add_client(conn, "SYNTHETIC long line", "test-runner")
    text = "SYNTHETIC ledger memo 1042 widget freight " * 10000            # one line, no full stop
    for doc_type in ("other", "contract", "lease"):
        store.add_document(conn, client_id=cid, original_name=f"SYNTHETIC {doc_type}.txt", sha256=doc_type, bytes=len(text),
                           doc_type=doc_type, confidence="high", reason="test", sorted_by="rules", years=[2025], months=[],
                           lease_end=None, needs_human=0, human_reason=None, redacted_text=text, redactions={},
                           duplicate_of=None, uploaded_by="test-runner")
    docs = store.documents(conn, cid)
    start = time.monotonic()
    tie = tie_mod.build(docs)
    adjust.candidates(tie, docs)
    issues.build(docs, tie, [], [], AS_OF, {})
    assert time.monotonic() - start < 10
    conn.close()


def test_sentences_with_returns_the_whole_sentence_once():
    import re

    from intake.figures import sentences_with
    text = "Rent is paid monthly. I took a personal trip on the boat\nSecond line. Nothing here."
    found = [s for s, _ in sentences_with(re.compile(r"(?i)\b(personal|boat)\b"), text)]
    assert found == [" I took a personal trip on the boat"]
