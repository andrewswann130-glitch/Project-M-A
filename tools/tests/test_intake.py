"""Tests for the intake engine (tools/intake/) and the Streamlit page (app/intake.py).

Run:  .venv\\Scripts\\python.exe tools\\tests\\test_intake.py     (or double-click run_intake_tests.bat)
  or: python3 -m pytest tools/tests -q

Tests 1-5 run all 25 SYNTHETIC Hollins Creek practice files through the real pipeline and
compare every result to practice/SYNTHETIC_Hollins_Creek_Lawn_answer_key.json.
Tests P-a, P-b, P-c do the same for the Pruitt Heating & Air practice files. Those files
aren't in the repo yet (README "Missing from this folder"), so the P tests SKIP until they
are. Put them in a folder with "pruitt" in its name, with an answer key JSON in the same
format as the Hollins Creek one, or set PRUITT_DIR.

The leak scan below is written separately from redact.py on purpose: if the redactor has a
blind spot, a test that reuses the redactor's own patterns has the same blind spot.

This file replaces the Sept 29 original, which was overwritten by mistake before it was
committed. It was rebuilt from docs/build-notes/2026-09-29-intake.md. Test 7 keeps the name
that note gives it.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

from intake import ai_assist, checklist, pipeline, store   # noqa: E402
from intake.redact import leftovers, redact                 # noqa: E402

PRACTICE = REPO / "practice" / "SYNTHETIC_Hollins_Creek_Lawn"
KEY_FILE = REPO / "practice" / "SYNTHETIC_Hollins_Creek_Lawn_answer_key.json"

failures, passed = [], []


def check(name, cond, detail=""):
    if cond:
        print(f"PASS  {name}")
        passed.append(name)
    else:
        print(f"FAIL  {name}  {detail}")
        failures.append(name)
    assert cond, f"{name}  {detail}"


# ---------------------------------------------------------------------------
# Independent leak scan
# ---------------------------------------------------------------------------

def _luhn(d: str) -> bool:
    s = 0
    for i, ch in enumerate(reversed(d)):
        n = int(ch) * (2 if i % 2 else 1)
        s += n - 9 if n > 9 else n
    return s % 10 == 0


def leaks(text: str) -> list[str]:
    """Anything still shaped like an SSN/ITIN, a routing or account number, or a card."""
    found = re.findall(r"(?<![\d-])\d{3}[- ]\d{2}[- ]\d{4}(?![\d-])", text)      # SSN / ITIN
    found += re.findall(r"(?<![\d.])\d{9,}(?!\d)", text)                         # bare 9+ digits
    for m in re.finditer(r"(?<!\d)(?:\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{1,7}|\d{4}[ -]\d{6}[ -]\d{5})(?!\d)",
                         text):                                                  # printed cards
        if _luhn(re.sub(r"\D", "", m.group(0))):
            found.append(m.group(0))
    return found


# ---------------------------------------------------------------------------
# Running a practice company through the real pipeline
# ---------------------------------------------------------------------------

_runs: dict = {}


def run_practice(folder: Path, key: dict, tag: str):
    """Process every file (answer-key order first, so 'which one is the duplicate' is
    well-defined) into a throwaway database. Returns (docs_by_name, db_path)."""
    if tag in _runs:
        return _runs[tag]
    tmp = Path(tempfile.mkdtemp(prefix="intake_test_"))
    db = tmp / "intake.db"
    conn = store.connect(db)
    cid = store.add_client(conn, f"SYNTHETIC {tag}", "test-runner")
    names = list(key["files"])
    names += sorted(p.name for p in folder.iterdir() if p.is_file() and p.name not in key["files"])
    for n in names:
        pipeline.process(conn, cid, n, (folder / n).read_bytes(), "test-runner", use_ai=False)
    docs = {d["original_name"]: d for d in store.documents(conn, cid)}
    log = store.access_log(conn, cid, limit=1000)
    conn.close()
    _runs[tag] = (docs, db, log)
    return _runs[tag]


def hollins():
    key = json.loads(KEY_FILE.read_text(encoding="utf-8"))
    docs, db, log = run_practice(PRACTICE, key, "hollins")
    return key, docs, db, log


def _bank_missing(items) -> list[str]:
    """Checklist items -> the answer key's wording ('Tax return 2025', 'bank 2025-12')."""
    out = []
    months = {m: i for i, m in enumerate(
        ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
    for i in items:
        if i.have:
            continue
        if i.label.startswith("Bank statements"):
            tail = i.detail.split("missing", 1)[1] if "missing" in i.detail else ""
            out += [f"bank {y}-{months[m]:02d}" for m, y in re.findall(r"([A-Z][a-z]{2}) (20\d\d)", tail)]
            if not tail:
                out.append("bank statements (none)")
        else:
            out.append(i.label)
    return out


def compare_to_key(docs: dict, key: dict) -> list:
    wrong = []
    for name, exp in key["files"].items():
        d = docs.get(name)
        if d is None:
            wrong.append((name, "NOT PROCESSED"))
            continue
        got = {"doc_type": d["doc_type"], "years": d["years"], "months": d["months"],
               "needs_human": bool(d["needs_human"])}
        want = {k: exp[k] for k in got}
        if exp.get("lease_end"):
            got["lease_end"], want["lease_end"] = d["lease_end"], exp["lease_end"]
        if exp.get("duplicate_of") or d["duplicate_of"]:
            got["duplicate_of"], want["duplicate_of"] = d["duplicate_of"], exp.get("duplicate_of")
        if got != want:
            wrong.append((name, {k: (got[k], want[k]) for k in got if got[k] != want[k]}))
    return wrong


# ---------------------------------------------------------------------------
# 1-5: the Hollins Creek practice company against its answer key
# ---------------------------------------------------------------------------

def test_1_every_file_lands_in_the_right_type_and_period():
    key, docs, _, _ = hollins()
    wrong = compare_to_key(docs, key)
    check(f"1. all {len(key['files'])} practice files: type, year/month, needs-a-person, "
          "lease end, duplicate", not wrong, "\n      " + "\n      ".join(map(str, wrong)))


def test_2_hidden_counts_match_answer_key():
    key, docs, _, _ = hollins()
    wrong = [(n, docs[n]["redactions"], e["hidden"]) for n, e in key["files"].items()
             if docs[n]["redactions"] != e["hidden"]]
    total = sum(sum(d["redactions"].values()) for d in docs.values())
    check("2. every planted SSN / EIN / card / routing / account number is hidden (per file)",
          not wrong, f"{wrong}")
    check("2b. 34 sensitive numbers hidden in total (build note step 7)", total == 34, f"got {total}")


def test_3_nothing_sensitive_survives():
    _, docs, _, _ = hollins()
    by_redactor = {n: leftovers(d["redacted_text"]) for n, d in docs.items()}
    by_scan = {n: leaks(d["redacted_text"]) for n, d in docs.items()}
    check("3a. redact.leftovers() finds nothing in any stored text",
          not any(by_redactor.values()), f"{ {k: v for k, v in by_redactor.items() if v} }")
    check("3b. independent leak scan finds nothing in any stored text",
          not any(by_scan.values()), f"{ {k: v for k, v in by_scan.items() if v} }")


def test_4_checklist_missing_items_match_answer_key():
    key, docs, _, _ = hollins()
    items, _ = checklist.build(list(docs.values()), date.fromisoformat(key["as_of"]))
    got = _bank_missing(items)
    check("4. missing-items checklist matches the answer key",
          sorted(got) == sorted(key["expected_missing"]),
          f"\n      got  {sorted(got)}\n      want {sorted(key['expected_missing'])}")


def test_5_warnings_match_answer_key():
    key, docs, _, _ = hollins()
    _, warnings = checklist.build(list(docs.values()), date.fromisoformat(key["as_of"]))
    text = " ".join(warnings).lower()
    need = {
        "two different profit & loss files for 2024": "two different profit & loss files for 2024" in text,
        "duplicate May statement": "stmt_2026_05 (1).pdf" in text and "exact same file" in text,
        "lease ends March 2027": "lease ends march 2027" in text,
        "needs a person x3": all(f'"{n}" needs a person' in text for n in
                                 ("truck loan docs.pdf", "img_4471.jpg",
                                  "notes for whoever buys this.txt")),
    }
    check("5. warnings: conflicting P&Ls, duplicate upload, lease ending, 3 files for a person",
          all(need.values()), f"missing: {[k for k, v in need.items() if not v]}")


# ---------------------------------------------------------------------------
# 6-8: storage, regression, AI boundary
# ---------------------------------------------------------------------------

def test_6_originals_never_stored_and_every_upload_logged():
    key, docs, db, log = hollins()
    conn = store.connect(db)
    blob_cols = conn.execute("SELECT name FROM pragma_table_info('documents') "
                             "WHERE type = 'BLOB'").fetchall()
    # Every stored value in every table, except the sha256 fingerprint (hex digests
    # naturally contain long digit runs like '386557028').
    found = []
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})") if r["name"] != "sha256"]
        for row in conn.execute(f"SELECT {', '.join(cols)} FROM {table}"):
            found += [(table, l) for v in row if isinstance(v, str) for l in leaks(v)]
    conn.close()
    check("6a. no column that could hold an original file", not blob_cols)
    check("6b. leak scan over every stored value in every table finds nothing", not found,
          f"{found[:10]}")
    uploads = [l for l in log if l["action"] == "upload"]
    check("6c. every upload is in the access log with who did it",
          len(uploads) == len(key["files"]) and all(l["who"] == "test-runner" for l in uploads),
          f"{len(uploads)} upload rows")


