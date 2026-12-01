"""Tests for the intake engine (tools/intake/) and the Streamlit page (app/intake.py).

Run:  .venv\\Scripts\\python.exe tools\\tests\\test_intake.py     (or double-click run_intake_tests.bat)
  or: python3 -m pytest tools/tests -q

Tests 1-5 run all 25 SYNTHETIC Hollins Creek practice files through the real pipeline and
compare every result to practice/SYNTHETIC_Hollins_Creek_Lawn_answer_key.json.
Tests 19-24 check the engagement workflow: NDA gate, issue tracking, requests to the owner,
the time log and economics, the owner's Sell-Ready Report, and the test scorecard.
Tests 12-18 check the analysis tabs (Numbers, Add-backs, Issues, Value, Buyer summary) and
the Flask site against the answer key's "expected_analysis" section.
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

import html.parser
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from markupsafe import escape

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

from intake import ai_assist, analysis, briefing, checklist, economics, pipeline, report, scorecard, store  # noqa: E402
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


TEST_STAFF = ("test-staff@tieout.example", "Test Staff", "test-staff-password-1")


def _signed_in(app, db_path, csrf=False):
    """A test client signed in as staff. The CSRF check is switched off for these older tests
    (they post forms directly); tools/tests/test_portal.py tests CSRF itself."""
    from intake import auth, portal_db
    app.config["CSRF_ENABLED"] = csrf
    conn = store.connect(db_path)
    if not portal_db.user_by_email(conn, TEST_STAFF[0]):
        portal_db.create_user(conn, TEST_STAFF[0], TEST_STAFF[1], "staff", auth.hash_password(TEST_STAFF[2]))
    conn.close()
    web = app.test_client()
    r = web.post("/login", data={"email": TEST_STAFF[0], "password": TEST_STAFF[2]})
    assert r.status_code == 302, r.status_code
    return web


def _uid(data_dir, cid) -> str:
    conn = store.connect(Path(data_dir) / "intake.db")
    uid = store.client(conn, cid)["uid"]
    conn.close()
    return uid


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
        cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})") if r["name"] not in ("sha256", "uid")]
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
# 12-18: the analysis tabs (Numbers, Add-backs, Issues, Value, Buyer summary)
# ---------------------------------------------------------------------------

def _analysed(industry="landscaping", accept=()):
    """A fresh copy of Hollins Creek, with the named add-backs accepted for its latest year."""
    key = json.loads(KEY_FILE.read_text(encoding="utf-8"))
    conn = store.connect(Path(tempfile.mkdtemp(prefix="intake_an_")) / "intake.db")
    cid = store.add_client(conn, "SYNTHETIC Hollins Creek (analysis)", "test-runner")
    for n in key["files"]:
        pipeline.process(conn, cid, n, (PRACTICE / n).read_bytes(), "test-runner", use_ai=False)
    if industry:
        store.save_profile(conn, cid, "test-runner", industry=industry, founded="2004", reason="Retiring.")
    as_of = date.fromisoformat(key["as_of"])
    a = analysis.run(conn, cid, as_of)
    for x in a["adjustments"]:
        if x["year"] == a["latest"] and x["label"] in accept:
            store.decide_adjustment(conn, x["id"], "accepted", "test-runner")
    return key["expected_analysis"], conn, cid, analysis.run(conn, cid, as_of)


def test_12_tieout_picks_the_p_and_l_that_matches_the_tax_return():
    want, _, _, a = _analysed()
    by = a["tie"]["by_year"]
    got = {str(y): r["revenue"].value for y, r in by.items() if r["revenue"]}
    check("12a. best revenue per year (tax return first, then P&L) matches the answer key",
          got == want["revenue"], f"{got}")
    y24 = by[2024]
    check("12b. of the two 2024 P&Ls, the one that ties to the tax return is used",
          y24["status"] == "ties" and y24["chosen"]["doc"]["original_name"] == want["pnl_2024_that_ties_to_tax_return"],
          f"{y24['status']} {y24['chosen']['doc']['original_name']}")
    diffs = sorted(abs(v["diff"]) for v in y24["versions"])
    check("12c. the other 2024 P&L is off by the planted amount",
          diffs == [0, want["pnl_2024_versions_differ_by"]], f"{diffs}")
    check("12d. bank deposits are consistent with revenue in every year that has statements",
          all(r["bank"]["ok"] for r in by.values() if r["bank"]))
    check("12e. every number keeps the exact line it came from",
          y24["chosen"]["revenue"].line.strip() == "Total Income | 1157750", y24["chosen"]["revenue"].line)


def test_13_addback_candidates_match_the_answer_key():
    want, _, _, a = _analysed()
    for year in (2024, 2025):
        got = {x["label"]: x["amount"] for x in a["adjustments"] if x["year"] == year and x["amount"] is not None}
        check(f"13-{year}. add-back candidates match the answer key", got == want[f"addback_candidates_{year}"], f"{got}")
    mentions = [x for x in a["adjustments"] if x["amount"] is None]
    check("13b. the two personal costs the owner only mentioned in notes show up, with no amount",
          # Checked by where they came from, not by wording (labels were reworded on Sept 29).
          len(mentions) == 2 and all(x["source"].startswith("notes for whoever buys this.txt")
                                     for x in mentions), f"{mentions}")
    check("13c. nothing is accepted until a person accepts it",
          all(x["status"] == "proposed" for x in a["adjustments"]))


def test_14_sde_only_counts_accepted_addbacks():
    want, _, _, before = _analysed()
    check("14a. with nothing accepted, SDE = net income", before["sde"][2025]["sde"] == 231650,
          f"{before['sde'][2025]['sde']}")
    _, _, _, after = _analysed(accept=("Owner's salary", "Owner auto"))
    check("14b. accepting salary + owner auto gives the answer-key SDE",
          after["sde"][2025]["sde"] == want["sde_2025_if_salary_and_auto_accepted"], f"{after['sde'][2025]['sde']}")


def test_15_issues_match_the_answer_key():
    _, _, _, a = _analysed()
    # Matched by issue kind, not title: titles are display text and were reworded on Sept 29.
    kinds = {i.kind for i in a["issues"]}
    need = ("concentration", "contract", "owner", "lease", "pnl_versions:2024", "personal")
    check("15a. every planted issue is found", all(k in kinds for k in need),
          f"missing {[k for k in need if k not in kinds]}")
    conc = next(i for i in a["issues"] if i.kind == "concentration")
    check("15c. the concentration issue names the 38% share", "38%" in conc.title, conc.title)
    order = ["high", "medium", "low"]
    check("15b. issues are sorted most serious first",
          [i.severity for i in a["issues"]] == sorted((i.severity for i in a["issues"]), key=order.index))


def test_16_value_uses_the_published_benchmark():
    _, _, _, a = _analysed(accept=("Owner's salary", "Owner auto"))
    v = a["value"]
    check("16a. landscaping uses BizBuySell's published range (1.70 / 2.30 / 3.01)",
          (v["low"], v["median"], v["high"]) == (1.70, 2.30, 3.01) and "BizBuySell" in v["basis"]["source"])
    check("16b. likely range sits inside the market range",
          v["market_low"] <= v["likely_low"] <= v["point"] <= v["likely_high"] <= v["market_high"])
    check("16c. fixing the issues is worth money", a["value_fixed"]["point"] > v["point"])
    _, _, _, rough = _analysed(industry=None)
    check("16d. with no industry, the spread is labelled as our own assumption",
          rough["value"]["basis"]["estimate_spread"])


def test_17_regression_buyer_summary_is_blind_and_leaves_out_the_mess():
    """Defect 4 (build note): the first buyer summary listed clean-up items like 'Two different
    P&Ls for 2024' under 'Items a buyer should know', and showed unreviewed 2024 SDE as final."""
    import io
    import zipfile
    _, conn, cid, a = _analysed(accept=("Owner's salary", "Owner auto"))
    c = store.client(conn, cid)
    s = briefing.build(a, c, show_issues=True, show_price=True)
    text = briefing._text(s)
    check("17a. blind check passes and no real names appear",
          not s["leaks"] and not any(n in text for n in ("Hollins", "Riverside", "Dale", "Marco", "Tuckahoe", "Mill Pond")),
          f"{s['leaks']}")
    by_kind = {i.kind.split(":")[0]: i.title for i in a["issues"]}
    cleanup = [by_kind[k] for k in ("pnl_versions", "personal", "missing") if k in by_kind]
    check("17b. REGRESSION: clean-up items are not advertised to buyers",
          cleanup and not any(t in s["known"] for t in cleanup)
          and by_kind["concentration"] in s["known"], f"{s['known']}")
    check("17c. REGRESSION: a year whose add-backs nobody reviewed shows no SDE",
          next(r for r in s["fin"] if r["year"] == 2024)["sde"] is None)
    xml = zipfile.ZipFile(io.BytesIO(briefing.to_docx(s))).read("word/document.xml").decode()
    check("17d. the Word file itself contains no names", "Hollins" not in xml and "Riverside" not in xml
          and "Financial summary" in xml)
    store.save_profile(conn, cid, "test-runner", industry="landscaping", description="Dale built this business.")
    s2 = briefing.build(analysis.run(conn, cid, date(2026, 9, 29)), c)
    check("17e. a name typed into the overview is caught", "Dale" in s2["leaks"], f"{s2['leaks']}")


