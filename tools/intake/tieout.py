"""Tie-out: do the owner's numbers agree with each other?

  P&L revenue      vs  tax return gross receipts   (same year)
  P&L revenue      vs  bank deposits               (same months)

A buyer and their lender will do exactly this. If we do it first, the owner can fix
problems before a buyer finds them - and the buyer summary can say "revenue ties to
the tax return," which most small-business listings can't say.
"""
from __future__ import annotations

import re

from .classify import MONTH_RE, MONTHS
from .figures import Figure, extract

TIE_DOLLARS = 1000       # within $1,000 ...
TIE_PCT = 0.005          # ... or 0.5%, whichever is bigger, counts as "ties"
BANK_OK_PCT = 0.15       # deposits within 15% of revenue for the same months counts as consistent


def _months_covered(doc: dict) -> int:
    """12 for a full-year P&L; 8 for 'January - August 2026'."""
    m = re.search(rf"jan\w*\.?\s*\d{{0,2}},?\s*(?:20\d{{2}})?\s*(?:-|–|through|to|thru)\s*{MONTH_RE}",
                  doc["redacted_text"].lower())
    if not m:
        return 12
    return next(v for k, v in MONTHS.items() if k.startswith(m.group(1)[:3]))


def ties(a: float, b: float) -> bool:
    return abs(a - b) <= max(TIE_DOLLARS, TIE_PCT * abs(b))


def build(docs: list[dict]) -> dict:
    """docs: live documents (duplicates already removed)."""
    figs = {d["id"]: extract(d) for d in docs}
    years = sorted({y for d in docs if d["doc_type"] in ("pnl", "tax_return") for y in d["years"]})
    out = {"years": [], "by_year": {}}
    for y in years:
        pnls = [d for d in docs if d["doc_type"] == "pnl" and y in d["years"]]
        taxes = [d for d in docs if d["doc_type"] == "tax_return" and y in d["years"]]
        tax = figs[taxes[0]["id"]] if taxes else {}
        tax_rev: Figure | None = tax.get("revenue")

        versions = []
        for d in pnls:
            f = figs[d["id"]]
            rev = f.get("revenue")
            v = {"doc": d, "figs": f, "months": _months_covered(d), "revenue": rev, "ties": None, "diff": None}
            if rev and tax_rev and v["months"] == 12:
                v["diff"] = rev.value - tax_rev.value
                v["ties"] = ties(rev.value, tax_rev.value)
            versions.append(v)

        # If there are several P&Ls for the year, use the one that ties to the tax return.
        chosen = next((v for v in versions if v["ties"]), None) or (versions[-1] if versions else None)
        full_year = bool(chosen and chosen["months"] == 12)

        if tax_rev and chosen and chosen["ties"]:
            status = "ties"
        elif tax_rev and chosen and chosen["ties"] is False:
            status = "off"
        elif tax_rev and not chosen:
            status = "tax only"
        elif chosen and not full_year:
            status = "year to date"
        else:
            status = "no tax return"

        # Best revenue figure for the year: the tax return wins, then the chosen P&L.
        revenue = tax_rev or (chosen["revenue"] if chosen and full_year else None)

        # Bank deposits for the months of this year we have statements for
        months = chosen["months"] if chosen else 12
        deposits = {}
        excluded = []
        for d in docs:
            if d["doc_type"] == "bank_statement":
                covered = [mo for mo in d["months"] if mo.startswith(f"{y}-") and int(mo[5:]) <= months]
                figure = figs[d["id"]].get("deposits")
                if not covered or figure is None:
                    continue
                if len(d["months"]) > 1:
                    # The extracted figure is one statement total, not a value for each
                    # covered month. Do not repeat it or invent a monthly allocation.
                    excluded.append({"doc": d, "figure": figure, "months": d["months"],
                                     "reason": "One deposit total covers multiple months; separate monthly statements are needed for comparison."})
                    continue
                deposits[covered[0]] = figure
        bank = None
        base = chosen["revenue"] if chosen and chosen["revenue"] else revenue
        if deposits and base:
            expected = base.value / months * len(deposits)
            got = sum(f.value for f in deposits.values())
            pct = (got - expected) / expected if expected != 0 else None
            bank = {"months": sorted(deposits), "deposits": got, "expected": expected, "pct": pct,
                    "ok": abs(pct) <= BANK_OK_PCT if pct is not None else got == 0,
                    "sources": [deposits[m] for m in sorted(deposits)]}

        row = {"year": y, "status": status, "tax": tax, "tax_doc": taxes[0] if taxes else None,
               "versions": versions, "chosen": chosen, "revenue": revenue, "full_year": full_year,
               "bank": bank, "bank_excluded": excluded}
        out["years"].append(row)
        out["by_year"][y] = row
    return out


def revenue_trend(tie: dict) -> list[tuple[int, float]]:
    return [(r["year"], r["revenue"].value) for r in tie["years"] if r["revenue"] and r["full_year"] or
            (r["revenue"] and r["status"] == "tax only")]