def test_7_regression_card_number_at_end_of_sentence():
    """Defect 1 (build note): a card number right before a full stop was not hidden."""
    out, counts = redact("I put it on the company Amex 3782 822463 10005. My accountant has it.")
    check("7. REGRESSION: card number at the end of a sentence is hidden",
          "3782 822463 10005" not in out and counts.get("card") == 1, out)
    out2, counts2 = redact("Total equipment value 1234567890123.45 at cost.")
    check("7b. a real decimal amount is left alone", "1234567890123.45" in out2 and not counts2, out2)


class _FakeClaude:
    """Stands in for anthropic.Anthropic(); records exactly what would have been sent."""
    def __init__(self, reply):
        self.reply, self.sent = reply, []
        self.messages = self

    def create(self, **kw):
        self.sent.append(kw["messages"][0]["content"])
        return type("M", (), {"content": [type("B", (), {"text": self.reply})()]})()


def test_8_ai_sees_only_redacted_text_and_must_quote_it():
    raw = ("SYNTHETIC equipment note. Owner SSN 123-45-6789, card 4111 1111 1111 1111. "
           "Promissory note for the 2022 Ford F-250.")
    made_up = _FakeClaude('{"doc_type": "contract", "years": [2022], "months": [], '
                          '"quote": "loan agreement signed by both parties", "reason": "x"}')
    honest = _FakeClaude('{"doc_type": "contract", "years": [2022], "months": [], '
                         '"quote": "Promissory note", "reason": "It is a note."}')
    with tempfile.TemporaryDirectory() as d:
        conn = store.connect(Path(d) / "t.db")
        cid = store.add_client(conn, "SYNTHETIC ai test", "test-runner")
        pipeline.process(conn, cid, "SYNTHETIC_misc.txt", raw.encode(), "test-runner",
                         use_ai=True, ai_client=made_up)
        pipeline.process(conn, cid, "SYNTHETIC_misc2.txt", raw.encode() + b" ", "test-runner",
                         use_ai=True, ai_client=honest)
        docs = store.documents(conn, cid)
        conn.close()
    sent = " ".join(made_up.sent + honest.sent)
    check("8a. the model is called, and never sees the SSN or card number",
          sent and "123-45-6789" not in sent and "4111" not in sent, sent[:300])
    check("8b. an answer whose quote isn't in the document is thrown away",
          docs[0]["sorted_by"] == "rules" and docs[0]["needs_human"] == 1, str(docs[0]["sorted_by"]))
    check("8c. an answer with a real quote is used and marked as Claude's",
          docs[1]["sorted_by"] == "claude" and docs[1]["doc_type"] == "contract",
          str((docs[1]["sorted_by"], docs[1]["doc_type"])))


