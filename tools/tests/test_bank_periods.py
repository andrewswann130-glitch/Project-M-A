"""SYNTHETIC bank-period and zero-revenue regressions; no real records or services."""
from __future__ import annotations

import io
import sys
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

from intake import analysis, briefing, classify, issues, pipeline, report, requests_owner, store, tieout  # noqa: E402


def _doc(doc_id, name, text):
    classified = classify.classify(name, text)
    return {"id": doc_id, "original_name": name, "redacted_text": text,
            "doc_type": classified.doc_type, "years": classified.years, "months": classified.months}


def _pnl(revenue=540000, year=2025):
    return _doc(year, f"SYNTHETIC PnL {year}.txt",
                f"SYNTHETIC\nProfit and Loss\nJanuary - December {year}\nTotal Income {revenue}\nNet Income 0\n")


def _bank(doc_id=1, deposits=45000, start="01/01/2025", end="01/31/2025"):
    return _doc(doc_id, f"SYNTHETIC bank {doc_id}.txt",
                f"SYNTHETIC\nStatement Period: {start} - {end}\nBeginning Balance 0\n"
                f"Deposits and Other Credits {deposits}\nWithdrawals and Other Debits 0\nEnding Balance {deposits}\n")


@pytest.mark.parametrize("deposits,ok", [(0, True), (100, False)])
def test_zero_reported_revenue_keeps_amounts_without_inventing_a_percentage(deposits, ok):
    docs = [_pnl(0), _bank(deposits=deposits)]
    result = tieout.build(docs)
    bank = result["by_year"][2025]["bank"]
    assert bank["deposits"] == deposits and bank["expected"] == 0
    assert bank["pct"] is None and bank["ok"] is ok
    found = issues.build(docs, result, [], [], date(2026, 1, 1))
    assert any(item.kind == "bank:2025" for item in found) is (not ok)


@pytest.mark.parametrize("end", ["03/31/2025", "12/31/2025"])
def test_one_total_for_multiple_months_is_excluded_and_flagged(end):
    bank = _bank(deposits=540000, end=end)
    docs = [_pnl(), bank]
    result = tieout.build(docs)
    year = result["by_year"][2025]
    assert year["bank"] is None
    assert [item["doc"]["id"] for item in year["bank_excluded"]] == [bank["id"]]
    found = issues.build(docs, result, [], [], date(2026, 1, 1))
    problem = next(item for item in found if item.kind == "bank_periods:2025")
    assert "multiple months" in problem.detail and bank["original_name"] in problem.source
    requests = requests_owner.auto({"items": [], "live": [], "issues": found, "adjustments": []})
    assert any(item["key"] == "bank_periods:2025" and "monthly" in item["text"] for item in requests)


@pytest.mark.parametrize("annual_first", [True, False])
def test_annual_total_cannot_replace_or_duplicate_an_overlapping_month(annual_first):
    annual = _bank(1, 540000, end="12/31/2025")
    monthly = _bank(2, 45000)
    banks = [annual, monthly] if annual_first else [monthly, annual]
    row = tieout.build([_pnl(), *banks])["by_year"][2025]
    assert row["bank"]["months"] == ["2025-01"]
    assert row["bank"]["deposits"] == row["bank"]["expected"] == 45000
    assert row["bank"]["pct"] == 0 and row["bank"]["ok"]
    assert len(row["bank_excluded"]) == 1


def test_cross_year_total_is_not_allocated_to_either_year():
    multi = _bank(deposits=100000, start="12/01/2024", end="01/31/2025")
    result = tieout.build([_pnl(year=2024), _pnl(year=2025), multi])
    for year in [2024, 2025]:
        row = result["by_year"][year]
        assert row["bank"] is None and len(row["bank_excluded"]) == 1


@pytest.mark.parametrize("deposits,ok", [(45000, True), (51750, True), (51751, False)])
def test_existing_monthly_amounts_and_fifteen_percent_tolerance_are_preserved(deposits, ok):
    row = tieout.build([_pnl(), _bank(deposits=deposits)])["by_year"][2025]
    assert row["bank"]["deposits"] == deposits and row["bank"]["expected"] == 45000
    assert row["bank"]["pct"] == (deposits - 45000) / 45000
    assert row["bank"]["ok"] is ok