def test_18_flask_site_tabs_and_addback_decisions():
    import io
    from intake.web import create_app
    key = json.loads(KEY_FILE.read_text(encoding="utf-8"))
    db = Path(tempfile.mkdtemp(prefix="intake_web_")) / "intake.db"
    app = create_app(db)
    web = _signed_in(app, db)
    web.post("/demo/clients", data={"name": "SYNTHETIC tabs test"})
    R = f"/demo/c/{_uid(db.parent, 1)}"
    files = [(io.BytesIO((PRACTICE / n).read_bytes()), n) for n in key["files"]]
    r = web.post(R + "/upload", data={"files": files}, content_type="multipart/form-data", follow_redirects=True)
    check("18a. upload of all 25 files reports 34 hidden",
          "Read 25 files. Hid 34 sensitive numbers." in r.get_data(as_text=True))
    web.post(R + "/about", data={"industry": "landscaping", "founded": "2004"})
    codes = {t: web.get(f"{R}/{t}").status_code for t in ("about", "numbers", "addbacks", "issues", "value", "summary")}
    check("18b. every tab loads", set(codes.values()) == {200}, f"{codes}")
    page = web.get(R + "/addbacks").get_data(as_text=True)
    rows = re.findall(r'<tr id="a(\d+)"(.*?)</tr>', page, re.S)
    unpriced = [i for i, body in rows if "TBD" in body]     # no amount yet (was "ask owner")
    r = web.post(f"{R}/addbacks/{unpriced[0]}", data={"status": "accepted", "amount": ""}, follow_redirects=True)
    check("18c. accepting an add-back with no amount is refused",
          "Type an amount before accepting" in r.get_data(as_text=True))
    r = web.post(f"{R}/addbacks/{unpriced[0]}", data={"status": "accepted", "amount": "6,400"}, follow_redirects=True)
    check("18d. an amount alone isn't enough: it also needs a document and a basis",
          "Choose the document that supports it" in r.get_data(as_text=True))
    doc = re.search(r'<option value="(\d+)"', r.get_data(as_text=True)).group(1)
    r = web.post(f"{R}/addbacks/{unpriced[0]}", data={"status": "accepted", "amount": "6,400", "evidence_doc_id": doc,
                                                      "basis": "SYNTHETIC: statement shows it."}, follow_redirects=True)
    check("18d2. with an amount, a document and a basis it's accepted", "$6,400" in r.get_data(as_text=True))
    r = web.get(R + "/summary.docx")
    check("18e. buyer summary downloads as a Word file and the export is logged",
          r.status_code == 200 and r.data[:2] == b"PK" and "Exported buyer summary" in web.get(R + "/activity").get_data(as_text=True))


