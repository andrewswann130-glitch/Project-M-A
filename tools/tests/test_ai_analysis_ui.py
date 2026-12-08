"""The staff AI analysis page (/demo/c/<room>/ai-analysis): the hybrid agent run on a room.

Offline: from_env is monkeypatched to hand back ScriptedModels, so no network and no keys.
These pin the page's contract:
  * it runs on practice (SYNTHETIC) rooms only - a real room gets no button, and a POST
    to one is refused on the server before any model is built or called
  * with no keys configured it says so and logs nothing
  * a hybrid run uses the room's own records (the tools' figures are this room's), shows
    the synthesis, flags dollar figures no tool returned and room names, lists every
    step, and writes one activity-log entry
  * baseline mode never calls Claude
  * a model failure is caught, shown on the page, and logged - never a 5xx (the
    permission matrix in test_portal.py forbids any status above 499)

Run: python -m pytest tools/tests/test_ai_analysis_ui.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import agent_router as ar  # noqa: E402
from intake import agent_tools, demo, store  # noqa: E402
from test_intake import _site, _uid  # noqa: E402


def _rooms(d):
    """(conn, practice room id, real room id). The practice room is SYNTHETIC Hollins Creek Lawn
    (already seeded on a demo site; demo.seed returns it either way)."""
    conn = store.connect(Path(d) / "intake.db")
    practice = demo.seed(conn)
    real = store.add_client(conn, "Acme Plumbing LLC", "test-runner")
    return conn, practice, real


def _url(d, cid):
    return f"/demo/c/{_uid(d, cid)}/ai-analysis"


def _runs(conn, cid):
    return [r for r in store.access_log(conn, cid) if r["action"] in ("run AI analysis", "AI analysis failed")]


class Spy:
    """A model that records whether it was ever asked anything."""
    def __init__(self, inner):
        self.inner, self.called = inner, 0

    def complete(self, system, messages, tools):
        self.called += 1
        return self.inner.complete(system, messages, tools)


def test_nav_entry_only_in_practice_rooms(monkeypatch):
    monkeypatch.setattr(ar, "from_env", lambda **kw: (ar.ScriptedModel([]), None))
    _, web, d = _site(demo=True)
    conn, practice, real = _rooms(d)
    assert ">AI analysis<" in web.get(f"/demo/c/{_uid(d, practice)}/overview").get_data(as_text=True)
    assert ">AI analysis<" not in web.get(f"/demo/c/{_uid(d, real)}/overview").get_data(as_text=True)


def test_real_room_is_refused_before_any_model_is_built(monkeypatch):
    built = []
    monkeypatch.setattr(ar, "from_env", lambda **kw: built.append(kw) or (ar.ScriptedModel.sweeping("overview"), None))
    _, web, d = _site(demo=False)
    conn, _, real = _rooms(d)
    page = web.get(_url(d, real)).get_data(as_text=True)
    assert "practice rooms only" in page and "Run AI analysis" not in page
    assert web.post(_url(d, real), data={"mode": "hybrid"}).status_code == 403
    assert built == [] and _runs(conn, real) == []


def test_a_real_business_with_synthetic_in_its_name_is_not_a_practice_room(monkeypatch):
    """store.add_client flags any name containing "synthetic"; this page needs the SYNTHETIC prefix too."""
    built = []
    monkeypatch.setattr(ar, "from_env", lambda **kw: built.append(kw) or (ar.ScriptedModel.sweeping("overview"), None))
    _, web, d = _site(demo=False)
    conn = store.connect(Path(d) / "intake.db")
    fuels = store.add_client(conn, "Synthetic Fuels LLC", "test-runner")
    assert store.client(conn, fuels)["is_synthetic"] == 1            # the flag alone would have let it through
    assert ">AI analysis<" not in web.get(f"/demo/c/{_uid(d, fuels)}/overview").get_data(as_text=True)
    assert web.post(_url(d, fuels), data={"mode": "hybrid"}).status_code == 403
    assert built == [] and _runs(conn, fuels) == []


def test_an_owner_cannot_run_it(monkeypatch):
    routine = Spy(ar.ScriptedModel.sweeping("overview"))
    monkeypatch.setattr(ar, "from_env", lambda **kw: (routine, None))
    app, _, d = _site(demo=True)
    conn, practice, _ = _rooms(d)
    owner = app.test_client()
    owner.post("/login", data={"email": "owner@hollinscreek.example", "password": app.config["TIEOUT"].demo_owner_password})
    assert owner.get("/portal").status_code == 200                    # really signed in as the room's owner
    assert owner.post(_url(d, practice), data={"mode": "hybrid"}).status_code == 403
    assert routine.called == 0 and _runs(conn, practice) == []


def test_not_configured_says_what_to_set_and_runs_nothing(monkeypatch):
    def boom(**kw):
        raise RuntimeError("routine model not configured: set OPENWEIGHT_BASE_URL, OPENWEIGHT_API_KEY, OPENWEIGHT_MODEL")
    monkeypatch.setattr(ar, "from_env", boom)
    _, web, d = _site(demo=True)
    conn, practice, _ = _rooms(d)
    assert "AI analysis is off" in web.get(_url(d, practice)).get_data(as_text=True)
    r = web.post(_url(d, practice), data={"mode": "hybrid"})
    assert r.status_code == 200 and "AI analysis is off" in r.get_data(as_text=True)
    assert "OPENWEIGHT_API_KEY" in r.get_data(as_text=True)
    assert _runs(conn, practice) == []


def test_hybrid_run_on_the_room_shows_checks_steps_and_logs_it(monkeypatch):
    _, web, d = _site(demo=True)
    conn, practice, _ = _rooms(d)
    # A real figure from this room's own tie-out, as the tools report it.
    tie = agent_tools.dispatch(agent_tools.Session(conn, practice, demo.as_of()), "tie_out")
    revenue = next(y["revenue"]["value"] for y in tie["years"] if y["revenue"])
    routine = Spy(ar.ScriptedModel.sweeping("tie_out", "earnings", "list_issues", "readiness_score",
                                            text="Gathered."))
    strong = Spy(ar.ScriptedModel([ar.ModelResponse(
        text=f"Revenue was ${revenue:,.0f}. EBITDA was $987,654. Hollins is the seller.")]))
    monkeypatch.setattr(ar, "from_env", lambda **kw: (routine, strong))

    ready = web.get(_url(d, practice)).get_data(as_text=True)
    assert "Run AI analysis" in ready and 'data-busy=' in ready

    r = web.post(_url(d, practice), data={"mode": "hybrid"})
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert f"Revenue was ${revenue:,.0f}" in html                     # Claude's write-up is shown
    assert "1 unmatched" in html and "<mark>$987,654</mark>" in html   # the invented figure is flagged
    assert "1 of 2 dollar figures" in html
    assert "<mark>Hollins</mark>" in html                             # a room name in a blind write-up
    for tool in ("tie_out", "earnings", "list_issues", "readiness_score"):
        assert f"Called <code>{tool}</code>" in html                  # every step is listed
    assert "Claude · synthesis" in html
    # Claude saw the room's tool results, not a synthetic stand-in.
    _, seen = strong.inner.calls[0]
    assert any(m["role"] == "tool" and str(int(revenue)) in m["content"] for m in seen)

    (entry,) = _runs(conn, practice)
    assert entry["action"] == "run AI analysis"
    assert entry["detail"].startswith("hybrid (") and "stopped: done" in entry["detail"]
    assert "dollar figures matched 1/2" in entry["detail"] and "names flagged: 1" in entry["detail"]
    assert "Ran AI analysis" in web.get(f"/demo/c/{_uid(d, practice)}/activity").get_data(as_text=True)


def test_baseline_never_calls_claude(monkeypatch):
    routine = Spy(ar.ScriptedModel.sweeping("overview", text="Baseline summary."))
    strong = Spy(ar.ScriptedModel([ar.ModelResponse(text="should not run")]))
    monkeypatch.setattr(ar, "from_env", lambda **kw: (routine, strong))
    _, web, d = _site(demo=True)
    conn, practice, _ = _rooms(d)
    html = web.post(_url(d, practice), data={"mode": "baseline"}).get_data(as_text=True)
    assert "Baseline summary." in html and "Claude · synthesis" not in html
    assert routine.called and strong.called == 0
    assert _runs(conn, practice)[0]["detail"].startswith("baseline (")


def test_hybrid_is_unavailable_without_claude(monkeypatch):
    routine = ar.ScriptedModel.sweeping("overview", text="Alone.")
    monkeypatch.setattr(ar, "from_env", lambda **kw: (routine, None))
    _, web, d = _site(demo=True)
    conn, practice, _ = _rooms(d)
    page = web.get(_url(d, practice)).get_data(as_text=True)
    hybrid_input = page.split('value="hybrid"', 1)[1].split(">", 1)[0]
    assert "Claude isn't configured" in page and "disabled" in hybrid_input and "checked" not in hybrid_input
    web.post(_url(d, practice), data={"mode": "hybrid"})              # asks for hybrid anyway
    assert _runs(conn, practice)[0]["detail"].startswith("baseline (")


def test_the_page_asks_for_call_timeouts(monkeypatch):
    seen = {}

    def from_env(**kw):
        seen.update(kw)
        return ar.ScriptedModel.sweeping("overview"), None
    monkeypatch.setattr(ar, "from_env", from_env)
    _, web, d = _site(demo=True)
    _, practice, _ = _rooms(d)
    web.get(_url(d, practice))
    assert seen.get("timeout") and seen["timeout"] <= 30


def test_a_model_failure_is_shown_and_logged(monkeypatch):
    class Failing:
        def complete(self, system, messages, tools):
            raise RuntimeError("deepseek 402 Insufficient Balance")
    monkeypatch.setattr(ar, "from_env", lambda **kw: (Failing(), None))
    _, web, d = _site(demo=True)
    conn, practice, _ = _rooms(d)
    r = web.post(_url(d, practice), data={"mode": "baseline"})
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "didn't finish (RuntimeError)" in html and "Insufficient Balance" in html
    assert "Run again" in html                                       # the person can retry from the same page
    (entry,) = _runs(conn, practice)
    assert entry["action"] == "AI analysis failed" and "Insufficient Balance" in entry["detail"]


def test_a_hung_model_call_is_cut_off_and_logged(monkeypatch):
    """A socket timeout restarts whenever bytes arrive (DeepSeek sends keep-alive bytes while it
    waits), so the page puts a wall-clock limit on each call."""
    import threading
    from intake import web as web_mod
    release = threading.Event()

    class Hangs:
        def complete(self, system, messages, tools):
            release.wait(5)
            return ar.ModelResponse(text="too late")
    monkeypatch.setattr(ar, "from_env", lambda **kw: (Hangs(), None))
    monkeypatch.setattr(web_mod, "AGENT_CALL_TIMEOUT", 0.2)
    _, web, d = _site(demo=True)
    conn, practice, _ = _rooms(d)
    try:
        html = web.post(_url(d, practice), data={"mode": "baseline"}).get_data(as_text=True)
    finally:
        release.set()
    assert "didn't finish (TimeoutError)" in html and "longer than 0.2 seconds" in html
    assert _runs(conn, practice)[0]["action"] == "AI analysis failed"


def test_the_worst_case_run_ends_well_inside_the_server_timeout():
    """A request past gunicorn's --timeout kills the only worker and the whole site returns 502 (Dec 3, 2026)."""
    import re
    from intake import web as web_mod
    start = (REPO / "render-real-client.yaml").read_text(encoding="utf-8")
    server_timeout = int(re.search(r"--timeout (\d+)", start).group(1))
    worst = web_mod.AGENT_BUDGET + 2 * web_mod.AGENT_CALL_TIMEOUT   # last routine call + Claude's synthesis
    assert worst <= server_timeout - 30, (worst, server_timeout)
