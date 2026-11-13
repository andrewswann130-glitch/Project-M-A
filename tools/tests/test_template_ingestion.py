"""SYNTHETIC regressions for downloaded templates sent through either upload path."""
from __future__ import annotations

import io
import sys
from datetime import date
from pathlib import Path

import pytest
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from intake import classify, extract, figures, owner_templates  # noqa: E402


def filled(t, sheet, values):
    workbook = load_workbook(io.BytesIO(owner_templates.to_xlsx(t)))
    for col, value in enumerate(values, 1):
        workbook[sheet].cell(3, col, value)
    result = io.BytesIO()
    workbook.save(result)
    return result.getvalue()


def document(t, body):
    result = extract.extract("SYNTHETIC " + t.title + ".xlsx", body)
    assert result.readable, result.note
    kind = classify.classify("SYNTHETIC " + t.title + ".xlsx", result.text)
    return {"id": 1, "original_name": "SYNTHETIC upload.xlsx", "doc_type": kind.doc_type,
            "years": kind.years, "redacted_text": result.text}


@pytest.mark.parametrize("kind", ["customer_revenue", "payroll", "debt_equipment"])
def test_blank_template_uploaded_as_document_has_no_example_records(kind):
    t = owner_templates.get(kind)
    result = extract.extract("SYNTHETIC blank.xlsx", owner_templates.to_xlsx(t))
    assert not result.readable
    assert result.text == ""
    assert "Templates" in result.note and "no filled-in rows" in result.note


def test_filled_customer_template_as_document_ignores_example_and_hidden_metadata():
    t = owner_templates.get("customer_revenue")
    body = filled(t, "Customers", ["SYNTHETIC Client", "Repeat or contract", 1000, 2000, 3000])
    doc = document(t, body)
    data = figures.customers(doc)
    assert doc["doc_type"] == "customer_list" and doc["years"] == list(t.years)
    assert data["total"] == 3000
    assert [(r["name"], r["amount"]) for r in data["named"]] == [("SYNTHETIC Client", 3000)]
    assert "Example:" not in doc["redacted_text"]
    assert "Read from an uploaded Excel workbook" in doc["redacted_text"]
    assert "Filled in on the Tieout portal" not in doc["redacted_text"]
    assert "by Excel upload" not in doc["redacted_text"]


def test_filled_payroll_template_as_document_ignores_example_employee():
    t = owner_templates.get("payroll")
    body = filled(t, "People", ["Owner", "SYNTHETIC Owner", "Full-time", "No", "Salary", 60000, 2080, 60000])
    doc = document(t, body)
    data = figures.payroll(doc)
    assert doc["doc_type"] == "payroll"
    assert data["owner"]["pay"] == 60000 and data["staff"] == 0


def test_personal_expenses_workbook_requires_the_explicit_template_send_flow():
    t = owner_templates.get("personal_expenses")
    body = filled(t, "Expenses", ["SYNTHETIC expense", 2025, 6400, "SYNTHETIC owner explanation"])
    result = extract.extract("SYNTHETIC expenses.xlsx", body)
    assert not result.readable and result.text == ""
    assert "Templates" in result.note and "Personal expenses" in result.note


@pytest.mark.parametrize("new_year", [2027, 2028, 2029])
def test_old_year_workbook_is_rejected_instead_of_dropping_or_relabeling_values(new_year):
    old = owner_templates.get("customer_revenue", date(2026, 1, 2))
    body = filled(old, "Customers", ["SYNTHETIC Client", "Repeat or contract", 1000, 2000, 3000])
    current = owner_templates.get("customer_revenue", date(new_year, 1, 2))
    with pytest.raises(owner_templates.Bad, match="years|year columns"):
        owner_templates.from_xlsx(current, body)


def test_explicit_other_year_header_is_never_mapped_by_position():
    t = owner_templates.get("customer_revenue")
    wb = load_workbook(io.BytesIO(filled(t, "Customers", ["SYNTHETIC Client", "One-time", 1000, 2000, 3000])))
    wb["Customers"]["C1"] = f"Revenue {t.years[0] - 1}"
    body = io.BytesIO()
    wb.save(body)
    with pytest.raises(owner_templates.Bad, match="year columns"):
        owner_templates.from_xlsx(t, body.getvalue())