# ---------------------------------------------------------------------------
# 19-24: engagement workflow (NDA gate, issue status, requests, time, owner report, scorecard)
# ---------------------------------------------------------------------------

def test_19_no_real_owner_uploads_before_an_nda():
    import io
    from intake.web import create_app
    db = Path(tempfile.mkdtemp(prefix="intake_nda_")) / "intake.db"
    app = create_app(db)
    web = _signed_in(app, db)
    web.post("/demo/clients", data={"name": "Real Plumbing Co"})
    R = f"/demo/c/{_uid(db.parent, 1)}"
    up = lambda: web.post(R + "/upload", data={"files": [(io.BytesIO(b"Profit and Loss " * 10), "pl.txt")]},
                          content_type="multipart/form-data", follow_redirects=True).get_data(as_text=True)
    check("19a. a real (non-SYNTHETIC) room refuses uploads until an NDA is recorded", "Record the signed NDA" in up())
    web.post(R + "/about", data={"form": "engagement", "nda_signed_on": "2026-09-30", "nda_signer": "Owner",
                                 "letter_signed_on": "2026-09-30", "fee": "3500"})
    check("19b. once the NDA is recorded, uploads go through", "Read 1 file" in up())


def test_20_resolving_an_issue_moves_value_and_leaves_the_buyer_summary():
    _, conn, cid, before = _analysed(accept=("Owner's salary", "Owner auto"))
    store.set_issue_status(conn, cid, "lease", "resolved", "Landlord extended to 2032 and consented to assignment", "test-runner")
    after = analysis.run(conn, cid, date(2026, 9, 29))
    lease = next(i for i in after["issues"] if i.kind == "lease")
    check("20a. the status and note stick to the issue", lease.status == "resolved" and "2032" in lease.status_note)
    check("20b. a resolved issue stops counting against value", after["value"]["point"] > before["value"]["point"],
          f"{before['value']['point']} -> {after['value']['point']}")
    s = briefing.build(after, store.client(conn, cid))
    check("20c. a resolved issue is not listed for buyers", not any("lease" in k.lower() for k in s["known"]), f"{s['known']}")
    store.set_issue_status(conn, cid, "concentration", "accepted", "HOA won't sign longer", "test-runner")
    again = analysis.run(conn, cid, date(2026, 9, 29))
    check("20d. 'accepted as is' still counts against value (the risk is still there)",
          again["value"]["point"] == after["value"]["point"])


def test_21_requests_to_the_owner_write_themselves_and_keep_status():
    _, conn, cid, a = _analysed()
    keys = {q["key"] for q in a["requests"]}
    need = {"missing:Profit & loss 2023", "missing:Tax return 2025", "unreadable:IMG_4471.jpg",
            "unreadable:truck loan docs.pdf", "pnl_versions:2024", "lease", "contract", "owner"}
    check("21a. requests are generated from the gaps and issues", need <= keys, f"missing {need - keys}")
    check("21b. each personal cost with no amount becomes a request",
          sum(k.startswith("addback:") for k in keys) == 2)
    store.set_request(conn, cid, "missing:Tax return 2025", "received", "test-runner")
    store.set_request(conn, cid, "manual:abc", "open", "test-runner", "Equipment list", "manual")
    a2 = analysis.run(conn, cid, date(2026, 9, 29))
    from intake import requests_owner
    email = requests_owner.email("SYNTHETIC Co", a2["requests"], "Andrew")
    check("21c. status is saved and a typed-in request shows up",
          next(q for q in a2["requests"] if q["key"] == "missing:Tax return 2025")["status"] == "received"
          and any(q["text"] == "Equipment list" for q in a2["requests"]))
    check("21d. the email lists open items only", "Equipment list" in email and "Tax return 2025" not in email)


