"""The hybrid model router (tools/intake/agent_router.py).

All offline: a ScriptedModel stands in for the real models, so these run in CI
with no API keys and no network. They pin the loop's contract:
  * routine model calls tools, results are fed back, loop continues
  * the tool results in the transcript are exactly what dispatch returns (no
    fabrication path - the models never see a number the tools didn't produce)
  * hybrid handoff: the strong model receives the gathered tool results
  * baseline (single model) vs hybrid is a config, not a code change
  * the step budget stops a runaway loop
  * an unknown tool call is surfaced as data, not raised
  * the run record is JSON-serialisable (a visible workflow history)
  * from_env refuses to build a half-configured agent

Run: python -m pytest tools/tests/test_agent_router.py -q
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools")]

from intake import agent_router as ar  # noqa: E402
from intake import agent_tools, ai_assist, demo, store  # noqa: E402


@pytest.fixture
def session(tmp_path):
    conn = store.connect(tmp_path / "intake.db")
    cid = demo.seed(conn)
    return agent_tools.Session(conn=conn, client_id=cid, as_of=demo.as_of())


def test_routine_loop_calls_tools_and_feeds_results_back(session):
    routine = ar.ScriptedModel.sweeping("tie_out", "earnings", text="done")
    result = ar.AgentRouter(session, routine, strong_model=None).run("Prepare this business.")
    assert result.stopped == "done"
    assert result.tool_calls_made() == ["tie_out", "earnings"]
    assert result.final_text == "done"


def test_transcript_tool_results_match_dispatch_exactly(session):
    routine = ar.ScriptedModel.sweeping("tie_out", text="done")
    result = ar.AgentRouter(session, routine, strong_model=None).run("go")
    recorded = next(r for s in result.steps for r in s.tool_results)["result"]
    assert recorded == agent_tools.dispatch(session, "tie_out", {})  # same source of truth


def test_hybrid_handoff_gives_strong_the_tool_results(session):
    routine = ar.ScriptedModel([
        ar.ModelResponse(tool_calls=[ar.ToolCall("c0", "tie_out")]),
        ar.ModelResponse(text="gathered"),
    ])
    strong = ar.ScriptedModel([ar.ModelResponse(text="FINAL SYNTHESIS")])
    result = ar.AgentRouter(session, routine, strong_model=strong).run("go")
    assert result.final_text == "FINAL SYNTHESIS"
    assert result.steps[-1].model == "strong"
    # the strong model's view must contain the tool result the routine model gathered
    _, messages_seen = strong.calls[0]
    tool_msgs = [m for m in messages_seen if m["role"] == "tool"]
    assert tool_msgs and tool_msgs[0]["name"] == "tie_out"


def test_baseline_single_model_needs_no_strong(session):
    routine = ar.ScriptedModel.sweeping("overview", text="baseline summary")
    result = ar.AgentRouter(session, routine, strong_model=None).run("go")
    assert result.final_text == "baseline summary"
    assert all(s.model == "routine" for s in result.steps)


def test_step_budget_stops_a_runaway_loop(session):
    class AlwaysCalls:
        def complete(self, system, messages, tools):
            return ar.ModelResponse(tool_calls=[ar.ToolCall("c", "overview")])

    result = ar.AgentRouter(session, AlwaysCalls(), strong_model=None, max_steps=3).run("go")
    assert result.stopped == "max_steps"
    assert len(result.steps) == 3


def test_unknown_tool_call_is_surfaced_not_raised(session):
    routine = ar.ScriptedModel([
        ar.ModelResponse(tool_calls=[ar.ToolCall("c0", "not_a_tool")]),
        ar.ModelResponse(text="done"),
    ])
    result = ar.AgentRouter(session, routine, strong_model=None).run("go")
    bad = next(r for s in result.steps for r in s.tool_results)["result"]
    assert bad["error"] == "unknown_tool"
    assert result.final_text == "done"


def test_run_result_is_json_serialisable(session):
    routine = ar.ScriptedModel.sweeping("tie_out", "list_issues", text="ok")
    result = ar.AgentRouter(session, routine, strong_model=None).run("go")
    json.dumps(result.to_dict())


def test_router_offers_tools_in_anthropic_flavor(session):
    router = ar.AgentRouter(session, ar.ScriptedModel([]), strong_model=None)
    assert router.tool_specs == agent_tools.specs("anthropic")


def test_from_env_requires_the_routine_model(monkeypatch):
    monkeypatch.setattr(ai_assist, "_load_env", lambda: None)
    for var in ("OPENWEIGHT_BASE_URL", "OPENWEIGHT_API_KEY", "OPENWEIGHT_MODEL"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(RuntimeError):
        ar.from_env()


def test_from_env_builds_hybrid_when_both_configured(monkeypatch):
    monkeypatch.setattr(ai_assist, "_load_env", lambda: None)
    monkeypatch.setenv("OPENWEIGHT_BASE_URL", "https://api.deepseek.com/v1")
    monkeypatch.setenv("OPENWEIGHT_API_KEY", "sk-test")
    monkeypatch.setenv("OPENWEIGHT_MODEL", "deepseek-chat")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    routine, strong = ar.from_env()
    assert isinstance(routine, ar.OpenAICompatibleModel)
    assert isinstance(strong, ar.AnthropicModel)


# --------------------------------------------------------------------------- #
# Run controls for callers with a hard time limit (the staff AI analysis page)
# --------------------------------------------------------------------------- #

def test_time_budget_stops_the_loop_and_strong_still_writes(session, monkeypatch):
    from types import SimpleNamespace
    clock = {"t": 0.0}
    monkeypatch.setattr(ar, "time", SimpleNamespace(monotonic=lambda: clock["t"]))

    class SlowCaller:                       # every routine call "takes" 50 s and asks for another tool
        def complete(self, system, messages, tools):
            clock["t"] += 50
            return ar.ModelResponse(tool_calls=[ar.ToolCall("c", "overview")])

    strong = ar.ScriptedModel([ar.ModelResponse(text="written from what was gathered")])
    result = ar.AgentRouter(session, SlowCaller(), strong_model=strong, max_steps=8).run("go", time_budget=45)
    assert result.stopped == "time_budget"
    assert [s.model for s in result.steps] == ["routine", "strong"]   # one routine call, then synthesis
    assert result.final_text == "written from what was gathered"
    assert result.elapsed == 50
    assert result.to_dict()["elapsed"] == 50


def test_no_time_budget_keeps_the_old_behaviour(session):
    routine = ar.ScriptedModel.sweeping("overview", text="done")
    result = ar.AgentRouter(session, routine, strong_model=None).run("go")
    assert result.stopped == "done" and result.elapsed >= 0


def test_from_env_timeout_reaches_both_clients(monkeypatch):
    monkeypatch.setattr(ai_assist, "_load_env", lambda: None)
    monkeypatch.setenv("OPENWEIGHT_BASE_URL", "https://api.deepseek.com/v1")
    monkeypatch.setenv("OPENWEIGHT_API_KEY", "sk-test")
    monkeypatch.setenv("OPENWEIGHT_MODEL", "deepseek-chat")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    routine, strong = ar.from_env(timeout=30)
    assert routine.timeout == 30 and strong.timeout == 30
    routine, strong = ar.from_env()                 # CLI / self-test: adapter defaults unchanged
    assert routine.timeout == 60 and strong.timeout is None


def test_a_timed_anthropic_client_does_not_retry(monkeypatch):
    import anthropic
    seen = {}
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: seen.update(kw) or object())
    ar.AnthropicModel("claude-sonnet-5-5", timeout=30)._ensure()
    assert seen == {"timeout": 30, "max_retries": 0}


# --------------------------------------------------------------------------- #
# check_figures: every dollar amount in the write-up should come from a tool
# --------------------------------------------------------------------------- #

def _run_with(text: str, tool_result: dict) -> "ar.RunResult":
    return ar.RunResult(text, [ar.Step("routine", None, [{"name": "t", "arguments": {}}],
                                       [{"name": "t", "result": tool_result}])], "done")


def test_figures_from_tools_match_at_the_precision_written():
    tools = {"revenue": {"value": 1157750.0, "source": "taxes 2024 final.pdf: Gross receipts 1,157,750"},
             "diff": -12650, "deposits": 96325.4}
    text = ("Revenue was $1,157,750 per the return ($1.16 million), a gap of -$12,650 to the P&L. "
            "Deposits were $96,325 (about $96k, or $96,300).")
    assert ar.check_figures(_run_with(text, tools)) == {"checked": 6, "matched": 6, "unmatched": []}


def test_an_invented_figure_is_flagged():
    tools = {"sde": 212400}
    got = ar.check_figures(_run_with("SDE was $212,400 and EBITDA $250,000.", tools))
    assert got == {"checked": 2, "matched": 1, "unmatched": ["$250,000"]}


def test_a_round_number_far_from_the_tool_value_is_not_a_match():
    tools = {"revenue": 1157750}
    got = ar.check_figures(_run_with("Revenue is about $1M, or $1,000,000.", tools))
    assert got["unmatched"] == ["$1M", "$1,000,000"]


def test_amounts_quoted_inside_tool_strings_count():
    tools = {"detail": "The 2024 P&L shows $1,145,100 but the return says $1,157,750."}
    assert ar.check_figures(_run_with("The P&L shows $1,145,100.", tools))["unmatched"] == []


def test_no_dollar_figures_and_zero_amounts():
    assert ar.check_figures(_run_with("Readiness is 62 of 100 (ESTIMATE).", {"score": 62})) == \
        {"checked": 0, "matched": 0, "unmatched": []}
    assert ar.check_figures(_run_with("No debt: $0.", {}))["checked"] == 0
    assert ar.check_figures(ar.RunResult(None, [], "done"))["checked"] == 0


def test_check_figures_survives_absurd_amounts():
    """A degenerate write-up must not crash the page (a 500) and lose the run's log entry."""
    got = ar.check_figures(_run_with("$" + "9" * 400 + " and $0." + "0" * 400 + "1 and $1." + "5" * 400 + " million", {}))
    assert got["checked"] == 2 and got["matched"] == 0           # the underflow-to-zero amount carries no claim
    assert all(len(f) <= 40 for f in got["unmatched"])