def test_reordered_matching_year_columns_still_import_correctly():
    t = owner_templates.get("customer_revenue")
    wb = load_workbook(io.BytesIO(filled(t, "Customers", ["SYNTHETIC Client", "One-time", 1000, 2000, 3000])))
    ws = wb["Customers"]
    for row in (1, 2, 3):
        ws.cell(row, 3).value, ws.cell(row, 5).value = ws.cell(row, 5).value, ws.cell(row, 3).value
    body = io.BytesIO()
    wb.save(body)
    r = owner_templates.from_xlsx(t, body.getvalue())["customers"]
    assert len(r) == 1 and [r[0][f"rev_{y}"] for y in t.years] == ["1000", "2000", "3000"]


@pytest.mark.parametrize("prefix", ["", "SYNTHETIC unrelated notes\n"])
def test_standalone_marker_in_notes_does_not_claim_verified_template_origin(prefix):
    text = prefix + "TIEOUT TEMPLATE payroll v1 years 2099\nThese are just words, not payroll rows."
    result = classify.classify("SYNTHETIC notes.txt", text)
    assert not (result.doc_type == "payroll" and result.confidence == "high")


@pytest.mark.parametrize("kind", ["customer_revenue", "payroll", "debt_equipment"])
def test_generated_csv_keeps_its_type_without_claiming_an_authenticated_source(kind):
    t = owner_templates.get(kind)
    data = owner_templates.blank_data(t)
    body = owner_templates.to_csv(t, data, "SYNTHETIC company", "SYNTHETIC owner", True)
    text = extract.extract("SYNTHETIC template.csv", body).text
    result = classify.classify("SYNTHETIC template.csv", text)
    assert result.doc_type == t.doc_type and result.confidence == "high"
    assert "portal" not in result.reason.lower()


def test_invalid_template_cells_have_a_correction_message_instead_of_a_damaged_file_message():
    t = owner_templates.get("customer_revenue")
    body = filled(t, "Customers", ["SYNTHETIC Client", "One-time", "not an amount", 2000, 3000])
    result = extract.extract("SYNTHETIC invalid.xlsx", body)
    assert not result.readable and result.text == ""
    assert "Templates" in result.note and "cells need correcting" in result.note


@pytest.mark.parametrize("damage", ["delete sheet", "erase marker"])
def test_damaged_template_metadata_never_exposes_example_numbers_as_records(damage):
    t = owner_templates.get("customer_revenue")
    wb = load_workbook(io.BytesIO(owner_templates.to_xlsx(t)))
    if damage == "delete sheet":
        del wb["tieout"]
    else:
        wb["tieout"]["A1"] = ""
    body = io.BytesIO()
    wb.save(body)
    result = extract.extract("SYNTHETIC damaged template.xlsx", body.getvalue())
    assert not result.readable and result.text == ""
    assert "template information" in result.note and "Templates" in result.note


def test_an_ordinary_workbook_can_have_a_sheet_named_tieout():
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.title = "tieout"
    wb.active.append(["SYNTHETIC ordinary workbook, not a downloaded Tieout template"])
    wb.active.append(["Total Income", 420000])
    body = io.BytesIO()
    wb.save(body)
    result = extract.extract("SYNTHETIC ordinary.xlsx", body.getvalue())
    assert result.readable and "Total Income | 420000" in result.text


@pytest.mark.parametrize("labels", [(), ("SYNTHETIC",), ("ESTIMATE",), ("SYNTHETIC", "ESTIMATE")])
def test_workbook_labels_survive_instruction_filtering_without_inventing_labels(labels):
    t = owner_templates.get("customer_revenue")
    wb = load_workbook(io.BytesIO(filled(t, "Customers", ["Fixture client", "One-time", 1000, 2000, 3000])))
    wb["Start here"]["A15"] = " | ".join(labels)
    body = io.BytesIO()
    wb.save(body)
    result = extract.extract("SYNTHETIC label fixture.xlsx", body.getvalue())
    assert result.readable, result.note
    for label in ("SYNTHETIC", "ESTIMATE"):
        assert (label in result.text) == (label in labels)
    doc = document(t, body.getvalue())
    assert doc["doc_type"] == "customer_list" and figures.customers(doc)["total"] == 3000