def test_22_time_log_and_economics_use_the_model_inputs():
    _, conn, cid, _ = _analysed()
    store.add_time(conn, cid, "Andrew", "Owner intake call", 90, None, "2026-09-29")
    store.add_time(conn, cid, "Teammate", "Add-back review", 30, None, "2026-09-29")
    t = analysis.run(conn, cid, date(2026, 9, 29))["time"]
    m = t["model"]
    want = m["fee"] - (m["fee"] * m["card_pct"] + 0.30) - m["ai"] - 2.0 * m["wage"]
    check("22a. hours add up across people and tasks", t["hours"] == 2.0 and t["by_person"] == {"Andrew": 90, "Teammate": 30})
    check("22b. contribution = fee - card fee - AI - hours x hourly value", abs(t["contribution"] - want) < 0.01,
          f"{t['contribution']} vs {want}")
    check("22c. model inputs are read from finance/build_model.py when it's there, not re-typed",
          t["source"].startswith("finance/build_model.py") or not economics.MODEL_FILE.exists(), t["source"])
    check("22d. under the 12-hour go/no-go limit is flagged", t["under_limit"] and t["limit"] == 12)


def test_23_owner_report_is_complete_and_says_it_is_not_an_audit():
    import io
    import zipfile
    _, conn, cid, a = _analysed(accept=("Owner's salary", "Owner auto"))
    c = store.client(conn, cid)
    xml = zipfile.ZipFile(io.BytesIO(report.to_docx(a, c, "Andrew"))).read("word/document.xml").decode()
    check("23a. report has readiness, value, issues, requests and next steps",
          # Section headings as reworded on Sept 29 (professional tone).
          all(x in xml for x in ("Readiness score", "Indicative value, current",
                                 "Diligence findings and recommended actions", "Outstanding items",
                                 "Next steps")))
    check("23b. report carries the no-assurance statement", "no assurance" in xml and "not an appraisal" in xml)
    check("23c. no SSN or card number in the report", not leaks(re.sub(r"<[^>]+>", " ", xml)))
    r = a["readiness"]
    check("23d. readiness is 0-100 and its parts add up", 0 <= r["score"] <= 100
          and abs(sum(p[2] for p in r["parts"]) - r["score"]) <= 2, f"{r}")


def test_24_scorecard_passes_only_when_sde_and_must_finds_match():
    key = json.loads(KEY_FILE.read_text(encoding="utf-8"))
    _, _, _, raw = _analysed()
    before = scorecard.score(raw, key)
    check("24a. with add-backs not yet reviewed, SDE is off and the room fails", not before["passed"]
          and before["sde_ok"] is False)
    _, _, _, done = _analysed(accept=("Owner's salary", "Owner auto"))
    after = scorecard.score(done, key)
    check("24b. after review: SDE within 5%, 100% of must-find issues, PASS",
          after["passed"] and after["must_pct"] == 1.0 and after["sde_ok"], f"{after['sde_rows']} {after['missed']}")
    check("24c. every file filed and redacted exactly as the key says",
          after["type_pct"] == 1.0 and after["hidden_pct"] == 1.0 and after["missing_ok"])


# ---------------------------------------------------------------------------
# 25-30: public site (Sept 30): demo mode, landing page, inquiries, health check, admin
# ---------------------------------------------------------------------------

def _site(demo=True, allow_uploads=False, admin_password=None, data_dir=None):
    """A fresh app on throwaway SQLite files, with settings passed in (no env vars)."""
    from intake import config
    from intake.web import create_app
    d = data_dir or Path(tempfile.mkdtemp(prefix="intake_site_"))
    cfg = config.Settings(secret_key="test-only", demo_mode=demo, demo_allow_uploads=allow_uploads,
                          data_dir=d, port=0, admin_password=admin_password, database_url=None)
    app = create_app(d / "intake.db", settings=cfg)
    return app, _signed_in(app, d / "intake.db"), d


def test_25_healthz_returns_200():
    _, web, _ = _site(demo=False)
    r = web.get("/healthz")
    check("25. /healthz returns 200 with status ok", r.status_code == 200 and r.get_json()["status"] == "ok",
          f"{r.status_code} {r.get_data(as_text=True)[:100]}")


def test_26_demo_mode_rejects_a_non_synthetic_upload():
    import io
    _, web, d = _site(demo=True, allow_uploads=True)
    conn = store.connect(d / "intake.db")
    real = store.add_client(conn, "Acme Plumbing LLC", "test-runner")   # as if made before demo mode was on
    store.save_engagement(conn, real, "test-runner", "2026-09-01", "Owner", None, None)   # even with an NDA
    r = web.post(f"/demo/c/{_uid(d, real)}/upload",
                 data={"files": [(io.BytesIO(b"Profit and loss 2025 " * 5), "pl.txt")]},
                 content_type="multipart/form-data", follow_redirects=True)
    docs = store.documents(conn, real)
    check("26a. demo mode rejects an upload to a non-SYNTHETIC room",
          not docs and "switched off on the public demo" in r.get_data(as_text=True), f"{len(docs)} docs stored")
    r = web.post("/demo/clients", data={"name": "Acme Plumbing LLC"}, follow_redirects=True)
    names = [c["name"] for c in store.clients(conn)]
    check("26b. demo mode refuses to create a non-SYNTHETIC room",
          names.count("Acme Plumbing LLC") == 1 and "only practice rooms" in r.get_data(as_text=True), f"{names}")
    conn.close()
    _, web2, d2 = _site(demo=True, allow_uploads=False)
    conn2 = store.connect(d2 / "intake.db")
    hollins = next(c["id"] for c in store.clients(conn2) if c["name"] == "SYNTHETIC Hollins Creek Lawn")
    before = len(store.documents(conn2, hollins))
    web2.post(f"/demo/c/{_uid(d2, hollins)}/upload", data={"files": [(io.BytesIO(b"x" * 100), "SYNTHETIC_note.txt")]},
              content_type="multipart/form-data")
    check("26c. uploads are off in demo mode by default, even into SYNTHETIC rooms",
          len(store.documents(conn2, hollins)) == before)
    conn2.close()


