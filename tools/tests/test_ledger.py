"""The money ledgers (finance/actuals.csv, finance/costs.csv) and the Operating results page that reads them.
Every row written here is SYNTHETIC and goes to a temporary folder; the committed files are only read."""
from __future__ import annotations

import csv
import re
import sqlite3
import sys
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools" / "tests")]

from intake import ledger  # noqa: E402

TODAY = date(2026, 11, 10)
A_HEAD = ",".join(ledger.ACTUAL_FIELDS)
C_HEAD = ",".join(ledger.COST_FIELDS)


def _files(actual_rows=(), cost_rows=(), a_head=A_HEAD, c_head=C_HEAD):
    d = Path(tempfile.mkdtemp(prefix="ledger_"))
    (d / "actuals.csv").write_text("\n".join([a_head, *actual_rows]) + "\n", encoding="utf-8")
    (d / "costs.csv").write_text("\n".join([c_head, *cost_rows]) + "\n", encoding="utf-8")
    return d / "actuals.csv", d / "costs.csv"


def _load(actual_rows=(), cost_rows=(), **kw):
    a, c = _files(actual_rows, cost_rows, **kw)
    return ledger.load(a, c, TODAY)


def test_the_committed_ledgers_have_no_exceptions():
    m = ledger.load(today=date.today())
    assert m["problems"] == []
    for path, fields in ((ledger.ACTUALS, ledger.ACTUAL_FIELDS), (ledger.COSTS, ledger.COST_FIELDS)):
        with open(path, newline="", encoding="utf-8") as f:
            assert csv.DictReader(f).fieldnames == fields


def test_totals_are_the_sums_of_the_rows():
    m = _load(
        ["2026-11-01,revenue,750.00,inquiry-1,SYNTHETIC-PAY-1,SYNTHETIC Member,",
         "2026-11-03,revenue,1000,room-ab12,SYNTHETIC-PAY-2,SYNTHETIC Member,",
         "2026-11-04,refund,250.50,inquiry-1,SYNTHETIC-REF-1,SYNTHETIC Member,"],
        ["2026-11-01,SYNTHETIC Host,Disk,7.25,monthly,SYNTHETIC A,SYNTHETIC A+SYNTHETIC B,SYNTHETIC-RCPT-1,",
         "2026-11-02,SYNTHETIC Post,Letters,40.10,one-time,SYNTHETIC A,SYNTHETIC B,SYNTHETIC-RCPT-2,",
         "2026-11-02,SYNTHETIC Mail,Inbox,0,free,,,plan page SYNTHETIC,"])
    assert m["problems"] == []
    assert m["revenue"] == Decimal("1750.00") and m["refunds"] == Decimal("250.50")
    assert m["costs"] == Decimal("47.35") and m["monthly"] == Decimal("7.25")
    assert m["net"] == Decimal("1750.00") - Decimal("250.50") - Decimal("47.35")
    assert [s["vendor"] for s in m["services"]] == ["SYNTHETIC Host", "SYNTHETIC Mail"]


def test_empty_ledgers_mean_zero_not_an_error():
    m = _load()
    assert m["problems"] == [] and m["revenue"] == m["costs"] == m["net"] == Decimal("0.00")


def test_rows_without_a_receipt_or_with_a_name_are_not_counted():
    m = _load(
        ["2026-11-01,revenue,500,inquiry-1,,SYNTHETIC Member,no reference",
         "2026-11-01,revenue,500,Jane SYNTHETIC Doe,SYNTHETIC-PAY,SYNTHETIC Member,",
         "2026-11-01,revenue,500,inquiry-2,SYNTHETIC-PAY,SYNTHETIC Member,paid by synthetic@example.com",
         "2026-11-01,revenue,-5,inquiry-3,SYNTHETIC-PAY,SYNTHETIC Member,",
         "2026-11-01,revenue,5.555,inquiry-3,SYNTHETIC-PAY,SYNTHETIC Member,",
         "2026-12-31,revenue,5,inquiry-3,SYNTHETIC-PAY,SYNTHETIC Member,",
         "2026-11-01,deposit,5,inquiry-3,SYNTHETIC-PAY,SYNTHETIC Member,",
         "2026-11-01,revenue,5,inquiry-3,SYNTHETIC-PAY,,"])
    assert m["revenue"] == Decimal("0.00") and len(m["problems"]) == 8
    joined = " ".join(m["problems"])
    for phrase in ("no receipt or reference", "never a name", "email address", "not negative", "not in the future", "kind must be", "who recorded"):
        assert phrase in joined


def test_paid_costs_need_who_paid_and_who_approved():
    m = _load(cost_rows=["2026-11-01,SYNTHETIC Host,Disk,7.25,monthly,,,SYNTHETIC-RCPT,",
                         "2026-11-01,SYNTHETIC Host,Disk,0,monthly,SYNTHETIC A,SYNTHETIC B,SYNTHETIC-RCPT,",
                         "2026-11-01,SYNTHETIC Host,Cache,3,free,,,SYNTHETIC-RCPT,",
                         "2026-11-01,SYNTHETIC Host,Cache,3,weekly,A,B,SYNTHETIC-RCPT,"])
    assert m["costs"] == Decimal("0.00") and len(m["problems"]) == 4
    assert "§6.3" in m["problems"][0]


