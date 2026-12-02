"""The live smoke-test CLI (tools/intake/agent_router.py: run_selftest + main).

All offline: from_env is monkeypatched to hand back ScriptedModels, so these run
in CI with no API keys and no network. They pin the CLI's contract:
  * run_selftest drives the real synthetic session (demo.seed), gathers tool
    results, and hands them to the strong model for the synthesis
  * baseline (strong=None) returns the routine model's own last text
  * main exits 2 when keys are missing (a config gap, reported, not a crash)
  * main exits 0 on a working run and prints the tools called and the synthesis
  * --baseline runs the routine model alone (the strong model is never called)
  * main exits 1 when the live run raises (a bad key / unreachable host)
  * --json prints the full, JSON-serialisable RunResult

Run: python -m pytest tools/tests/test_agent_cli.py -q
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools")]

from intake import agent_router as ar  # noqa: E402


class _FailingModel:
    """A ModelClient whose complete() raises - stands in for a bad key or an
    unreachable host, without any network."""

    def complete(self, system, messages, tools):
        raise RuntimeError("simulated live failure (bad key / unreachable host)")


# --------------------------------------------------------------------------- #
# run_selftest
# --------------------------------------------------------------------------- #

def test_run_selftest_gathers_tools_and_synthesises():
    routine = ar.ScriptedModel.sweeping(
        "tie_out", "earnings", "list_issues", "readiness_score", text="(gathered)")
    strong = ar.ScriptedModel([ar.ModelResponse(text="SYNTHETIC SUMMARY")])
    result = ar.run_selftest(routine, strong)
    assert result.stopped == "done"
    assert result.tool_calls_made() == ["tie_out", "earnings", "list_issues", "readiness_score"]
    assert result.final_text == "SYNTHETIC SUMMARY"


def test_run_selftest_baseline_uses_routine_text():
    routine = ar.ScriptedModel.sweeping("overview", text="baseline summary")
    result = ar.run_selftest(routine, None)
    assert result.final_text == "baseline summary"


# --------------------------------------------------------------------------- #
# main()
# --------------------------------------------------------------------------- #

def test_main_reports_not_configured_when_keys_missing(monkeypatch, capsys):
    def boom():
        raise RuntimeError("routine model not configured: set OPENWEIGHT_BASE_URL, "
                           "OPENWEIGHT_API_KEY, OPENWEIGHT_MODEL")
    monkeypatch.setattr(ar, "from_env", boom)
    assert ar.main([]) == 2
    out = capsys.readouterr().out
    assert "Not configured" in out and "OPENWEIGHT" in out


def test_main_working_run_reports_tools_and_synthesis(monkeypatch, capsys):
    routine = ar.ScriptedModel.sweeping("tie_out", "readiness_score", text="(gathered)")
    strong = ar.ScriptedModel([ar.ModelResponse(text="SYNTHETIC SUMMARY")])
    monkeypatch.setattr(ar, "from_env", lambda: (routine, strong))
    assert ar.main([]) == 0
    out = capsys.readouterr().out
    assert "tie_out" in out and "readiness_score" in out
    assert "SYNTHETIC SUMMARY" in out


def test_main_baseline_flag_skips_the_strong_model(monkeypatch, capsys):
    routine = ar.ScriptedModel.sweeping("overview", text="baseline summary")
    # The strong model would raise if the loop ever called it; --baseline must not.
    monkeypatch.setattr(ar, "from_env", lambda: (routine, _FailingModel()))
    assert ar.main(["--baseline"]) == 0
    out = capsys.readouterr().out
    assert "baseline" in out and "baseline summary" in out


def test_main_returns_one_when_live_run_raises(monkeypatch, capsys):
    monkeypatch.setattr(ar, "from_env", lambda: (_FailingModel(), None))
    assert ar.main([]) == 1
    out = capsys.readouterr().out
    assert "Live run failed" in out


def test_main_json_flag_prints_serialisable_result(monkeypatch, capsys):
    routine = ar.ScriptedModel.sweeping("tie_out", text="(gathered)")
    strong = ar.ScriptedModel([ar.ModelResponse(text="SYNTHETIC SUMMARY")])
    monkeypatch.setattr(ar, "from_env", lambda: (routine, strong))
    assert ar.main(["--json"]) == 0
    out = capsys.readouterr().out
    payload = json.loads(out[out.index("{"):])   # skip the model/task header lines
    assert payload["final_text"] == "SYNTHETIC SUMMARY"
    assert payload["stopped"] == "done"