def test_27_demo_mode_seeds_hollins_and_shows_the_banner():
    _, web, d = _site(demo=True)
    conn = store.connect(d / "intake.db")
    rooms = [c for c in store.clients(conn) if c["name"] == "SYNTHETIC Hollins Creek Lawn"]
    check("27a. demo startup builds the Hollins Creek room with all 25 documents",
          len(rooms) == 1 and rooms[0]["n_docs"] == 25, f"{rooms}")
    cid = rooms[0]["id"]
    pages = {p: web.get(f"/demo/c/{_uid(d, cid)}{p}") for p in ("/overview", "", "/about", "/numbers", "/addbacks", "/issues",
                                                       "/value", "/summary", "/requests", "/report", "/time", "/score",
                                                       "/activity", "/search?q=lease", "/doc/1")}
    bad = {p: r.status_code for p, r in pages.items() if r.status_code != 200}
    check("27b. index sections 1-9, time and scorecard load for signed-in staff", not bad, f"{bad}")
    check("27c. every data-room page carries the synthetic-data banner",
          all("Demo: synthetic company and data." in r.get_data(as_text=True) for r in pages.values()))
    for path in (f"/demo/c/{_uid(d, cid)}/summary.docx", f"/demo/c/{_uid(d, cid)}/report.docx"):
        r = web.get(path)
        check(f"27d. {path.rsplit('/', 1)[-1]} downloads as a Word file",
              r.status_code == 200 and r.data[:2] == b"PK", f"{r.status_code}")
    conn.close()
    _site(demo=True, data_dir=d)        # a second start on the same data (Render restart without a wipe)
    conn = store.connect(d / "intake.db")
    n = len([c for c in store.clients(conn) if c["name"] == "SYNTHETIC Hollins Creek Lawn"])
    conn.close()
    check("27e. restarting demo mode on the same data doesn't build a second room", n == 1, f"{n} rooms")


def test_28_inquiry_form_saves_a_row_with_the_test_flag():
    from intake import inquiries
    _, web, d = _site(demo=True)
    form = {"name": "Test Person", "email": "andrew.test@wlu.edu", "role": "broker", "revenue_band": "1m_3m",
            "heard_from": "class demo", "is_test": "1"}
    r = web.post("/request", data=form)
    leads = inquiries.Store(None, d)
    test_rows, real_rows = leads.list(is_test=True), leads.list(is_test=False)
    check("28a. the inquiry form saves a row flagged as a test",
          r.status_code == 302 and len(test_rows) == 1 and test_rows[0]["email"] == "andrew.test@wlu.edu"
          and test_rows[0]["is_test"] == 1 and not real_rows, f"{r.status_code} {test_rows} {real_rows}")
    web.post("/request", data={**form, "is_test": "", "email": "owner@acme-plumbing.com"})
    web.post("/request", data={**form, "is_test": "", "email": "someone@example.com"})
    check("28b. without the box ticked it's real; example.com addresses are always test",
          len(leads.list(is_test=False)) == 1 and len(leads.list(is_test=True)) == 2)
    r = web.post("/request", data={**form, "email": "not-an-email"})
    check("28c. a bad email is refused with a message and nothing is saved",
          r.status_code == 400 and "valid email" in r.get_data(as_text=True) and len(leads.list(True)) == 2)
    web.post("/request", data={**form, "website": "http://spam.example"})
    check("28d. the spam trap drops bot submissions", len(leads.list(True)) + len(leads.list(False)) == 3)


def test_29_admin_inquiries_needs_the_password_and_separates_test_from_real():
    import base64
    _, off, _ = _site(demo=True, admin_password=None)
    check("29a. with no ADMIN_PASSWORD the admin page doesn't exist", off.get("/admin/inquiries").status_code == 404)
    _, web, _ = _site(demo=True, admin_password="correct horse")
    web.post("/request", data={"name": "A", "email": "a@example.com", "role": "cpa", "revenue_band": "not_sure"})
    web.post("/request", data={"name": "B", "email": "b@realfirm.com", "role": "owner", "revenue_band": "5m_10m"})

    def auth(pw):
        return {"Authorization": "Basic " + base64.b64encode(f"admin:{pw}".encode()).decode()}
    check("29b. no password or a wrong one is refused", web.get("/admin/inquiries").status_code == 401
          and web.get("/admin/inquiries", headers=auth("wrong")).status_code == 401)
    page = web.get("/admin/inquiries", headers=auth("correct horse")).get_data(as_text=True)
    real_part, _, test_part = page.partition("<h2 style=\"margin-top:26px\">Test")
    check("29c. real and test submissions are listed separately",
          "b@realfirm.com" in real_part and "a@example.com" in test_part and "a@example.com" not in real_part)


def test_30_landing_page_reads_the_fee_from_the_model_and_avoids_assurance_words():
    _, web, _ = _site(demo=True)
    html = web.get("/").get_data(as_text=True)
    m = economics.model_inputs()[0]
    text = re.sub(r"<[^>]+>", " ", html)
    check("30a. the share of the sale shown is the one in finance/build_model.py, and no dollar fee is shown",
          f"{m['pct'] * 100:g}%" in text and f"${m['fee']:,.0f}" not in html and "of the sale price" in text,
          f"pct {m['pct']}")
    check("30b. landing page links to the demo room and has the request form",
          'href="/demo"' in html and 'action="/request"' in html and 'name="is_test"' in html)
    words = re.findall(r"(?i)\b(audit\w*|review\w*|compilation\w*)", text)
    check("30c. no accounting-assurance words on the public page (Sept 24 brief: audit, review, compilation)",
          not words, f"{words}")
    check("30d. the no-assurance statement is on the page", "no assurance" in text)


