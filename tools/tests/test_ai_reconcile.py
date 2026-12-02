"""The AI reconciliation engine: Claude's figures are grounded, and a fabricated one is caught.

No live API: a stub client returns a canned reconciliation (including one hallucinated figure
whose quote is in no document), and we assert the engine verifies the real ones and flags the fake.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools")]

from intake import ai_reconcile  # noqa: E402


class _StubClient:
    """Mimics anthropic.Anthropic(): client.messages.create(...).content[0].text."""
    def __init__(self, payload: dict):
        text = json.dumps(payload)
        self.messages = SimpleNamespace(create=lambda **kw: SimpleNamespace(
            content=[SimpleNamespace(text=text)]))


DOCS = [
    {"id": 1, "original_name": "QB export FINAL.xlsx", "doc_type": "pnl",
     "redacted_text": "Profit and Loss  January - December 2024\nTotal Income 1,145,100\nNet 300,000"},
    {"id": 2, "original_name": "QB export (1).xlsx", "doc_type": "pnl",
     "redacted_text": "Profit and Loss  Jan - Dec 2024\nTotal Income 1,157,750\nNet 305,000"},
    {"id": 3, "original_name": "taxes 2024 final.pdf", "doc_type": "tax_return",
     "redacted_text": "Form 1120S 2024\nGross receipts or sales 1,157,750"},
]

# What the model "returned": two real rows (both quotes present in the docs) and one fabricated
# row whose quote appears in no document.
MODEL_REPLY = {
    "rows": [
        {"year": 2024, "source": "QB export FINAL.xlsx", "pnl": 1145100,
         "pnl_quote": "Total Income 1,145,100", "tax": 1157750,
         "tax_doc": "taxes 2024 final.pdf", "tax_quote": "Gross receipts or sales 1,157,750"},
        {"year": 2024, "source": "QB export (1).xlsx", "pnl": 1157750,
         "pnl_quote": "Total Income 1,157,750", "tax": 1157750,
         "tax_doc": "taxes 2024 final.pdf", "tax_quote": "Gross receipts or sales 1,157,750"},
        {"year": 2025, "source": "QB export FINAL.xlsx", "pnl": 2000000,
         "pnl_quote": "Total Income 2,000,000", "tax": None, "tax_doc": None, "tax_quote": None},
    ],
    "bank": [],
    "issues": [{"title": "Two 'final' 2024 P&Ls disagree", "why": "One ties to the return, one does not.",
                "severity": "high", "doc": "QB export FINAL.xlsx", "quote": "Total Income 1,145,100"}],
}


def _run():
    return ai_reconcile.reconcile(DOCS, client=_StubClient(MODEL_REPLY))


def test_the_real_discrepancy_is_found_and_grounded():
    out = _run()
    bad = next(r for r in out["rows"] if r["source"] == "QB export FINAL.xlsx" and r["year"] == 2024)
    assert bad["diff"] == -12650 and bad["cls"] == "bad"
    assert bad["pnl_cite"]["verified"] and bad["tax_cite"]["verified"]      # both figures trace to a document

    ok = next(r for r in out["rows"] if r["source"] == "QB export (1).xlsx")
    assert ok["diff"] == 0 and ok["cls"] == "ok"


def test_a_fabricated_figure_is_flagged_not_trusted():
    out = _run()
    fake = next(r for r in out["rows"] if r["year"] == 2025)
    # The model quoted "Total Income 2,000,000", which is in no document: the engine must not trust it.
    assert fake["pnl_cite"]["verified"] is False
    assert out["grounding"]["unverified"] >= 1


def test_issues_carry_a_grounded_citation():
    out = _run()
    assert out["issues"] and out["issues"][0]["cite"]["verified"]


def test_a_figure_quoted_with_commas_still_matches_a_comma_less_document():
    # The real extracts write "1145100"; a model tends to quote "1,145,100". Same figure.
    docs = [{"id": 1, "original_name": "P and L.xlsx", "doc_type": "pnl",
             "redacted_text": "Profit and Loss 2024\nTotal Income | 1145100"}]
    reply = {"rows": [{"year": 2024, "source": "P and L.xlsx", "pnl": 1145100,
                       "pnl_quote": "Total Income 1,145,100", "tax": None, "tax_doc": None, "tax_quote": None}],
             "bank": [], "issues": []}
    out = ai_reconcile.reconcile(docs, client=_StubClient(reply))
    assert out["rows"][0]["pnl_cite"]["verified"] is True


def test_a_leading_thinking_block_is_skipped():
    # Sonnet 5.5 returns a thinking block before the text block; the engine must read the text one.
    text = json.dumps({"rows": [{"year": 2024, "source": "P.xlsx", "pnl": 100, "pnl_quote": "Total 100",
                                  "tax": None, "tax_doc": None, "tax_quote": None}], "bank": [], "issues": []})
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: SimpleNamespace(
        content=[SimpleNamespace(type="thinking"), SimpleNamespace(text=text)])))
    out = ai_reconcile.reconcile([{"id": 1, "original_name": "P.xlsx", "doc_type": "pnl", "redacted_text": "Total 100"}],
                                 client=client)
    assert out["note"] == "ok" and out["rows"][0]["pnl"] == 100


def test_no_api_key_returns_empty_not_an_error(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(ai_reconcile, "available", lambda: False)
    out = ai_reconcile.reconcile(DOCS, client=None)
    assert out["rows"] == [] and out["note"] == "no API key"
