"""Step 4 of intake: compare what the owner sent to what a sell-ready package needs,
and point out anything that looks off (two versions of the same year, the same file twice,
a lease that runs out soon).

"What a package needs" follows the list Prof. Schatten and the Sept 23 plan agreed on:
3 years of P&Ls and tax returns, 12 months of bank statements, revenue by customer,
payroll by role, and the lease.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass
class Item:
    label: str
    have: bool
    detail: str = ""


def years_needed(as_of: date) -> list[int]:
    """The last 3 finished calendar years."""
    last = as_of.year - 1
    return [last - 2, last - 1, last]


def months_needed(as_of: date) -> list[str]:
    """The 12 most recent months whose statement should exist by now.
    A bank statement usually shows up about two weeks after the month ends."""
    ref = as_of - timedelta(days=14)
    y, m = ref.year, ref.month - 1
    if m == 0:
        y, m = y - 1, 12
    out = []
    for _ in range(12):
        out.append(f"{y}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return sorted(out)


def _month_label(ym: str) -> str:
    y, m = ym.split("-")
    return date(int(y), int(m), 1).strftime("%b %Y")


def build(docs: list[dict], as_of: date) -> tuple[list[Item], list[str]]:
    """docs: rows from the store (dicts with doc_type, years, months, sha256, original_name,
    duplicate_of, lease_end, needs_human). Returns (checklist, warnings)."""
    live = [d for d in docs if not d.get("duplicate_of")]
    items: list[Item] = []
    warnings: list[str] = []

    def years_of(t):
        ys = {}
        for d in live:
            if d["doc_type"] == t:
                for y in d["years"]:
                    ys.setdefault(y, []).append(d["original_name"])
        return ys

    for t, label in (("pnl", "Profit & loss"), ("tax_return", "Tax return")):
        have = years_of(t)
        for y in years_needed(as_of):
            names = have.get(y, [])
            items.append(Item(f"{label} {y}", bool(names), ", ".join(names)))
            if len(names) > 1:
                warnings.append(
                    f"Two different {label.lower()} files for {y} ({' and '.join(names)}). "
                    "Ask the owner which one is final - the numbers may not match.")

    months = {}
    for d in live:
        if d["doc_type"] == "bank_statement":
            for mo in d["months"]:
                months.setdefault(mo, []).append(d["original_name"])
    need = months_needed(as_of)
    got = [m for m in need if m in months]
    missing = [m for m in need if m not in months]
    detail = f"{len(got)} of 12 months"
    if missing:
        detail += " - missing " + ", ".join(_month_label(m) for m in missing)
    items.append(Item(f"Bank statements {_month_label(need[0])} - {_month_label(need[-1])}",
                      not missing, detail))

    for t, label in (("customer_list", "Revenue by customer"), ("payroll", "Payroll by role"),
                     ("lease", "Lease")):
        names = [d["original_name"] for d in live if d["doc_type"] == t]
        items.append(Item(label, bool(names), ", ".join(names)))

    for d in docs:
        if d.get("duplicate_of"):
            warnings.append(f"\"{d['original_name']}\" is the exact same file as "
                            f"\"{d['duplicate_of']}\". We only counted it once.")

    for d in live:
        if d["doc_type"] == "lease" and d.get("lease_end"):
            end = date.fromisoformat(d["lease_end"])
            months_left = (end.year - as_of.year) * 12 + (end.month - as_of.month)
            if months_left <= 18:
                warnings.append(
                    f"The lease ends {end.strftime('%B %Y')} (about {max(months_left, 0)} months away). "
                    "Buyers will ask whether it can be renewed or transferred.")

    for d in live:
        if d.get("needs_human"):
            warnings.append(f"\"{d['original_name']}\" needs a person to look at it: {d['human_reason']}")

    return items, warnings