def test_31_vdr_pages_overview_activity_search():
    _, web, d = _site(demo=True)
    conn = store.connect(d / "intake.db")
    cid = next(c["id"] for c in store.clients(conn) if c["name"] == "SYNTHETIC Hollins Creek Lawn")
    conn.close()
    ov = web.get(f"/demo/c/{_uid(d, cid)}/overview")
    html = ov.get_data(as_text=True)
    check("31a. room overview loads with documents, required items, issues and activity",
          ov.status_code == 200 and all(x in html for x in ("Needs attention", "Required documents received",
                                                             "Diligence issues", "Recent activity", "Readiness estimate")))
    # Needs attention is derived from the records: the demo room's flagged documents and missing items link to their work.
    check("31a2. needs-attention items link to the flagged documents and the checklist",
          "3 documents need review" in html and "status=review" in html and "#required" in html
          and "The weights are our judgment" in html)
    r = web.get(f"/demo/c/{_uid(d, cid)}/search?q=Total+Income")
    page = r.get_data(as_text=True)
    check("31b. search finds the P&Ls by their text and highlights the term",
          r.status_code == 200 and "P and L 2025.csv" in page and "<mark>Total Income</mark>" in page)
    r = web.get(f"/demo/c/{_uid(d, cid)}/search?q=" + "219-44-8812")
    check("31c. a hidden SSN can't be found by search (it was never stored)",
          r.status_code == 200 and "No documents match" in r.get_data(as_text=True))
    act = web.get(f"/demo/c/{_uid(d, cid)}/activity").get_data(as_text=True)
    check("31d. the activity log records searches", "Searched" in act and "Total Income" in act)
    csv_r = web.get(f"/demo/c/{_uid(d, cid)}/activity.csv?action=search")
    body = csv_r.get_data(as_text=True)
    check("31e. activity exports as CSV, filtered", csv_r.status_code == 200 and body.startswith("time_utc,user,action")
          and "search" in body and "upload" not in body)
    doc = web.get(f"/demo/c/{_uid(d, cid)}/doc/9").get_data(as_text=True)
    check("31f. the viewer has previous/next within the folder and the watermark",
          "/doc/8" in doc and "/doc/10" in doc and "CONFIDENTIAL" in doc and "View only" in doc)


def test_32_exhibit_a_index_export_error_page_and_icon():
    import csv as _csv
    import io
    _, web, d = _site(demo=True)
    html = web.get("/").get_data(as_text=True)
    check("32a. Exhibit A on the landing page is computed from the practice room: the 2024 P&L that is $12,650 short",
          "Exhibit A" in html and "QB export FINAL v2.xlsx" in html and "(12,650)" in html
          and "1,157,750" in html and "Does not agree to the return" in html)
    _, web_local, _ = _site(demo=False)
    local_page = web_local.get("/")
    local_html = local_page.get_data(as_text=True)
    check("32b. with no runtime practice room, the landing page uses the isolated SYNTHETIC example",
          local_page.status_code == 200 and "Exhibit A" in local_html and "SYNTHETIC" in local_html
          and "QB export FINAL v2.xlsx" in local_html and "(12,650)" in local_html)
    conn = store.connect(d / "intake.db")
    cid = next(c["id"] for c in store.clients(conn) if c["name"] == "SYNTHETIC Hollins Creek Lawn")
    conn.close()
    r = web.get(f"/demo/c/{_uid(d, cid)}/index.csv")
    rows = list(_csv.DictReader(io.StringIO(r.get_data(as_text=True))))
    check("32c. the document index exports as CSV, one row per document, numbered like the room",
          r.status_code == 200 and len(rows) == 25 and rows[0]["index"] == "2.1.1"
          and {"folder", "document", "status", "redactions"} <= set(rows[0]), f"{len(rows)} rows")
    check("32d. the export is logged", "Exported document index" in web.get(f"/demo/c/{_uid(d, cid)}/activity").get_data(as_text=True))
    r = web.get("/no/such/page")
    check("32e. unknown pages get the styled 404, not the server default",
          r.status_code == 404 and "Page not found" in r.get_data(as_text=True) and "Tieout home" in r.get_data(as_text=True))
    r = web.get("/favicon.svg")
    check("32f. the site has its own icon", r.status_code == 200 and r.mimetype == "image/svg+xml" and b"<svg" in r.data)


# ---------------------------------------------------------------------------
# Oct 20 redesign: regressions for the defects found in the baseline inspection
# ---------------------------------------------------------------------------

def _visible_doc_rows(html: str) -> list[str]:
    """Document rows the server rendered without the hidden attribute (what a no-JS reader sees)."""
    return [m.group(1) for m in re.finditer(r'<tr class="doc[^"]*"[^>]*data-name="([^"]*)"[^>]*>', html)
            if " hidden>" not in m.group(0) and not m.group(0).rstrip(">").endswith("hidden")]