# ---------------------------------------------------------------------------
# 9-10: defects found on Sept 29 by probing the redactor (repro written before the fix)
# ---------------------------------------------------------------------------

def test_9_regression_bare_numbers_in_sensitive_columns():
    """Defect 2: in a CSV/spreadsheet, a bare 9-digit SSN under an 'SSN' header (or a routing
    number under 'Routing') has no label next to it, so it went through untouched."""
    table = ("Employee | Role | SSN | Gross Pay | Social Security Withheld\n"
             "SYNTHETIC Tech | Technician | 123456789 | 5200.00 | 322.40\n"
             "Bank | Routing | Account Number\n"
             "SYNTHETIC Bank | 011000015 | 004512345678\n")
    out, counts = redact(table)
    check("9. REGRESSION: bare SSN / routing / account under a sensitive column header is hidden",
          not leaks(out) and "123456789" not in out and "011000015" not in out
          and "004512345678" not in out, out)
    check("9b. 'Social Security Withheld' is a tax amount, not an SSN: it survives",
          "322.40" in out and "5200.00" in out, out)


def test_10_regression_itin_and_9xx_numbers():
    """Defect 3: SSN_RE skipped anything starting with 9. ITINs (tax IDs for people without
    an SSN) always start with 9 and are just as sensitive."""
    out, counts = redact("Owner ITIN 912-70-1234. Backup on file 987 65 4321.")
    check("10. REGRESSION: 9xx-xx-xxxx numbers (ITINs) are hidden",
          "912-70-1234" not in out and "987 65 4321" not in out, out)


