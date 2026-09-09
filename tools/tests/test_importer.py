"""Completion test for the market-evidence importer.

Run:  python3 tools/tests/test_importer.py      (from the repo root)
  or: python3 -m pytest tools/tests -q

These are the tests that have to pass for the Sept 10 milestone to count as done.
Test 6 is the regression test for the first real defect this tool had.
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evidence_importer.extract import heuristic_extract          # noqa: E402
from evidence_importer.store import Store, dedupe_key            # noqa: E402
from evidence_importer import ingest                             # noqa: E402

SAMPLE = (
    "Acme Automation charges $49 per user per month for the Pro plan. "
    "The Enterprise tier starts at $1,200/mo with a $2.5K onboarding fee. "
    "In a 2025 case study, a customer reported saving 12 hours per week on invoice entry. "
    "Acme claims 38% of mid-market firms have adopted some form of document AI."
)

failures = []


def check(name, cond, detail=""):
    if cond:
        print(f"PASS  {name}")
    else:
        print(f"FAIL  {name}  {detail}")
        failures.append(name)


def test_1_extracts_claims():
    recs = heuristic_extract(SAMPLE, "Acme Automation")
    check("1. extracts at least 4 claims from the sample", len(recs) >= 4, f"got {len(recs)}")
    return recs


def test_2_every_record_has_verbatim(recs):
    ok = all(r["verbatim"] and r["verbatim"] in SAMPLE for r in recs)
    check("2. every record carries a verbatim excerpt present in the source", ok)


def test_3_store_rejects_unsourced():
    with tempfile.TemporaryDirectory() as d:
        with Store(Path(d) / "t.db") as s:
            sid = s.upsert_source(sha256="a" * 64, source_file="x.txt")
            try:
                s.add_evidence(kind="market", subject="X", claim="c", verbatim="   ",
                               source_id=sid, source_sha="a" * 64, extractor="test")
                check("3. store rejects a row with no verbatim excerpt", False, "insert allowed")
            except ValueError:
                check("3. store rejects a row with no verbatim excerpt", True)


def test_4_store_rejects_estimate_without_derivation():
    with tempfile.TemporaryDirectory() as d:
        with Store(Path(d) / "t.db") as s:
            sid = s.upsert_source(sha256="b" * 64, source_file="x.txt")
            try:
                s.add_evidence(kind="market", subject="X", claim="saves $10k",
                               verbatim="saves ten thousand", source_id=sid,
                               source_sha="b" * 64, extractor="test",
                               evidence_class="estimate")
                check("4. an estimate without a derivation is rejected", False, "insert allowed")
            except ValueError:
                check("4. an estimate without a derivation is rejected", True)


def test_5_reimport_is_idempotent():
    recs = heuristic_extract(SAMPLE, "Acme Automation")
    with tempfile.TemporaryDirectory() as d:
        with Store(Path(d) / "t.db") as s:
            sid = s.upsert_source(sha256="c" * 64, source_file="sample.txt")
            for _ in range(2):  # import the same source twice
                for r in recs:
                    s.add_evidence(
                        kind=r["kind"], subject=r["subject"], claim=r["claim"],
                        value_num=r["value_num"], value_unit=r["value_unit"],
                        verbatim=r["verbatim"], source_id=sid, source_sha="c" * 64,
                        extractor="heuristic:v1", confidence=r["confidence"],
                    )
            n = s.counts()["evidence"]
    check("5. re-importing the same source inserts no duplicates",
          n == len(recs), f"expected {len(recs)}, got {n}")


def test_6_regression_price_keeps_its_unit():
    """REGRESSION. First real defect: the money regex ended in \\s*, which swallowed the
    space before 'per user per month'. '$49 per user per month' parsed as a bare '$49' with
    unit 'USD' — a monthly per-seat price silently recorded as a one-time cost. Any pricing
    comparison built on that would have been wrong and would have looked fine.
    """
    recs = heuristic_extract("Acme charges $49 per user per month.", "Acme")
    hit = [r for r in recs if r["value_num"] == 49.0]
    check("6. REGRESSION: '$49 per user per month' keeps its /mo unit",
          bool(hit) and hit[0]["value_unit"] == "USD/mo",
          f"got {hit[0]['value_unit'] if hit else 'no record'}")


def test_7_dedupe_key_is_source_scoped():
    a = dedupe_key("price", "Acme", "price figure: $49", 49.0, "a" * 64)
    b = dedupe_key("price", "Acme", "price figure: $49", 49.0, "d" * 64)
    check("7. the same claim from a different source is a different row", a != b)


def test_8_ingest_roundtrip():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "notes.txt"
        p.write_text(SAMPLE, encoding="utf-8")
        src = ingest.from_file(p)
    check("8. file ingest returns text, a sha256, and a retrieval timestamp",
          src["text"] and len(src["sha256"]) == 64 and src["retrieved_at"])


def test_9_synthetic_source_cannot_be_stored_as_real():
    """Test/demo material must never land in the store labelled as real evidence.
    A SYNTHETIC_-prefixed filename forces evidence_class='synthetic' end to end.
    """
    import subprocess

    repo = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "SYNTHETIC_prices.txt"
        src.write_text("Widgets cost $77 per month.", encoding="utf-8")
        db, csv_out = Path(d) / "t.db", Path(d) / "t.csv"
        env = dict(os.environ, PYTHONPATH=str(repo / "tools"))
        subprocess.run(
            [sys.executable, "-m", "evidence_importer", "--db", str(db), "--csv", str(csv_out),
             "import", "--file", str(src), "--subject", "Widget Co"],
            check=True, capture_output=True, env=env, cwd=str(repo),
        )
        with Store(db) as s:
            classes = {r["evidence_class"] for r in s.rows()}
    check("9. a SYNTHETIC_ source is stored as synthetic, never as real evidence",
          classes == {"synthetic"}, f"got {classes}")


if __name__ == "__main__":
    print("Market-evidence importer — completion test\n")
    recs = test_1_extracts_claims()
    test_2_every_record_has_verbatim(recs)
    test_3_store_rejects_unsourced()
    test_4_store_rejects_estimate_without_derivation()
    test_5_reimport_is_idempotent()
    test_6_regression_price_keeps_its_unit()
    test_7_dedupe_key_is_source_scoped()
    test_8_ingest_roundtrip()
    test_9_synthetic_source_cannot_be_stored_as_real()
    print(f"\n{'ALL TESTS PASSED' if not failures else 'FAILURES: ' + ', '.join(failures)}")
    raise SystemExit(1 if failures else 0)
