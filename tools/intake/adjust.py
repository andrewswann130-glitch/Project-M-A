"""Add-backs and SDE (seller's discretionary earnings).

SDE is the number small businesses are priced on:
    SDE = net income + owner's salary + personal or one-time costs run through the business

Our job: find every candidate, show where it came from, and let a PERSON accept or reject each one.
Buyers' biggest complaint about broker listings is "wishful" add-backs (see the Sept 23 market scan),
so nothing counts toward SDE until someone on our team accepts it, and every accepted one has a receipt.
"""
from __future__ import annotations

import re

from . import store
from .figures import expense_lines, payroll

# (pattern on the P&L line label, why it might be an add-back)
RULES = [
    (r"\bowner\b|personal|family|shareholder", "Personal expense. Receipts required."),
    (r"meals|entertainment", "Partly personal. Personal share only."),
    (r"depreciation|amortization", "Non-cash expense."),
    (r"^interest(?: expense)?$", "Financing cost. Excluded from SDE."),
    (r"charit|donation|contribution", "Discretionary expense."),
    (r"one[- ]time|non-?recurring|settlement|moving|relocation", "Non-recurring expense."),
]

# Phrases in an owner's notes that point at personal spending (amount unknown until we ask)
MENTION_RE = re.compile(
    r"(?i)[^.\n]*\b(beach trip|vacation|family trip|personal|my wife'?s|my husband'?s|my kids?'?|"
    r"my truck|my phone|my car|country club|boat)\b[^.\n]*")


def candidates(tie: dict, docs: list[dict]) -> list[dict]:
    out = []
    pays = {y: payroll(d) for d in docs if d["doc_type"] == "payroll" for y in d["years"]}
    for row in tie["years"]:
        y, chosen = row["year"], row["chosen"]
        if not chosen or not row["full_year"]:
            continue
        # 1. The owner's own salary
        pay = pays.get(y) or {}
        officer = row["tax"].get("officer_comp") if row["tax"] else None
        if pay.get("owner"):
            o = pay["owner"]
            out.append(dict(year=y, label="Owner's salary", amount=o["pay"],
                            reason="Owner compensation. Confirm it is included in P&L payroll.",
                            source=f'{pay["doc_name"]}: "{o["line"]}"'))
        elif officer:
            out.append(dict(year=y, label="Owner's salary", amount=officer.value,
                            reason="Officer compensation per tax return.",
                            source=officer.source))
        # 2. P&L lines that look personal or one-time
        for f in expense_lines(chosen["doc"]):
            for pat, why in RULES:
                if re.search(pat, f.label.lower()):
                    out.append(dict(year=y, label=f.label, amount=f.value, reason=why, source=f.source))
                    break
    # 3. Things the owner mentioned in notes, with no amount yet
    latest = max((r["year"] for r in tie["years"] if r["full_year"]), default=None)
    if latest:
        for d in docs:
            if d["doc_type"] in ("other", "contract") and d["redacted_text"]:
                for m in MENTION_RE.finditer(d["redacted_text"]):
                    sentence = " ".join(m.group(0).split())
                    short = re.sub(r"\s*\[[A-Z ]+HIDDEN\]|\s*\[ACCOUNT[^\]]*\]", "", sentence).rstrip(" .")
                    out.append(dict(year=latest, label=f"Per owner notes: {short[:80]}", amount=None,
                                    reason="Owner-identified personal expense. Amount, support and year to be confirmed.",
                                    source=f'{d["original_name"]}: "{sentence}"'))
    return out


def sync(conn, client_id: int, tie: dict, docs: list[dict]) -> int:
    """Add any new candidates to the store. Never touches ones a person already decided on."""
    return sum(store.add_adjustment(conn, client_id, kind="auto", **c) for c in candidates(tie, docs))


def sde_by_year(tie: dict, adjustments: list[dict]) -> dict[int, dict]:
    out = {}
    for row in tie["years"]:
        chosen = row["chosen"]
        if not chosen or not row["full_year"] or "net_income" not in chosen["figs"]:
            continue
        y = row["year"]
        net = chosen["figs"]["net_income"]
        mine = [a for a in adjustments if a["year"] == y]
        accepted = sum(a["amount"] or 0 for a in mine if a["status"] == "accepted")
        pending = sum(a["amount"] or 0 for a in mine if a["status"] == "proposed")
        out[y] = {"year": y, "net_income": net, "accepted": accepted, "pending": pending,
                  "sde": net.value + accepted, "sde_if_all": net.value + accepted + pending,
                  "n_pending": sum(a["status"] == "proposed" for a in mine),
                  "unpriced": sum(a["amount"] is None and a["status"] == "proposed" for a in mine),
                  "revenue": row["revenue"]}
    return out