# ---------------------------------------------------------------------------
# 11: the Streamlit page loads
# ---------------------------------------------------------------------------

def test_11_streamlit_page_loads():
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        raise unittest.SkipTest("streamlit not installed (the Flask site still works)")
    # The page caches its db connection, so Windows can't delete the file afterwards.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        os.environ["INTAKE_DB"] = str(Path(d) / "t.db")
        try:
            at = AppTest.from_file(str(REPO / "app" / "intake.py"), default_timeout=30).run()
        finally:
            os.environ.pop("INTAKE_DB", None)
    check("11. Streamlit page (app/intake.py) loads without an error",
          not at.exception, f"{[e.value for e in at.exception]}")


# ---------------------------------------------------------------------------
# Pruitt Heating & Air (skips until the files are in the repo)
# ---------------------------------------------------------------------------

def _pruitt():
    folder = Path(os.environ["PRUITT_DIR"]) if os.environ.get("PRUITT_DIR") else next(
        (p for p in REPO.rglob("*") if p.is_dir() and "pruitt" in p.name.lower()
         and ".venv" not in p.parts and ".git" not in p.parts), None)
    if folder is None:
        raise unittest.SkipTest("Pruitt practice files are not in the repo yet")
    keys = [p for p in list(folder.rglob("*.json")) + list(folder.parent.glob("*pruitt*.json"))
            if "answer" in p.name.lower() and "key" in p.name.lower()]
    if not keys:
        raise AssertionError(f"Pruitt files found at {folder} but no answer key JSON next to them")
    key = json.loads(keys[0].read_text(encoding="utf-8"))
    files_dir = folder if any(folder.glob("*.pdf")) or any(folder.glob("*.csv")) else \
        next(p for p in folder.iterdir() if p.is_dir())
    docs, _, _ = run_practice(files_dir, key, "pruitt")
    return key, docs


def test_pa_pruitt_types_and_years():
    key, docs = _pruitt()
    wrong = compare_to_key(docs, key)
    check("P-a. every Pruitt file lands in the answer-key category and year", not wrong,
          "\n      " + "\n      ".join(map(str, wrong)))


def test_pb_pruitt_no_ssn_or_account_numbers_survive():
    _, docs = _pruitt()
    bad = {n: leftovers(d["redacted_text"]) + leaks(d["redacted_text"]) for n, d in docs.items()}
    check("P-b. no SSN or account-number pattern survives redaction in any Pruitt file",
          not any(bad.values()), f"{ {k: v for k, v in bad.items() if v} }")


def test_pc_pruitt_checklist():
    key, docs = _pruitt()
    items, _ = checklist.build(list(docs.values()), date.fromisoformat(key["as_of"]))
    got = _bank_missing(items)
    check("P-c. missing-items checklist matches the Pruitt answer key",
          sorted(got) == sorted(key["expected_missing"]),
          f"\n      got  {sorted(got)}\n      want {sorted(key['expected_missing'])}")


ALL = [v for k, v in sorted(globals().items(), key=lambda kv: kv[0]) if k.startswith("test_")]
ALL.sort(key=lambda f: (f.__name__.startswith("test_p"),
                        int(re.match(r"test_(\d+)", f.__name__).group(1))
                        if re.match(r"test_(\d+)", f.__name__) else 0))

if __name__ == "__main__":
    print("Intake - tests\n")
    skipped = []
    for fn in ALL:
        try:
            fn()
        except unittest.SkipTest as e:
            print(f"SKIP  {fn.__name__}: {e}")
            skipped.append(fn.__name__)
        except AssertionError:
            pass
    total = len(passed) + len(failures)
    print(f"\n{len(passed)} of {total} passed" + (f", {len(skipped)} skipped" if skipped else "")
          + ("" if not failures else "\nFAILED: " + "; ".join(failures)))
    raise SystemExit(1 if failures else 0)
