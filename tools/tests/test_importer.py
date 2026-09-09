"""Completion test for the market-evidence importer.

Run:  python3 tools/tests/test_importer.py      (from the repo root)
  or: python3 -m pytest tools/tests -q

These are the tests that have to pass for the Sept 10 milestone to count as done.
Tests 6, 10 and 11 are regression tests, each one left behind by a real defect.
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
    """Print a result AND assert it.

    The assert is what makes `python3 -m pytest tools/tests -q` meaningful: without it
    pytest reported every test as passing no matter what check() was handed.
    """
    if cond:
        print(f"PASS  {name}")
    else:
        print(f"FAIL  {name}  {detail}")
        failures.append(name)
    assert cond, f"{name}  {detail}"


def test_1_extracts_claims():
    recs = heuristic_extract(SAMPLE, "Acme Automation")
    check("1. extracts at least 4 claims from the sample", len(recs) >= 4, f"got {len(recs)}")


def test_2_every_record_has_verbatim():
    recs = heuristic_extract(SAMPLE, "Acme Automation")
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


def test_10_regression_recurrence_spelled_other_ways():
    """REGRESSION. Same defect class as test 6, found on our own reference document.

    The course syllabus says "$20 a month ChatGPT". PER_UNIT only knew "/mo" and
    "per month", so that row was stored as a one-time $20 (unit "USD") instead of
    "USD/mo" — a recurring cost recorded as a one-off, which is the exact error that
    would quietly understate a cost line in the financial model.
    """
    cases = [
        ("ChatGPT is $20 a month.", 20.0, "USD/mo"),
        ("The plan is $99 monthly.", 99.0, "USD/mo"),
        ("It runs $1,200 annually.", 1200.0, "USD/yr"),
        ("Redwood saved 12 hours a week.", 12.0, "hours/wk"),
    ]
    bad = []
    for text, num, want in cases:
        hit = [r for r in heuristic_extract(text, "X") if r["value_num"] == num]
        got = hit[0]["value_unit"] if hit else "no record"
        if got != want:
            bad.append(f"{text!r} -> {got}, wanted {want}")
    check("10. REGRESSION: 'a month' / 'monthly' / 'annually' keep their recurrence",
          not bad, "; ".join(bad))


def test_11_regression_magnitude_suffix_must_stand_alone():
    """REGRESSION, found while fixing test 10's defect.

    _to_number read the trailing magnitude suffix as [KkMm]? with no boundary, so the
    "m" of "monthly" was read as the millions multiplier: "$99 monthly" became
    $99,000,000. A real "$2.5K" must still parse as 2500.
    """
    from evidence_importer.extract import _to_number  # noqa: PLC0415
    check("11. REGRESSION: '$99 monthly' is 99, not 99 million",
          _to_number("$99 monthly") == 99.0, f"got {_to_number('$99 monthly')}")
    check("11b. a real magnitude suffix still parses ($2.5K -> 2500)",
          _to_number("$2.5K") == 2500.0, f"got {_to_number('$2.5K')}")


def test_12_provenance_path_is_portable():
    """REGRESSION. source_file used to be str(p.resolve()) — an absolute path naming a
    location on whichever machine ran the import. A teammate checking the repo out
    somewhere else could not resolve the provenance of any row, which defeats the point
    of storing it. Files inside the repo are now recorded repo-relative; files outside it
    keep their absolute path, because there is nothing portable to say about them.
    """
    repo = ingest.repo_root()
    inside = repo / "evidence" / "samples" / "SYNTHETIC_sample_pricing_page.txt"
    got_inside = ingest.from_file(inside)["source_file"]
    with tempfile.TemporaryDirectory() as d:
        outside = Path(d) / "elsewhere.txt"
        outside.write_text("Widgets cost $5 a month.", encoding="utf-8")
        got_outside = ingest.from_file(outside)["source_file"]
    check("12. REGRESSION: provenance inside the repo is stored repo-relative",
          got_inside == "evidence/samples/SYNTHETIC_sample_pricing_page.txt",
          f"got {got_inside!r}")
    check("12b. a file outside the repo keeps its absolute path",
          Path(got_outside).is_absolute(), f"got {got_outside!r}")


if __name__ == "__main__":
    print("Market-evidence importer — completion test\n")
    for fn in (test_1_extracts_claims,
               test_2_every_record_has_verbatim,
               test_3_store_rejects_unsourced,
               test_4_store_rejects_estimate_without_derivation,
               test_5_reimport_is_idempotent,
               test_6_regression_price_keeps_its_unit,
               test_7_dedupe_key_is_source_scoped,
               test_8_ingest_roundtrip,
               test_9_synthetic_source_cannot_be_stored_as_real,
               test_10_regression_recurrence_spelled_other_ways,
               test_11_regression_magnitude_suffix_must_stand_alone,
               test_12_provenance_path_is_portable):
        try:
            fn()
        except AssertionError:
            pass  # check() already printed and recorded it; run the rest anyway
    print(f"\n{'ALL TESTS PASSED' if not failures else 'FAILURES: ' + ', '.join(failures)}")
    raise SystemExit(1 if failures else 0)
