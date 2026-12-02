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