@pytest.mark.parametrize("deposits", [0, 100])
def test_zero_baseline_analysis_buyer_summary_and_owner_report_render(tmp_path, deposits):
    conn = store.connect(tmp_path / "synthetic.db")
    try:
        cid = store.add_client(conn, "SYNTHETIC Zero Revenue", "SYNTHETIC tester")
        for doc in [_pnl(0), _bank(deposits=deposits)]:
            pipeline.process(conn, cid, doc["original_name"], doc["redacted_text"].encode(),
                             "SYNTHETIC tester", use_ai=False)
        result = analysis.run(conn, cid, date(2026, 1, 1))
        client = store.client(conn, cid)
        buyer = briefing.build(result, client)
        if deposits == 0:
            assert "percentage" in " ".join(buyer["verified"]).lower()
        import docx
        exported = docx.Document(io.BytesIO(report.to_docx(result, client, "SYNTHETIC tester")))
        text = "\n".join(paragraph.text for paragraph in exported.paragraphs)
        assert "percentage" in text.lower() and "zero" in text.lower()
        assert "+0%" not in text
    finally:
        conn.close()


def test_multi_month_review_reaches_the_owner_request_and_export(tmp_path):
    conn = store.connect(tmp_path / "synthetic.db")
    try:
        cid = store.add_client(conn, "SYNTHETIC Annual Bank Total", "SYNTHETIC tester")
        for doc in [_pnl(), _bank(deposits=540000, end="12/31/2025")]:
            pipeline.process(conn, cid, doc["original_name"], doc["redacted_text"].encode(),
                             "SYNTHETIC tester", use_ai=False)
        result = analysis.run(conn, cid, date(2026, 1, 1))
        assert result["tie"]["by_year"][2025]["bank"] is None
        assert any(item["key"] == "bank_periods:2025" for item in result["requests"])
        import docx
        exported = docx.Document(io.BytesIO(report.to_docx(result, store.client(conn, cid), "SYNTHETIC tester")))
        text = "\n".join(paragraph.text for paragraph in exported.paragraphs)
        assert "multi-month bank totals were excluded" in text and "Separate monthly statements" in text
        assert "6,480,000" not in text and "1100%" not in text
    finally:
        conn.close()


@pytest.mark.parametrize("case", ["zero_agrees", "zero_differs", "annual"])
def test_financial_schedule_explains_zero_and_excluded_periods(case):
    from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

    def pct(value, signed=False):
        assert value is not None, "An undefined percentage must not reach a numeric formatter"
        return format(value, "+.1%" if signed else ".1%")

    env = Environment(loader=ChoiceLoader([
        DictLoader({"room.html": "{% block room %}{% endblock %}"}),
        FileSystemLoader(REPO / "tools" / "intake" / "templates"),
    ]), autoescape=True)
    env.filters["pct"] = pct
    env.filters["money"] = lambda value: f"${value:,.0f}"
    docs = [_pnl(0), _bank(deposits=0 if case == "zero_agrees" else 100)]
    if case == "annual":
        docs = [_pnl(), _bank(deposits=540000, end="12/31/2025")]
    result = tieout.build(docs)
    html = env.get_template("numbers.html").render(
        a={"tie": result, "growth": None, "sde": {}}, c={"id": 1, "name": "SYNTHETIC"},
        tol={"dollars": tieout.TIE_DOLLARS, "pct": tieout.TIE_PCT, "bank": tieout.BANK_OK_PCT},
        url_for=lambda endpoint, **kwargs: f"/synthetic-doc/{kwargs['doc_id']}")
    if case == "annual":
        assert "bank totals need monthly detail" in html and "excluded from the monthly comparison" in html
        assert "/synthetic-doc/1" in html and "$6,480,000" not in html
    else:
        assert "Reported revenue is zero" in html and "Not available" in html
        assert ("Totals agree" in html) is (case == "zero_agrees")


def test_public_pages_explain_zero_revenue_without_formatting_a_percentage():
    from unittest import mock
    from intake import exhibit, sample
    from test_intake import _site
    app, _, _ = _site(demo=True)
    prepared = {**sample.get(), 'bank': [{'year': 2025, 'months': 1, 'deposits': 0, 'pct': None, 'ok': True}]}
    with mock.patch.object(sample, 'get', return_value=prepared), mock.patch.object(exhibit, 'build', return_value=prepared):
        for url in ('/', '/sample-report'):
            result = app.test_client().get(url)
            assert result.status_code == 200
            assert 'reported revenue is zero' in result.get_data(as_text=True)
