"""Money actually in and out, read from the two files docs/records-architecture.md names.

    finance/actuals.csv   money received: revenue, and refunds paid back
    finance/costs.csv     money spent, and every service the company uses, free tiers included

Only actuals go in these files. A number with no receipt or reference is an assumption (Team Agreement §6.7);
assumptions live in finance/build_model.py. Course subscriptions are each member's own cost (§6.1), not the
company's, so they don't go in costs.csv.

A row that breaks a rule is not counted. It is listed as an exception on the Operating results page, so a
bad row shows up instead of quietly changing a total.

Both files are committed to git, so actuals.csv never holds a customer's name or email. Its counterparty is
the inquiry or room the money belongs to, e.g. inquiry-12 or room-3f9a.

Each row in costs.csv is one charge actually paid, or one check of a free service's plan. For the monthly
commitment, the newest row per vendor and item is the one that counts. To stop a service, add a row with
billing "cancelled" and amount 0.
"""
from __future__ import annotations

import csv
import re
import sqlite3
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ACTUALS = REPO / "finance" / "actuals.csv"
COSTS = REPO / "finance" / "costs.csv"
EVIDENCE_DB = REPO / "evidence" / "evidence.db"

ACTUAL_FIELDS = ["date", "kind", "amount_usd", "counterparty", "reference", "recorded_by", "note"]
COST_FIELDS = ["date", "vendor", "item", "amount_usd", "billing", "paid_by", "approved_by", "reference", "note"]
ACTUAL_KINDS = ("revenue", "refund")
BILLING = ("free", "one-time", "monthly", "cancelled")
COUNTERPARTY = re.compile(r"^(inquiry|room)-[A-Za-z0-9_-]{1,64}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ZERO = Decimal("0.00")


def _money(text: str) -> Decimal | None:
    """A non-negative amount in dollars with at most two decimal places, or None."""
    try:
        d = Decimal((text or "").strip())
    except InvalidOperation:
        return None
    if not d.is_finite() or d < 0 or d.as_tuple().exponent < -2:
        return None
    return d.quantize(Decimal("0.01"))


def _date(text: str, today: date) -> str | None:
    text = (text or "").strip()
    if not DATE.match(text):
        return None
    try:
        d = date.fromisoformat(text)
    except ValueError:
        return None
    return text if d <= today else None


def _read(path: Path, fields: list[str], problems: list[str]) -> list[tuple[int, dict]]:
    """(line number, row) pairs. A missing file or wrong header is a problem, not a crash."""
    label = f"finance/{path.name}"
    if not path.exists():
        problems.append(f"{label} is missing.")
        return []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != fields:
            problems.append(f"{label}: the header must be exactly {','.join(fields)}.")
            return []
        return [(n, {k: (v or "").strip() for k, v in row.items() if k}) for n, row in enumerate(reader, start=2)]


def _common(label: str, n: int, row: dict, seen: set, today: date) -> str | None:
    """Rules both files share. Returns why the row can't be counted, or None."""
    if any("@" in v for v in row.values()):
        return f"{label} line {n}: looks like it holds an email address. Names and emails don't go in this file."
    if not _date(row["date"], today):
        return f"{label} line {n}: the date must be a real YYYY-MM-DD date, not in the future."
    if _money(row["amount_usd"]) is None:
        return f"{label} line {n}: the amount must be a dollar figure like 12.50, not negative."
    if not row["reference"]:
        return f"{label} line {n}: no receipt or reference. A number without one is an assumption, not an actual."
    key = tuple(row.values())
    if key in seen:
        return f"{label} line {n}: repeats an earlier row exactly, so it's counted once. Delete the copy if it was entered twice."
    seen.add(key)
    return None


def load(actuals: Path | None = None, costs: Path | None = None, today: date | None = None) -> dict:
    """Totals from the rows that pass every rule, the rows themselves, and a list of what didn't pass."""
    actuals, costs, today = actuals or ACTUALS, costs or COSTS, today or date.today()
    problems: list[str] = []

    money_in, seen = [], set()
    for n, row in _read(actuals, ACTUAL_FIELDS, problems):
        why = _common("finance/actuals.csv", n, row, seen, today)
        if not why and row["kind"] not in ACTUAL_KINDS:
            why = f"finance/actuals.csv line {n}: kind must be one of {', '.join(ACTUAL_KINDS)}."
        if not why and not COUNTERPARTY.match(row["counterparty"]):
            why = f"finance/actuals.csv line {n}: counterparty must be an inquiry or room id like inquiry-12, never a name."
        if not why and not row["recorded_by"]:
            why = f"finance/actuals.csv line {n}: say who recorded it."
        if why:
            problems.append(why)
        else:
            money_in.append({**row, "amount": _money(row["amount_usd"])})

    money_out, seen = [], set()
    for n, row in _read(costs, COST_FIELDS, problems):
        why = _common("finance/costs.csv", n, row, seen, today)
        amount = _money(row["amount_usd"])
        if not why and row["billing"] not in BILLING:
            why = f"finance/costs.csv line {n}: billing must be one of {', '.join(BILLING)}."
        if not why and row["billing"] in ("free", "cancelled") and amount != ZERO:
            why = f"finance/costs.csv line {n}: a {row['billing']} row has amount 0."
        if not why and row["billing"] in ("one-time", "monthly") and amount == ZERO:
            why = f"finance/costs.csv line {n}: a paid row needs the amount paid. Use billing \"free\" for a free service."
        if not why and amount and not (row["paid_by"] and row["approved_by"]):
            why = f"finance/costs.csv line {n}: a paid row says who paid and who approved it (Team Agreement §6.3)."
        if why:
            problems.append(why)
        else:
            money_out.append({**row, "amount": amount})

    latest: dict[tuple, dict] = {}
    for row in sorted(money_out, key=lambda r: r["date"]):
        latest[(row["vendor"].lower(), row["item"].lower())] = row
    services = sorted((r for r in latest.values() if r["billing"] in ("free", "monthly")), key=lambda r: (r["vendor"], r["item"]))

    revenue = sum((r["amount"] for r in money_in if r["kind"] == "revenue"), ZERO)
    refunds = sum((r["amount"] for r in money_in if r["kind"] == "refund"), ZERO)
    spent = sum((r["amount"] for r in money_out), ZERO)
    return {
        "revenue": revenue,
        "refunds": refunds,
        "costs": spent,
        "net": revenue - refunds - spent,
        "monthly": sum((r["amount"] for r in services if r["billing"] == "monthly"), ZERO),
        "money_in": sorted(money_in, key=lambda r: r["date"]),
        "money_out": sorted(money_out, key=lambda r: r["date"]),
        "services": services,
        "problems": problems,
    }


def conversations_logged(db: Path | None = None) -> int | None:
    """Customer conversations in the evidence store, or None where that store isn't present (it isn't committed)."""
    db = db or EVIDENCE_DB
    if not db.exists():
        return None
    try:
        # URI punctuation in a real folder name must not become a query or fragment.
        conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            return conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error:
        return None