def test_check_figures_reads_billions_negatives_and_small_amounts_strictly():
    tools = {"diff": -12650, "value": 1.2e9, "count": 6}
    got = ar.check_figures(_run_with("A gap of $-12,650 on $1.2 billion ($1.2bn). Fee $5.", tools))
    assert got == {"checked": 4, "matched": 3, "unmatched": ["$5"]}   # $5 is not "close enough" to a count of 6


# --------------------------------------------------------------------------- #
# Deadline: a wall-clock limit per model call
# --------------------------------------------------------------------------- #

def test_deadline_passes_answers_and_errors_through():
    assert ar.Deadline(ar.ScriptedModel([ar.ModelResponse(text="hi")]), 5).complete("s", [], []).text == "hi"

    class Broken:
        def complete(self, system, messages, tools):
            raise ValueError("bad key")
    with pytest.raises(ValueError, match="bad key"):
        ar.Deadline(Broken(), 5).complete("s", [], [])


def test_deadline_cuts_off_a_call_that_never_ends():
    import threading
    import time as _time
    release = threading.Event()

    class Hangs:
        def complete(self, system, messages, tools):
            release.wait(5)
            return ar.ModelResponse(text="late")
    started = _time.monotonic()
    try:
        with pytest.raises(TimeoutError):
            ar.Deadline(Hangs(), 0.2).complete("s", [], [])
    finally:
        release.set()
    assert _time.monotonic() - started < 2