def test_33_register_filters_report_a_truthful_count():
    # Baseline bug: with a folder collapsed, filtering said "3 documents" while showing none, and the
    # count never said it was filtered. The server now renders ?q= / ?status= itself and says "N of T match".
    _, web, d = _site(demo=True)
    conn = store.connect(d / "intake.db")
    cid = next(c["id"] for c in store.clients(conn) if c["name"] == "SYNTHETIC Hollins Creek Lawn")
    names = [x["original_name"].lower() for x in store.documents(conn, cid)]
    flagged = sum(bool(x["needs_human"]) for x in store.documents(conn, cid))
    conn.close()
    room = f"/demo/c/{_uid(d, cid)}"
    html = web.get(room + "?q=stmt").get_data(as_text=True)
    want = [n for n in names if "stmt" in n]
    rows = _visible_doc_rows(html)
    check("33a. ?q= shows only matching rows and says how many of the total match",
          sorted(rows) == sorted(want) and f"{len(want)} of {len(names)} documents match" in html,
          f"{len(rows)} rows, want {len(want)}")
    html = web.get(room + "?status=review").get_data(as_text=True)
    check("33b. ?status=review shows the flagged documents with a truthful count",
          len(_visible_doc_rows(html)) == flagged and f"{flagged} of {len(names)} documents match" in html)
    html = web.get(room + "?q=no-such-file-anywhere").get_data(as_text=True)
    check("33c. no matches is its own state, with a way to reset (not the empty-room message)",
          'id="nomatch"' in html and 'id="nomatch" hidden' not in html and "No documents match these filters" in html
          and "This room has no documents yet" not in html)
    check("33d. sort headers and folder toggles are real buttons with ARIA state",
          html.count('class="sort"') >= 4 and 'aria-sort="none"' in html
          and 'class="folder-toggle" aria-expanded="true"' in html)


def test_34_asset_route_serves_only_the_allow_list():
    _, web, d = _site(demo=True)
    r = web.get("/assets/app.css")
    check("34a. the stylesheet is served with a CSS type and nosniff",
          r.status_code == 200 and r.mimetype == "text/css" and r.headers.get("X-Content-Type-Options") == "nosniff")
    image_names = ("hero-tax-review.jpg", "landing-storefront.jpg", "landing-handshake.jpg",
                   "demo-tax-docs.jpg", "demo-shop-owner.jpg", "marketplace-cafe.jpg",
                   "marketplace-night-shop.jpg")
    images = [web.get(f"/assets/images/{name}") for name in image_names]
    check("34b. explicitly allow-listed local images are served with an image type",
          all(r.status_code == 200 and r.mimetype == "image/jpeg"
              and r.headers.get("X-Content-Type-Options") == "nosniff" for r in images))
    probes = ["/assets/intake.db", "/assets/../intake.db", "/assets/%2e%2e/intake.db", "/assets/..%2fintake.db",
              "/assets/web.py", "/assets/assets.py", "/assets/.env", "/assets/uploads", "/assets/APP.CSS", "/assets/"]
    leaked = [p for p in probes if web.get(p).status_code == 200]
    check("34c. databases, code, config, uploads and unknown names are not served", not leaked, f"{leaked}")


def test_35_viewer_copy_note_and_neighbours_are_honest():
    # Baseline bug: "The original file was not kept" sat next to a working original download, and a
    # disabled Previous was a link to "#".
    _, web, d = _site(demo=True)
    conn = store.connect(d / "intake.db")
    cid = next(c["id"] for c in store.clients(conn) if c["name"] == "SYNTHETIC Hollins Creek Lawn")
    docs = store.documents(conn, cid)
    kept = next(x for x in docs if x["owner_file_id"])
    staff_added = next(x for x in docs if x["id"] != kept["id"] and x["owner_file_id"])
    conn.execute("UPDATE documents SET owner_file_id=NULL WHERE id=?", (staff_added["id"],))
    purged = next(x for x in docs if x["owner_file_id"] and x["id"] not in (kept["id"], staff_added["id"]))
    conn.execute("UPDATE owner_files SET stored_path=NULL, purged_at='2026-10-20T00:00:00+00:00' WHERE id=?",
                 (purged["owner_file_id"],))
    conn.commit()
    conn.close()
    room = f"/demo/c/{_uid(d, cid)}"
    page = web.get(f"{room}/doc/{kept['id']}").get_data(as_text=True)
    check("35a. an original that is kept is offered, and the page doesn't say it wasn't kept",
          "kept behind sign-in" in page and f"/files/{kept['owner_file_id']}" in page and "not kept" not in page)
    page = web.get(f"{room}/doc/{staff_added['id']}").get_data(as_text=True)
    check("35b. a file added in the data room says only the redacted text is kept, with no original link",
          "added in the data room" in page and "Original file</a>" not in page)
    page = web.get(f"{room}/doc/{purged['id']}").get_data(as_text=True)
    check("35c. a purged original says so and offers no download",
          "was purged" in page and f"/files/{purged['owner_file_id']}" not in page)
    pages = [web.get(f"{room}/doc/{x['id']}").get_data(as_text=True) for x in docs[:6]]
    check("35d. no previous/next control is a dead link to '#'; missing neighbours are disabled buttons",
          all('href="#"' not in p for p in pages) and any('disabled aria-label="No previous document' in p for p in pages))


def test_36_sign_in_return_path_has_no_stray_question_mark():
    from intake import config
    from intake.web import create_app
    d = Path(tempfile.mkdtemp(prefix="intake_site_"))
    cfg = config.Settings(secret_key="test-only", demo_mode=True, demo_allow_uploads=False, data_dir=d, port=0,
                          admin_password=None, database_url=None)
    app = create_app(d / "intake.db", settings=cfg)
    r = app.test_client().get("/demo")
    check("36. a signed-out visit to /demo returns to /demo after sign-in (no trailing '?')",
          r.status_code == 302 and r.headers["Location"].endswith("next=/demo"), r.headers.get("Location"))


