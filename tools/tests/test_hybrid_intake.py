"""Hybrid document sort in the intake pipeline (pipeline.process + ai_assist).

All offline: the routine (open-weight) model and Claude are both stubs, so these
run in CI with no keys and no network. They pin the hybrid contract:
  * the cheap routine model sorts first; a confident, quote-verified answer is used
    and recorded as sorted_by="routine"
  * when the routine model can't place it (type "other", bad JSON, or a quote that
    isn't in the document), Claude is asked and used (sorted_by="claude")
  * when neither can verifiably place it, the file is left for a person (sorted_by
    stays "rules", needs_human=1) - no model can invent a type
  * the routine model, like Claude, only ever sees REDACTED text

Run: python -m pytest tools/tests/test_hybrid_intake.py -q
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools")]

from intake import agent_router as ar  # noqa: E402
from intake import pipeline, store  # noqa: E402

# A file the rule classifier can't place (no tell-tale phrases), so the AI path runs.
# The SSN is there to prove redaction happens before any model sees the text.
RAW = ("SYNTHETIC delivery note. Owner SSN 123-45-6789. "
       "The blue widget was delivered on time to the yard.").encode()


class _FakeRoutine:
    """Stands in for the OpenAI-compatible routine client; records what it was sent."""

    def __init__(self, reply: str):
        self.reply, self.sent = reply, []

    def complete(self, system, messages, tools):
        self.sent.append(messages[0]["text"])
        return ar.ModelResponse(text=self.reply)


class _FakeClaude:
    """Stands in for anthropic.Anthropic(); records what it was sent."""

    def __init__(self, reply: str):
        self.reply, self.sent = reply, []
        self.messages = self

    def create(self, **kw):
        self.sent.append(kw["messages"][0]["content"])
        return type("M", (), {"content": [type("B", (), {"text": self.reply})()]})()


def _run(routine=None, claude=None, name="SYNTHETIC_note.txt", allow_routine_model=True):
    with tempfile.TemporaryDirectory() as d:
        conn = store.connect(Path(d) / "t.db")
        cid = store.add_client(conn, "SYNTHETIC hybrid test", "test-runner")
        pipeline.process(conn, cid, name, RAW, "test-runner",
                         use_ai=True, ai_client=claude, routine_client=routine,
                         allow_routine_model=allow_routine_model)
        docs = store.documents(conn, cid)
        conn.close()
    return docs[0]


_GOOD = '{{"doc_type": "contract", "years": [2023], "months": [], "quote": "{q}", "reason": "r"}}'


def test_routine_confident_answer_is_used():
    routine = _FakeRoutine(_GOOD.format(q="blue widget was delivered"))
    claude = _FakeClaude(_GOOD.format(q="blue widget was delivered"))
    doc = _run(routine=routine, claude=claude)
    assert doc["sorted_by"] == "routine" and doc["doc_type"] == "contract"
    # Claude was never needed, so it was never called.
    assert claude.sent == []


def test_routine_sees_only_redacted_text():
    routine = _FakeRoutine(_GOOD.format(q="blue widget was delivered"))
    _run(routine=routine, claude=_FakeClaude("{}"))
    assert routine.sent and "123-45-6789" not in routine.sent[0]


def test_escalates_to_claude_when_routine_returns_other():
    routine = _FakeRoutine('{"doc_type": "other", "years": [], "months": [], '
                           '"quote": "blue widget was delivered", "reason": "unsure"}')
    claude = _FakeClaude(_GOOD.format(q="blue widget was delivered"))
    doc = _run(routine=routine, claude=claude)
    assert doc["sorted_by"] == "claude" and doc["doc_type"] == "contract"
    assert claude.sent  # Claude was asked


def test_escalates_to_claude_when_routine_quote_is_not_in_the_document():
    routine = _FakeRoutine(_GOOD.format(q="a phrase that is not in the document"))
    claude = _FakeClaude(_GOOD.format(q="blue widget was delivered"))
    doc = _run(routine=routine, claude=claude)
    assert doc["sorted_by"] == "claude" and doc["doc_type"] == "contract"


def test_unverifiable_from_both_leaves_it_for_a_person():
    bad = '{"doc_type": "contract", "years": [], "months": [], ' \
          '"quote": "not in the document at all", "reason": "made up"}'
    doc = _run(routine=_FakeRoutine(bad), claude=_FakeClaude(bad))
    assert doc["sorted_by"] == "rules" and doc["needs_human"] == 1


def test_when_routine_is_disallowed_it_skips_straight_to_claude():
    routine = _FakeRoutine(_GOOD.format(q="blue widget was delivered"))
    claude = _FakeClaude(_GOOD.format(q="blue widget was delivered"))
    doc = _run(routine=routine, claude=claude, allow_routine_model=False)
    assert doc["sorted_by"] == "claude" and doc["doc_type"] == "contract"
    assert routine.sent == []
    assert claude.sent
