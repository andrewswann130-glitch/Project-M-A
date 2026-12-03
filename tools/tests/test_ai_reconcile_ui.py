"""The staff AI-reconciliation page renders the engine's grounded output (stubbed, no live key)."""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools")]

from intake import ai_assist, ai_reconcile, auth, portal_db, store  # noqa: E402
from intake.web import create_app  # noqa: E402

CANNED = {
    "note": "ok", "model": "claude-sonnet-5-5",
    "rows": [
        {"year": 2024, "source": "QB export FINAL.xlsx", "pnl": 1145100, "tax": 1157750, "diff": -12650,
         "note": "Does not agree to the return", "cls": "bad",
         "pnl_cite": {"doc": "QB export FINAL.xlsx", "quote": "Total Income 1145100", "verified": True},
         "tax_cite": {"doc": "taxes 2024 final.pdf", "quote": "Gross receipts 1157750", "verified": True}},
        {"year": 2025, "source": "P and L 2025.csv", "pnl": 2000000, "tax": None, "diff": None,
         "note": "No return received yet", "cls": "",
         "pnl_cite": {"doc": "P and L 2025.csv", "quote": "Total 2000000", "verified": False},
         "tax_cite": {"doc": None, "quote": "", "verified": False}},
    ],
    "bank": [
        {"year": 2024, "months": 1, "deposits": 96325,
         "cite": {"doc": "December bank statement.pdf", "quote": "Total deposits 96,325", "verified": True}},
        {"year": 2025, "months": 2, "deposits": 160000,
         "cite": {"doc": None, "quote": "", "verified": False}},
    ],
    "issues": [{"title": "Conflicting 2024 revenue figures", "why": "One P&L ties to the return, one does not.",
                "severity": "high", "cite": {"doc": "QB export FINAL.xlsx", "quote": "Total Income 1145100", "verified": True}}],
    "grounding": {"cited_figures": 3, "verified_figures": 2, "unverified": 1},
}


def _setup(tmp_path):
    db = tmp_path / "intake.db"
    conn = store.connect(db)
    cid = store.add_client(conn, "SYNTHETIC AI UI", "test-runner")
    portal_db.create_user(conn, "s@tieout.example", "Staff", "staff", auth.hash_password("pw-123456789012"))
    uid = store.client(conn, cid)["uid"]
    conn.close()
    app = create_app(db)
    app.config["CSRF_ENABLED"] = False
    web = app.test_client()
    assert web.post("/login", data={"email": "s@tieout.example", "password": "pw-123456789012"}).status_code == 302
    return web, uid


def test_off_state_and_nav_entry_when_no_key(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_assist, "available", lambda: False)
    web, uid = _setup(tmp_path)
    html = web.get(f"/demo/c/{uid}/ai").get_data(as_text=True)
    assert "AI reconciliation is off" in html
    assert ">AI reconciliation<" in html                 # the page is in the room's left index


def test_results_render_with_grounded_and_flagged_figures(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_assist, "available", lambda: True)
    monkeypatch.setattr(ai_reconcile, "reconcile", lambda docs, client=None: CANNED)
    web, uid = _setup(tmp_path)

    ready = web.get(f"/demo/c/{uid}/ai").get_data(as_text=True)
    assert "Read the documents" in ready and "AI reconciliation is off" not in ready

    html = web.post(f"/demo/c/{uid}/ai").get_data(as_text=True)
    assert "12,650" in html and "Does not agree to the return" in html   # the discrepancy is shown
    assert "traced" in html and "needs a source" in html                 # grounded vs flagged figures both marked
    assert "2 of 3 figures" in html                                      # the grounding score
    assert "Conflicting 2024 revenue figures" in html                    # the AI-found issue
    assert "Bank deposits in the records provided" in html
    assert "$96,325" in html and "December bank statement.pdf" in html
    assert "Total deposits 96,325" in html
    assert "$160,000" in html and "Bank total needs a source" in html


class _Routine:
    def complete(self, system, messages, tools):
        class R:
            text = '{"doc_type": "lease", "years": [], "months": [], "quote": "monthly rent", "reason": "A lease."}'
        return R()


def test_ai_sort_sets_badge_only_from_a_real_model_answer(tmp_path, monkeypatch):
    from intake import pipeline
    monkeypatch.setattr(ai_assist, "available", lambda: False)
    web, uid = _setup(tmp_path)
    conn = store.connect(tmp_path / "intake.db")
    cid = store.clients(conn)[0]["id"]
    pipeline.process(conn, cid, "scan_1.txt", b"Shop lease. Monthly rent is due on the first.", "t", use_ai=False)
    doc = store.documents(conn, cid)[0]
    assert doc["sorted_by"] == "rules" and doc["needs_human"]

    # no model configured: the click changes nothing (no fake badge)
    monkeypatch.setattr("intake.agent_router.routine_from_env", lambda: None)
    web.post(f"/demo/c/{uid}/ai/sort")
    assert store.documents(conn, cid)[0]["sorted_by"] == "rules"

    # a model genuinely answers: badge and type come from that answer
    r = pipeline.sort_pending(conn, cid, "t", routine_client=_Routine())
    assert r["routine"] == 1
    doc = store.documents(conn, cid)[0]
    assert doc["sorted_by"] == "routine" and doc["doc_type"] == "lease"