class _PageAudit(html.parser.HTMLParser):
    """Form controls with no accessible name, repeated ids and the h1 count of one page."""

    def __init__(self):
        super().__init__()
        self.controls, self.for_ids, self.ids, self.h1 = [], set(), [], 0
        self.label_depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.append(a["id"])
        if tag == "h1":
            self.h1 += 1
        if tag == "label":
            self.label_depth += 1
            if a.get("for"):
                self.for_ids.add(a["for"])
        if tag in ("select", "textarea") or (tag == "input" and a.get("type") not in ("hidden", "submit")):
            named = self.label_depth or a.get("aria-label") or a.get("aria-labelledby")
            self.controls.append((a.get("name"), a.get("id"), bool(named)))

    def handle_endtag(self, tag):
        if tag == "label":
            self.label_depth -= 1

    def problems(self):
        out = [f"unlabeled {n}" for n, i, named in self.controls if not named and i not in self.for_ids]
        out += [f"repeated id {x}" for x in sorted({x for x in self.ids if self.ids.count(x) > 1})]
        if self.h1 != 1:
            out.append(f"{self.h1} h1s")
        return out


def test_37_staff_pages_name_their_controls():
    # Found Nov 4: controls on eight pages had only placeholder text, and Requests repeated id="q".
    _, web, d = _site(demo=True)
    conn = store.connect(d / "intake.db")
    cid = next(c["id"] for c in store.clients(conn) if c["name"] == "SYNTHETIC Hollins Creek Lawn")
    conn.close()
    room = f"/demo/c/{_uid(d, cid)}"
    bad = {}
    for page in ("", "/overview", "/about", "/numbers", "/addbacks", "/issues", "/value", "/summary", "/requests", "/report",
                 "/time", "/score", "/activity", "/search?q=lease", "/client", "/checklist", "/releases", "/doc/1"):
        audit = _PageAudit()
        audit.feed(web.get(room + page).get_data(as_text=True))
        if audit.problems():
            bad[page] = audit.problems()
    check("37. every staff form control has a name, ids are unique, and each page has one h1", not bad, f"{bad}")


def test_38_overview_and_buyer_summary_do_not_overstate():
    _, web, d = _site(demo=True)
    conn = store.connect(d / "intake.db")
    cid = next(c["id"] for c in store.clients(conn) if c["name"] == "SYNTHETIC Hollins Creek Lawn")
    from intake import demo
    a = analysis.run(conn, cid, demo.as_of())
    conn.close()
    room = f"/demo/c/{_uid(d, cid)}"
    page = web.get(room + "/overview").get_data(as_text=True)
    high = [i.title for i in a["issues"] if i.severity == "high" and i.status not in ("resolved", "accepted")]
    missing = [t for t in high if str(escape(t)) not in page]
    check("38a. Needs attention lists every open high-priority issue, not just the first few",
          len(high) > 3 and not missing, f"{missing}")
    page = web.get(room + "/summary").get_data(as_text=True)
    check("38b. the buyer summary makes no line-level claim and doesn't show a bare dash for missing SDE",
          "traces to a line" not in page and "Not available" in page and "reviewed one by one" not in page)


def _exhibit_requests(start: float):
    """A fresh app and a controllable clock. web.py imports time inside landing_exhibit(), so it
    reads time.monotonic from the time module, which is where the clock is replaced."""
    from intake import exhibit
    _, web, _ = _site(demo=True)
    clock = {"now": start}
    patched_clock = mock.patch("time.monotonic", lambda: clock["now"])
    return web, clock, patched_clock, mock.patch.object(exhibit, "build", wraps=exhibit.build)


def test_39_exhibit_cache_builds_on_first_request_whatever_the_clock_reads():
    # A monotonic clock's zero point is unspecified. The cache used 0.0 for "never built", so a clock
    # reading under 300 looked like a fresh cache and the first visitors got no Exhibit A.
    for start in (0.0, 120.0, 299.0, 1_000_000.0):
        web, clock, patched_clock, build = _exhibit_requests(start)
        with patched_clock, build as built:
            first = web.get("/").get_data(as_text=True)
            check(f"39a. first request builds and shows Exhibit A with the clock at {start:g}",
                  built.call_count == 1 and "Exhibit A" in first and "(12,650)" in first, f"{built.call_count} builds")


def test_40_exhibit_cache_keeps_its_five_minute_period():
    web, clock, patched_clock, build = _exhibit_requests(120.0)
    with patched_clock, build as built:
        web.get("/")
        clock["now"] = 120.0 + 299
        again = web.get("/").get_data(as_text=True)
        check("40a. a request inside five minutes reuses the cached exhibit",
              built.call_count == 1 and "Exhibit A" in again, f"{built.call_count} builds")
        clock["now"] = 120.0 + 301
        later = web.get("/").get_data(as_text=True)
        check("40b. a request after five minutes rebuilds it",
              built.call_count == 2 and "Exhibit A" in later, f"{built.call_count} builds")
        clock["now"] = 120.0 + 301 + 299
        web.get("/")
        check("40c. the period restarts from the rebuild, not from the first build",
              built.call_count == 2, f"{built.call_count} builds")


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
