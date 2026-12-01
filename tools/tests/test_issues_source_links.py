"""Issue findings link to the room's documents they name, and never to a shorter name inside a longer one."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from intake.issues import _source_docs  # noqa: E402


def _docs(*names):
    return [{"id": n, "original_name": name} for n, name in enumerate(names, 1)]


def test_each_named_document_is_linked_once_in_order():
    docs = _docs("lease.pdf", "QB export FINAL.xlsx")
    got = _source_docs('QB export FINAL.xlsx: "Total Income"; lease.pdf: "term ends"', docs)
    assert [d["name"] for d in got] == ["QB export FINAL.xlsx", "lease.pdf"]


def test_a_shorter_name_inside_a_longer_named_document_is_not_linked():
    """Review finding 2026-12-01: 'Inc lease.pdf' matched inside 'Smith, Inc lease.pdf'."""
    docs = _docs("Inc lease.pdf", "Smith, Inc lease.pdf", "FINAL.xlsx", "P&L 2024, FINAL.xlsx")
    assert [d["name"] for d in _source_docs('Smith, Inc lease.pdf: "x"', docs)] == ["Smith, Inc lease.pdf"]
    assert [d["name"] for d in _source_docs('P&L 2024, FINAL.xlsx: "y"', docs)] == ["P&L 2024, FINAL.xlsx"]


def test_names_joined_by_commas_each_link():
    docs = _docs("Sep 2025.pdf", "Oct 2025.pdf")
    assert [d["name"] for d in _source_docs("Sep 2025.pdf, Oct 2025.pdf", docs)] == ["Sep 2025.pdf", "Oct 2025.pdf"]