def test_true_portal_export_keeps_its_original_uploader_attribution():
    t = owner_templates.get("customer_revenue")
    data = {"customers": [{"customer": "SYNTHETIC Client", f"rev_{t.years[-1]}": "3000"}]}
    body = owner_templates.to_csv(t, data, "SYNTHETIC company", "SYNTHETIC Actual Uploader", True)
    text = extract.extract("SYNTHETIC portal.csv", body).text
    assert "Filled in on the Tieout portal by SYNTHETIC Actual Uploader" in text
    assert "Read from an uploaded Excel workbook" not in text


@pytest.mark.parametrize("count", [200, 201])
def test_template_row_limit_keeps_all_supported_rows_and_directs_large_lists_to_an_ordinary_export(count):
    t = owner_templates.get("customer_revenue")
    wb = load_workbook(io.BytesIO(owner_templates.to_xlsx(t)))
    ws = wb["Customers"]
    for i in range(count):
        ws.cell(i + 3, 1, f"SYNTHETIC Client {i + 1}")
        ws.cell(i + 3, 5, 1000)
    body = io.BytesIO()
    wb.save(body)
    if count <= owner_templates.MAX_ROWS:
        rows = owner_templates.from_xlsx(t, body.getvalue())
        assert len(rows["customers"]) == count
        assert figures.customers(document(t, body.getvalue()))["total"] == count * 1000
    else:
        with pytest.raises(owner_templates.Bad) as error:
            owner_templates.from_xlsx(t, body.getvalue())
        assert "ordinary CSV or report" in str(error.value)
        assert "bookkeeping system" in str(error.value)
        result = extract.extract("SYNTHETIC large template.xlsx", body.getvalue())
        assert not result.readable and result.text == ""
        assert "ordinary CSV or report" in result.note
        assert "not this Tieout template" in result.note


def test_old_import_keeps_the_existing_draft(tmp_path, monkeypatch):
    from intake import auth, config, portal_db, store
    from intake.web import create_app

    settings = config.Settings(secret_key="SYNTHETIC test secret", demo_mode=False, demo_allow_uploads=False,
                               data_dir=tmp_path, port=0, admin_password=None, database_url=None, secure_cookies=False)
    app = create_app(tmp_path / "intake.db", settings=settings)
    app.config["CSRF_ENABLED"] = False
    conn = store.connect(tmp_path / "intake.db")
    cid = store.add_client(conn, "SYNTHETIC template import", "SYNTHETIC setup")
    password = "SYNTHETIC-test-password"
    portal_db.create_user(conn, "synthetic-template@example.test", "SYNTHETIC Owner", "owner",
                          auth.hash_password(password), client_id=cid)
    kept = {"customers": [{"customer": "SYNTHETIC keep me", "kind": "One-time", "rev_2024": "42"}]}
    portal_db.save_template_draft(conn, cid, "customer_revenue", kept, "SYNTHETIC setup")
    client = app.test_client()
    assert client.post("/login", data={"email": "synthetic-template@example.test", "password": password}).status_code == 302
    old = owner_templates.get("customer_revenue", date(2026, 1, 2))
    body = filled(old, "Customers", ["SYNTHETIC old import", "One-time", 1000, 2000, 3000])
    real_get = owner_templates.get
    monkeypatch.setattr(owner_templates, "get", lambda key, today=None: real_get(key, date(2027, 1, 2)))
    response = client.post("/portal/templates/customer_revenue/import",
                           data={"file": (io.BytesIO(body), "SYNTHETIC old.xlsx")})
    assert response.status_code == 302
    assert portal_db.template_draft(conn, cid, "customer_revenue")["data"] == kept
    with client.session_transaction() as session:
        assert any("different years" in text for _, text in session.get("_flashes", []))
    conn.close()
