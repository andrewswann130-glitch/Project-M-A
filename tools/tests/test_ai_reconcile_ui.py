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
    monkeypatch.setattr(ai_reconcile, "client", lambda timeout: None)
    web, uid = _setup(tmp_path)

    ready = web.get(f"/demo/c/{uid}/ai").get_data(as_text=True)
    assert "Read the documents" in ready and "AI reconciliation is off" not in ready

    html = _run(web, uid)
    assert "12,650" in html and "Does not agree to the return" in html   # the discrepancy is shown
    assert "traced" in html and "needs a source" in html                 # grounded vs flagged figures both marked
    assert "2 of 3 figures" in html                                      # the grounding score
    assert "Conflicting 2024 revenue figures" in html                    # the AI-found issue
    assert "Bank deposits in the records provided" in html
    assert "$96,325" in html and "December bank statement.pdf" in html
    assert "Total deposits 96,325" in html
    assert "$160,000" in html and "Bank total needs a source" in html


def _run(web, uid, wait=5.0):
    """Press the button, then poll the page the way the browser does until the background run finishes."""
    import time
    r = web.post(f"/demo/c/{uid}/ai")
    assert r.status_code == 302                     # the request returns at once; Claude runs in the background
    deadline = time.monotonic() + wait
    while True:
        html = web.get(f"/demo/c/{uid}/ai").get_data(as_text=True)
        if "Claude is reading the documents" not in html or time.monotonic() > deadline:
            return html
        time.sleep(0.05)


def test_a_slow_claude_call_does_not_hold_the_request(tmp_path, monkeypatch):
    """Dec 3, 2026: the reconciliation ran inside the request, outlived gunicorn's 120 s timeout on the
    single worker, and the whole site answered 502. The button must return at once and the page must poll."""
    import threading
    import time
    release = threading.Event()

    def slow(docs, client=None):
        release.wait(10)
        return CANNED
    monkeypatch.setattr(ai_assist, "available", lambda: True)
    monkeypatch.setattr(ai_reconcile, "reconcile", slow)
    monkeypatch.setattr(ai_reconcile, "client", lambda timeout: None)
    web, uid = _setup(tmp_path)
    t = time.monotonic()
    r = web.post(f"/demo/c/{uid}/ai")
    assert r.status_code == 302 and time.monotonic() - t < 2
    waiting = web.get(f"/demo/c/{uid}/ai").get_data(as_text=True)
    assert "Claude is reading the documents" in waiting and "location.reload" in waiting
    assert web.post(f"/demo/c/{uid}/ai").status_code == 302          # a second press doesn't start a second run
    release.set()
    deadline = time.monotonic() + 5
    while "Claude is reading the documents" in web.get(f"/demo/c/{uid}/ai").get_data(as_text=True):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert "12,650" in web.get(f"/demo/c/{uid}/ai").get_data(as_text=True)


def test_the_page_heading_is_read_once(tmp_path, monkeypatch):
    """The section index ("AI", "3") is visual: screen readers heard "AIAI reconciliation" before it was hidden."""
    monkeypatch.setattr(ai_assist, "available", lambda: False)
    web, uid = _setup(tmp_path)
    html = web.get(f"/demo/c/{uid}/ai").get_data(as_text=True)
    assert '<h1><span class="ix" aria-hidden="true">AI</span>AI reconciliation</h1>' in html
