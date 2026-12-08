"""Redo the model's math in plain Python and compare it with the spreadsheet.

Run from the project folder:
    .venv\\Scripts\\python.exe tools\\tests\\test_financial_model.py

The spreadsheet needs saved values (open it in Excel and save once). PASS means every monthly number
matches, every month uses the same formula, and the Checks tab is all TRUE.
"""
import sys
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.formula.translate import Translator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "finance"))
from build_model import INPUTS  # noqa: E402

XLSX = ROOT / "finance" / "Tieout_Financial_Model.xlsx"


def inputs(ws):
    by_label = {r[0]: r[2:5] for r in ws.iter_rows(min_row=6, values_only=True) if r[0] and r[2] is not None}
    return {key: by_label[label] for _, items in INPUTS for key, label, *_ in items}


def monthly(a):
    out = {k: [] for k in ("checks", "clients", "sales", "fees", "cuts", "revenue", "costs", "cash", "hours")}
    cash, clients = a["start_cash"], []
    prev_checks = None
    for i in range(1, 13):
        checks = a["reached"] * a["reply"]
        new = 0 if prev_checks is None else prev_checks * a["close"]
        clients.append(new)
        lag = int(a["lag"])
        sales = clients[i - 1 - lag] * a["sell_rate"] if i > lag else 0
        fees = new * a["fee"]
        cuts = sales * a["sale_price"] * a["pct"]
        revenue = fees + cuts
        costs = fees * a["card_pct"] + new * 0.3 + (new + checks * 0.5) * a["ai"] + a["subs"] + a["tools"] + a["marketing"]
        cash += revenue - costs
        hours = new * a["hours"] + checks * a["check_hours"] + a["reached"] * 10 / 60
        for k, v in (("checks", checks), ("clients", new), ("sales", sales), ("fees", fees), ("cuts", cuts),
                     ("revenue", revenue), ("costs", costs), ("cash", cash), ("hours", hours)):
            out[k].append(v)
        prev_checks = checks
    return out


LABELS = {"checks": "Free check-ups", "clients": "New paying clients", "sales": "Client businesses that sell",
          "fees": "Flat fees", "cuts": "Success fee (not offered; D-001)", "revenue": "Total money in",
          "costs": "Total money out", "cash": "Cash in the bank", "hours": "Our hours"}


def drift(path):
    ws = load_workbook(path)["Monthly"]
    bad = []
    for r in range(6, ws.max_row + 1):
        base = ws.cell(row=r, column=4).value
        if not (isinstance(base, str) and base.startswith("=")):
            continue
        for c in range(5, 15):
            cell = ws.cell(row=r, column=c)
            if cell.value != Translator(base, origin=f"D{r}").translate_formula(cell.coordinate):
                bad.append(f"{cell.coordinate} ({ws.cell(row=r, column=1).value})")
    return bad


def main():
    wb = load_workbook(XLSX, data_only=True)
    if wb["Checks"]["B12"].value is None:
        print("FAIL: no saved values. Open the spreadsheet in Excel, save it, and run this again.")
        return 1
    case = wb["Inputs"]["C3"].value
    a = {k: v[case - 1] for k, v in inputs(wb["Inputs"]).items()}
    py = monthly(a)
    rows = {r[0]: r[2:14] for r in wb["Monthly"].iter_rows(min_row=6, values_only=True) if r[0] and r[2] is not None}
    bad = 0
    for key, label in LABELS.items():
        for i, (got, want) in enumerate(zip(rows[label], py[key])):
            if abs((got or 0) - want) > 0.01 + 1e-6 * abs(want):
                bad += 1
                print(f"MISMATCH {label}, month {i + 1}: spreadsheet {got}, python {want}")
    d = drift(XLSX)
    for x in d:
        print(f"FORMULA OUT OF LINE: {x}")
    checks_ok = wb["Checks"]["B12"].value is True
    ok = bad == 0 and not d and checks_ok
    print(f"{'PASS' if ok else 'FAIL'}: {12 * len(LABELS)} numbers compared, {bad} mismatches, "
          f"{len(d)} formulas out of line, checks tab {'all TRUE' if checks_ok else 'has a FALSE'} (case {case})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())


def test_spreadsheet_matches_python_recompute():
    """Runs the check above under pytest. Until 2026-11-10 this file had no test_ function, so
    `pytest tools/tests` collected nothing here and CI never checked the model."""
    assert main() == 0
