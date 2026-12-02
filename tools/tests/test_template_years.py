"""Issue #16: a draft keeps the year columns it was typed against after the calendar moves on."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from intake import owner_templates as ot  # noqa: E402

DEC_2026, JAN_2027 = date(2026, 12, 1), date(2027, 1, 2)


def _typed_in_2026():
    t = ot.get("customer_revenue", DEC_2026)
    assert t.years == (2023, 2024, 2025)
    rows = ot.tidy(t, {"customers": [{"customer": "Riverside HOA", "rev_2023": "78,000", "rev_2024": "81,500", "rev_2025": "84,000"}]})
    return ot.with_years(t, rows)


def test_repro_the_oldest_year_disappeared_after_new_year():
    """Before the fix: the 2027 template had 2024-2026 columns, tidy() dropped rev_2023, and the next save lost it."""
    saved = _typed_in_2026()
    fresh = ot.get("customer_revenue", JAN_2027)
    assert "rev_2023" not in ot.tidy(fresh, saved)["customers"][0]           # the old behaviour, still true of a fresh template


def test_a_saved_draft_keeps_its_years_and_every_value():
    saved = _typed_in_2026()
    t = ot.for_draft("customer_revenue", saved, JAN_2027)
    assert t.years == (2023, 2024, 2025)
    row = ot.tidy(t, saved)["customers"][0]
    assert (row["rev_2023"], row["rev_2024"], row["rev_2025"]) == ("78,000", "81,500", "84,000")
    assert ot.with_years(t, ot.tidy(t, saved))[ot.YEARS_KEY] == [2023, 2024, 2025]


def test_drafts_saved_before_the_fix_are_recognised_by_their_revenue_columns():
    legacy = {"customers": [{"customer": "A", "rev_2023": "1", "rev_2025": "3"}]}
    assert ot.for_draft("customer_revenue", legacy, JAN_2027).years == (2023, 2024, 2025)


def test_an_empty_or_cleared_draft_follows_the_calendar():
    assert ot.for_draft("customer_revenue", None, JAN_2027).years == (2024, 2025, 2026)
    assert ot.for_draft("customer_revenue", ot.blank_data(ot.get("customer_revenue", JAN_2027)), JAN_2027).years == (2024, 2025, 2026)


def test_payroll_keeps_the_year_its_amounts_were_for():
    t = ot.get("payroll", DEC_2026)
    sec = t.sections[0]
    row = {c.key: "x" for c in sec.cols}
    saved = ot.with_years(t, ot.tidy(t, {sec.key: [row]}))
    assert ot.for_draft("payroll", saved, JAN_2027).years == (2025,)


def test_the_years_marker_is_not_counted_as_a_row():
    assert ot.row_count(_typed_in_2026()) == 1


def test_an_older_draft_with_a_blank_latest_year_keeps_todays_columns():
    """Review finding 2026-12-01: 2023 and 2024 filled, 2025 blank, in Dec 2026, reopened as 2022-2024."""
    legacy = {"customers": [{"customer": "A", "rev_2023": "1", "rev_2024": "2"}]}
    assert ot.for_draft("customer_revenue", legacy, DEC_2026).years == (2023, 2024, 2025)


def test_an_older_draft_with_a_year_before_todays_window_keeps_that_year_visible():
    legacy = {"customers": [{"customer": "A", "rev_2023": "1"}]}
    assert ot.for_draft("customer_revenue", legacy, JAN_2027).years == (2023, 2024, 2025)


def test_once_sent_the_columns_follow_the_calendar_again():
    """Review finding 2026-12-01: a sent draft kept its years forever, so 2026 could never be entered."""
    saved = _typed_in_2026()
    assert ot.for_draft("customer_revenue", saved, JAN_2027, sent_unchanged=True).years == (2024, 2025, 2026)
    assert ot.for_draft("customer_revenue", saved, JAN_2027, sent_unchanged=False).years == (2023, 2024, 2025)
