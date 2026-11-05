"""Add-back safeguards: overlapping entries can't both count, and nothing counts without support.
SYNTHETIC rooms and throwaway files only. Run: python -m pytest tools/tests/test_addbacks.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import adjust, analysis, demo, store  # noqa: E402
from test_intake import _site, _uid  # noqa: E402

YEAR = 2025


def _room():
    _, web, d = _site(demo=True)
    conn = store.connect(d / "intake.db")
    cid = next(c["id"] for c in store.clients(conn) if c["name"] == demo.ROOM_NAME)
    return web, conn, cid, f"/demo/c/{_uid(d, cid)}"


def _run(conn, cid):
    return analysis.run(conn, cid, demo.as_of())


def _add(conn, cid, label, amount=5000.0, year=YEAR, kind="manual", source="Typed in by SYNTHETIC tester: no document yet"):
    assert store.add_adjustment(conn, cid, year, label, amount, "Added by hand.", source, kind)
    return next(x["id"] for x in store.adjustments(conn, cid) if x["label"] == label and x["year"] == year)


def _doc(conn, cid, name="stmt oct 2025.pdf"):
    return next(d["id"] for d in store.documents(conn, cid) if d["original_name"] == name)


def _accept(web, room, aid, doc=None, basis="SYNTHETIC: statement shows the charge.", amount=""):
    data = {"status": "accepted", "amount": amount, "basis": basis or ""}
    if doc:
        data["evidence_doc_id"] = str(doc)
    return web.post(f"{room}/addbacks/{aid}", data=data, follow_redirects=True)


def _row(conn, cid, aid):
    return next(x for x in _run(conn, cid)["adjustments"] if x["id"] == aid)


def _overlap(a, x, y):
    return next((o for o in a["overlaps"] if {o["a"]["id"], o["b"]["id"]} == {x, y}), None)


def test_differently_worded_entries_for_one_expense_are_flagged_with_a_reason():
    web, conn, cid, room = _room()
    x = _add(conn, cid, "Family ski trip on the Amex", 6400.0)
    y = _add(conn, cid, "July vacation charged to the business card", 6400.0)
    o = _overlap(_run(conn, cid), x, y)
    assert o and o["level"] == "possible" and o["why"]
    page = web.get(room + "/addbacks").get_data(as_text=True)
    assert "Family ski trip on the Amex" in page and "Possible overlap" in page


def test_equal_amounts_alone_are_not_a_duplicate():
    _, conn, cid, _ = _room()
    x = _add(conn, cid, "Truck transmission repair", 5000.0)
    y = _add(conn, cid, "Legal settlement fee", 5000.0)
    assert _overlap(_run(conn, cid), x, y) is None


def test_the_owner_notes_prefix_alone_is_not_a_shared_description():
    _, conn, cid, _ = _room()
    a = _run(conn, cid)
    trip = next(x["id"] for x in a["adjustments"] if x["label"].startswith("Per owner notes: The family beach trip"))
    truck = next(x["id"] for x in a["adjustments"] if x["label"].startswith("Per owner notes: My truck"))
    assert _overlap(a, trip, truck) is None


def test_same_evidence_excerpt_is_an_exact_duplicate_and_differs_from_a_possible_overlap():
    _, conn, cid, _ = _room()
    src = 'P and L 2025.csv: "Owner auto | 19650"'
    x = _add(conn, cid, "Owner vehicle", 19650.0, source=src, kind="auto")
    y = _add(conn, cid, "Pickup paid by company", 19650.0, source=src, kind="auto")
    o = _overlap(_run(conn, cid), x, y)
    assert o and o["level"] == "exact"


def test_overlap_checks_stay_inside_one_year_and_one_client():
    _, conn, cid, _ = _room()
    other = store.add_client(conn, "SYNTHETIC Other Room", "tester")
    x = _add(conn, cid, "Family beach trip on the Amex", 6400.0)
    y = _add(conn, cid, "Family beach trip on the Amex", 6400.0, year=YEAR - 1)
    z = _add(conn, other, "Family beach trip on the Amex", 6400.0)
    a = _run(conn, cid)
    assert _overlap(a, x, y) is None
    assert all(z not in (o["a"]["id"], o["b"]["id"]) for o in a["overlaps"])


def test_both_sides_of_an_unresolved_overlap_cannot_count():
    web, conn, cid, room = _room()
    doc = _doc(conn, cid)
    before = _run(conn, cid)["sde"][YEAR]["sde"]
    x = _add(conn, cid, "Family ski trip on the Amex", 6400.0)
    y = _add(conn, cid, "July vacation charged to the business card", 6400.0)
    _accept(web, room, x, doc)
    r = _accept(web, room, y, doc)
    assert "overlap" in r.get_data(as_text=True).lower()
    assert _row(conn, cid, y)["status"] == "proposed"
    assert _run(conn, cid)["sde"][YEAR]["sde"] == before + 6400


def test_confirmed_duplicate_never_counts_and_the_decision_is_logged():
    web, conn, cid, room = _room()
    doc = _doc(conn, cid)
    before = _run(conn, cid)["sde"][YEAR]["sde"]
    x = _add(conn, cid, "Family ski trip on the Amex", 6400.0)
    y = _add(conn, cid, "July vacation charged to the business card", 6400.0)
    web.post(f"{room}/addbacks/overlaps", data={"a": x, "b": y, "resolution": f"keep:{x}", "note": "SYNTHETIC: one charge."})
    row = _row(conn, cid, y)
    assert row["duplicate_of"] == x and row["status"] == "rejected" and not row["counts"]
    _accept(web, room, x, doc)
    r = _accept(web, room, y, doc)
    assert "duplicate" in r.get_data(as_text=True).lower() and _row(conn, cid, y)["status"] == "rejected"
    assert _run(conn, cid)["sde"][YEAR]["sde"] == before + 6400
    log = [e for e in store.access_log(conn, cid, limit=50) if "overlap" in e["action"]]
    assert log and log[0]["who"] and log[0]["at"]


def test_separate_expenses_need_a_written_reason_and_can_then_both_count():
    web, conn, cid, room = _room()
    doc = _doc(conn, cid)
    before = _run(conn, cid)["sde"][YEAR]["sde"]
    x = _add(conn, cid, "Family ski trip on the Amex", 6400.0)
    y = _add(conn, cid, "July vacation charged to the business card", 6400.0)
    web.post(f"{room}/addbacks/overlaps", data={"a": x, "b": y, "resolution": "separate", "note": "  "})
    assert _overlap(_run(conn, cid), x, y)["resolution"] is None
    web.post(f"{room}/addbacks/overlaps", data={"a": x, "b": y, "resolution": "separate", "note": "SYNTHETIC: two different trips."})
    a = _run(conn, cid)
    assert _overlap(a, x, y)["resolution"]["resolution"] == "separate"
    assert not [o for o in a["unresolved_overlaps"] if {o["a"]["id"], o["b"]["id"]} == {x, y}]
    _accept(web, room, x, doc)
    _accept(web, room, y, doc)
    assert _run(conn, cid)["sde"][YEAR]["sde"] == before + 12800


def test_reversing_a_resolution_keeps_its_history_and_reopens_the_question():
    web, conn, cid, room = _room()
    x = _add(conn, cid, "Family ski trip on the Amex", 6400.0)
    y = _add(conn, cid, "July vacation charged to the business card", 6400.0)
    web.post(f"{room}/addbacks/overlaps", data={"a": x, "b": y, "resolution": f"keep:{x}", "note": "SYNTHETIC"})
    rid = _overlap(_run(conn, cid), x, y)["resolution"]["id"]
    web.post(f"{room}/addbacks/overlaps/{rid}/reverse")
    row = _row(conn, cid, y)
    assert row["duplicate_of"] is None and row["status"] == "proposed"
    assert _overlap(_run(conn, cid), x, y)["resolution"] is None
    assert conn.execute("SELECT reversed_by FROM adjustment_resolutions WHERE id=?", (rid,)).fetchone()[0]


def test_acceptance_needs_a_real_document_and_a_stated_basis():
    web, conn, cid, room = _room()
    doc = _doc(conn, cid)
    before = _run(conn, cid)["sde"][YEAR]["sde"]
    x = _add(conn, cid, "SYNTHETIC boat storage", 1200.0)
    for data in ({}, {"evidence_doc_id": str(doc)}, {"basis": "SYNTHETIC: looks personal."}, {"evidence_doc_id": "not-a-number", "basis": "b"}):
        web.post(f"{room}/addbacks/{x}", data={"status": "accepted", **data})
        assert _row(conn, cid, x)["status"] == "proposed", data
    assert _run(conn, cid)["sde"][YEAR]["sde"] == before
    _accept(web, room, x, doc)
    row = _row(conn, cid, x)
    assert row["status"] == "accepted" and row["counts"] and row["evidence"]["doc_id"] == doc
    assert _run(conn, cid)["sde"][YEAR]["sde"] == before + 1200


def test_a_document_from_another_room_is_not_evidence():
    web, conn, cid, room = _room()
    other = store.add_client(conn, "SYNTHETIC Other Room", "tester")
    from intake import pipeline
    foreign = pipeline.process(conn, other, "SYNTHETIC foreign.txt", b"SYNTHETIC receipt 1200", "tester", use_ai=False)
    x = _add(conn, cid, "SYNTHETIC boat storage", 1200.0)
    _accept(web, room, x, foreign)
    assert _row(conn, cid, x)["status"] == "proposed"


def test_the_store_itself_refuses_unsupported_acceptance():
    _, conn, cid, _ = _room()
    x = _add(conn, cid, "SYNTHETIC boat storage", 1200.0)
    try:
        store.decide_adjustment(conn, x, "accepted", "tester")
        raise AssertionError("accepted with no support")
    except store.AdjustmentBlocked as exc:
        assert exc.problems
    assert _row(conn, cid, x)["status"] == "proposed"


def test_an_owner_notes_mention_is_not_support_for_an_amount():
    web, conn, cid, room = _room()
    a = _run(conn, cid)
    mention = next(x for x in a["adjustments"] if x["label"].startswith("Per owner notes") and x["amount"] is None)
    assert mention["evidence"] is None
    web.post(f"{room}/addbacks/{mention['id']}", data={"status": "accepted", "amount": "6,400", "basis": "SYNTHETIC"})
    assert _row(conn, cid, mention["id"])["status"] == "proposed"


def test_rule_found_lines_trace_to_their_document_without_retyping():
    _, conn, cid, _ = _room()
    a = _run(conn, cid)
    auto = next(x for x in a["adjustments"] if x["label"] == "Owner auto" and x["year"] == YEAR)
    assert auto["status"] == "accepted" and auto["counts"]
    assert auto["evidence"]["name"] == "P and L 2025.csv" and "19650" in auto["evidence"]["excerpt"]


def test_reopening_removes_it_from_earnings_and_keeps_its_evidence():
    web, conn, cid, room = _room()
    doc = _doc(conn, cid)
    before = _run(conn, cid)["sde"][YEAR]["sde"]
    x = _add(conn, cid, "SYNTHETIC boat storage", 1200.0)
    _accept(web, room, x, doc)
    web.post(f"{room}/addbacks/{x}", data={"status": "proposed"})
    row = _row(conn, cid, x)
    assert row["status"] == "proposed" and row["evidence_doc_id"] == doc
    assert _run(conn, cid)["sde"][YEAR]["sde"] == before
    web.post(f"{room}/addbacks/{x}", data={"status": "rejected"})
    assert _run(conn, cid)["sde"][YEAR]["sde"] == before


def test_downstream_outputs_use_the_same_resolved_add_backs():
    from intake import briefing
    web, conn, cid, room = _room()
    doc = _doc(conn, cid)
    x = _add(conn, cid, "Family ski trip on the Amex", 6400.0)
    y = _add(conn, cid, "July vacation charged to the business card", 6400.0)
    web.post(f"{room}/addbacks/overlaps", data={"a": x, "b": y, "resolution": f"keep:{x}", "note": "SYNTHETIC"})
    _accept(web, room, x, doc)
    a = _run(conn, cid)
    s = a["sde"][YEAR]
    assert s["sde"] == s["net_income"].value + sum(z["amount"] for z in a["adjustments"] if z["counts"] and z["year"] == YEAR)
    summary = web.get(room + "/summary").get_data(as_text=True)
    assert "Family ski trip" in summary and "July vacation" not in summary
    labels = [z["label"] for z in briefing.build(a, store.client(conn, cid))["addbacks"]]
    assert "Family ski trip on the Amex" in labels and "July vacation charged to the business card" not in labels


def test_old_accepted_records_are_flagged_not_rewritten():
    _, web, d = _site(demo=True)
    conn = store.connect(d / "intake.db")
    cid = next(c["id"] for c in store.clients(conn) if c["name"] == demo.ROOM_NAME)
    x = _add(conn, cid, "SYNTHETIC old typed add-back", 2000.0)
    before = _run(conn, cid)["sde"][YEAR]["sde"]
    conn.execute("UPDATE adjustments SET status='accepted', decided_by='earlier staff', decided_at='2026-10-01' WHERE id=?", (x,))
    conn.commit()
    for col in ("evidence_doc_id", "evidence_excerpt", "basis", "duplicate_of"):
        conn.execute(f"ALTER TABLE adjustments DROP COLUMN {col}")
    conn.commit()
    conn.close()
    conn = store.connect(d / "intake.db")           # the migration adds the columns back
    row = conn.execute("SELECT status, decided_by, source FROM adjustments WHERE id=?", (x,)).fetchone()
    assert row["status"] == "accepted" and row["decided_by"] == "earlier staff" and "no document yet" in row["source"]
    a = _run(conn, cid)
    flagged = next(z for z in a["adjustments"] if z["id"] == x)
    assert not flagged["counts"] and flagged["problems"]
    assert a["sde"][YEAR]["sde"] == before
    assert adjust.held(a["adjustments"])[0]["id"] == x
    assert web.get(f"/demo/c/{_uid(d, cid)}/addbacks").status_code == 200


def test_owner_cannot_reach_the_staff_resolution_routes():
    sys.path.insert(0, str(REPO / "tools" / "tests"))
    import test_portal as P
    w = P.world()
    r = w["owner_a"].post(f"/demo/c/{w['a']['uid']}/addbacks/overlaps", data={"a": 1, "b": 2, "resolution": "separate", "note": "x"})
    assert r.status_code in (302, 403, 404)
    r = w["owner_a"].post(f"/demo/c/{w['a']['uid']}/addbacks/overlaps/1/reverse")
    assert r.status_code in (302, 403, 404)