def test_a_repeated_row_is_counted_once_and_flagged():
    row = "2026-11-01,revenue,750,inquiry-1,SYNTHETIC-PAY-1,SYNTHETIC Member,"
    m = _load([row, row])
    assert m["revenue"] == Decimal("750.00") and len(m["problems"]) == 1 and "repeats" in m["problems"][0]


def test_cancelling_a_monthly_service_ends_the_commitment_but_keeps_what_was_paid():
    m = _load(cost_rows=["2026-10-01,SYNTHETIC Host,Disk,7.25,monthly,A,A+B,SYNTHETIC-RCPT-1,",
                         "2026-11-01,SYNTHETIC Host,Disk,7.25,monthly,A,A+B,SYNTHETIC-RCPT-2,",
                         "2026-11-05,SYNTHETIC Host,Disk,0,cancelled,,,SYNTHETIC cancellation email,"])
    assert m["problems"] == [] and m["costs"] == Decimal("14.50") and m["monthly"] == Decimal("0.00") and m["services"] == []


def test_a_missing_file_or_a_changed_header_is_an_exception_not_a_crash():
    m = _load(a_head="date,amount", c_head=C_HEAD)
    assert any("header must be exactly" in p for p in m["problems"])
    d = Path(tempfile.mkdtemp(prefix="ledger_missing_"))
    m = ledger.load(d / "actuals.csv", d / "costs.csv", TODAY)
    assert len(m["problems"]) == 2 and all("is missing" in p for p in m["problems"])


def test_conversation_count_reads_the_evidence_store_read_only():
    d = Path(tempfile.mkdtemp(prefix="ledger_ev_"))
    assert ledger.conversations_logged(d / "absent.db") is None
    db = d / "evidence.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE conversations (id INTEGER PRIMARY KEY, contact TEXT)")
    conn.executemany("INSERT INTO conversations(contact) VALUES (?)", [("SYNTHETIC 1",), ("SYNTHETIC 2",)])
    conn.commit()
    conn.close()
    assert ledger.conversations_logged(db) == 2


def test_conversation_count_handles_uri_characters_without_writing(tmp_path):
    folder = tmp_path / "SYNTHETIC # percent% records"
    folder.mkdir()
    db = folder / "evidence.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE conversations (id INTEGER PRIMARY KEY, contact TEXT)")
        conn.execute("INSERT INTO conversations(contact) VALUES ('SYNTHETIC only')")
    original = db.read_bytes()
    assert ledger.conversations_logged(db) == 1
    assert db.read_bytes() == original


# ---------------------------------------------------------------- the page


def _page(monkeypatch, actual_rows=(), cost_rows=()):
    import test_prospects as tp
    a, c = _files(actual_rows, cost_rows)
    monkeypatch.setattr(ledger, "ACTUALS", a)
    monkeypatch.setattr(ledger, "COSTS", c)
    monkeypatch.setattr(ledger, "EVIDENCE_DB", a.parent / "no-evidence.db")
    app, _ = tp._app(demo=False)
    return app, tp


def test_the_page_shows_the_ledger_totals(monkeypatch):
    app, tp = _page(monkeypatch,
                    ["2026-11-01,revenue,750.00,inquiry-1,SYNTHETIC-PAY-1,SYNTHETIC Member,"],
                    ["2026-11-01,SYNTHETIC Host,Disk,7.25,monthly,SYNTHETIC A,SYNTHETIC A+SYNTHETIC B,SYNTHETIC-RCPT-1,"])
    page = tp._staff(app, demo=False).get("/pipeline/results").get_data(as_text=True)
    assert re.search(r"Revenue received</td><td class=\"num\">\$750\.00", page)
    assert re.search(r"Costs paid</td><td class=\"num\">\$7\.25", page)
    assert re.search(r"Net</td><td class=\"num\">\$742\.75", page)
    assert re.search(r"Recurring commitments</td><td class=\"num\">\$7\.25 a month", page)
    assert "isn't on this server" in page and "None. Every ledger row" in page


def test_a_bad_row_and_an_unanswered_inquiry_show_as_exceptions(monkeypatch):
    app, tp = _page(monkeypatch, ["2026-11-01,revenue,500,inquiry-1,,SYNTHETIC Member,"])
    tp._inquiry(app, "SYNTHETIC Unanswered", "someone@realdomain.co", test=False)
    page = tp._staff(app, demo=False).get("/pipeline/results").get_data(as_text=True)
    assert re.search(r"Revenue received</td><td class=\"num\">\$0\.00", page)
    assert "no receipt or reference" in page
    assert "1 real inquiry has no reply recorded" in page
    assert re.search(r"No reply recorded</td><td class=\"num\">1", page)


def test_a_net_loss_shows_a_minus_sign(monkeypatch):
    app, tp = _page(monkeypatch, cost_rows=["2026-11-01,SYNTHETIC Post,Letters,40.10,one-time,A,B,SYNTHETIC-RCPT,"])
    page = tp._staff(app, demo=False).get("/pipeline/results").get_data(as_text=True)
    assert re.search(r"Net</td><td class=\"num\">−\$40\.10", page)
