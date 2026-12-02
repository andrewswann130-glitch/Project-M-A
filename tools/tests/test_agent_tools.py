"""The agent tool layer (tools/intake/agent_tools.py).

These tests pin the contract the hybrid model router depends on:
  * tools agree with the deterministic pipeline (no second source of truth),
  * every figure a tool returns carries its source receipt,
  * estimates stay labelled,
  * nothing leaks a document's raw text,
  * every tool result is JSON-serialisable and dispatch never raises.

Run: python -m pytest tools/tests/test_agent_tools.py -q
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools")]

from intake import agent_tools, analysis, demo, store  # noqa: E402


@pytest.fixture
def session(tmp_path):
    conn = store.connect(tmp_path / "intake.db")
    cid = demo.seed(conn)
    return agent_tools.Session(conn=conn, client_id=cid, as_of=demo.as_of())


# --- the registry itself ------------------------------------------------------

def test_specs_are_wellformed_and_unique():
    anthropic = agent_tools.specs("anthropic")
    names = [s["name"] for s in anthropic]
    assert names == sorted(set(names), key=names.index)  # no duplicates
    assert len(names) == len(set(names))
    for s in anthropic:
        assert s["name"] and s["description"] and s["description"].strip()
        assert s["input_schema"]["type"] == "object"


def test_openai_flavor_wraps_each_tool_as_a_function():
    openai = agent_tools.specs("openai")
    assert {s["function"]["name"] for s in openai} == {t.name for t in agent_tools.TOOLS}
    assert all(s["type"] == "function" and "parameters" in s["function"] for s in openai)


def test_unknown_flavor_is_rejected():
    with pytest.raises(ValueError):
        agent_tools.specs("llama")


def test_every_declared_tool_dispatches(session):
    for spec in agent_tools.specs("anthropic"):
        out = agent_tools.dispatch(session, spec["name"], {})
        assert isinstance(out, dict) and "error" not in out, spec["name"]


def test_dispatch_unknown_tool_returns_error_not_raises(session):
    out = agent_tools.dispatch(session, "definitely_not_a_tool", {})
    assert out["error"] == "unknown_tool"
    assert "overview" in out["available"]


# --- agreement with the pipeline (one source of truth) ------------------------

def test_tie_out_matches_the_pipeline(session):
    a = analysis.run(session.conn, session.client_id, session.as_of)
    tool = agent_tools.dispatch(session, "tie_out", {})
    pipe = {r["year"]: r for r in a["tie"]["years"]}
    assert [y["year"] for y in tool["years"]] == list(pipe)
    for y in tool["years"]:
        row = pipe[y["year"]]
        assert y["status"] == row["status"]
        assert y["full_year"] == row["full_year"]
        if row["revenue"] is not None:
            assert y["revenue"]["value"] == row["revenue"].value


def test_earnings_and_value_match_the_pipeline(session):
    a = analysis.run(session.conn, session.client_id, session.as_of)
    earn = agent_tools.dispatch(session, "earnings", {})
    assert earn["latest_year"] == a["latest"]
    for row in earn["years"]:
        assert row["sde"] == a["sde"][row["year"]]["sde"]

    val = agent_tools.dispatch(session, "value_estimate", {})
    if a["value"]:
        assert val["point"] == a["value"]["point"]
        assert val["likely_low"] == a["value"]["likely_low"]
        assert val["likely_high"] == a["value"]["likely_high"]


def test_readiness_matches_the_pipeline(session):
    a = analysis.run(session.conn, session.client_id, session.as_of)
    r = agent_tools.dispatch(session, "readiness_score", {})
    assert r["score"] == a["readiness"]["score"]
    assert r["label"] == a["readiness"]["label"]


# --- the receipts rule: no unsourced number crosses the boundary --------------

def test_every_tie_out_figure_has_a_source(session):
    out = agent_tools.dispatch(session, "tie_out", {})
    for year in out["years"]:
        for key in ("revenue", "tax_return_revenue"):
            fig = year[key]
            if fig is not None:
                assert fig["source"].strip(), (year["year"], key)
        for v in year["pnl_versions"]:
            if v["revenue"] is not None:
                assert v["revenue"]["source"].strip()


def test_every_counted_addback_has_a_source(session):
    out = agent_tools.dispatch(session, "addback_candidates", {})
    for c in out["candidates"]:
        if c["counts_toward_sde"]:
            assert c["source"].strip(), c["label"]


def test_net_income_figures_carry_their_source(session):
    out = agent_tools.dispatch(session, "earnings", {})
    for row in out["years"]:
        assert row["net_income"] is not None
        assert row["net_income"]["source"].strip()


# --- estimates stay labelled --------------------------------------------------

def test_value_and_readiness_are_labelled_estimate(session):
    assert agent_tools.dispatch(session, "value_estimate", {})["estimate"] is True
    assert agent_tools.dispatch(session, "readiness_score", {})["estimate"] is True
    ov = agent_tools.dispatch(session, "overview", {})
    assert ov["readiness"]["estimate"] is True
    if ov["value_range"] is not None:
        assert ov["value_range"]["estimate"] is True


# --- safety: JSON-clean, and no raw document text leaks -----------------------

def test_all_results_are_json_serialisable(session):
    for spec in agent_tools.specs("anthropic"):
        out = agent_tools.dispatch(session, spec["name"], {})
        json.dumps(out)  # raises if a Figure/dataclass/date leaked through


def test_no_tool_dumps_a_documents_full_text(session):
    docs = store.documents(session.conn, session.client_id)
    bodies = [d["redacted_text"] for d in docs if (d.get("redacted_text") or "").strip()]
    assert bodies  # the demo room has documents with text
    for spec in agent_tools.specs("anthropic"):
        blob = json.dumps(agent_tools.dispatch(session, spec["name"], {}))
        for body in bodies:
            assert body not in blob, spec["name"]  # receipts are single lines, not whole files


def test_session_caches_one_pipeline_run(session, monkeypatch):
    calls = {"n": 0}
    real = analysis.run

    def counted(*args, **kwargs):
        calls["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(agent_tools.analysis, "run", counted)
    agent_tools.dispatch(session, "overview", {})
    agent_tools.dispatch(session, "tie_out", {})
    agent_tools.dispatch(session, "readiness_score", {})
    assert calls["n"] == 1  # one run served every tool this turn
