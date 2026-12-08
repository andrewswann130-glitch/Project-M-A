"""Pull the key numbers out of each file's (already redacted) text.

Every number keeps its receipt: which file it came from and the exact line it was on.
That's the whole point of Tieout - nothing in the buyer summary is typed in by hand.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


def sentences_with(core: re.Pattern, text: str):
    """Yield (sentence, match) for each sentence of `text` that contains `core`: the run between full stops or line
    breaks around the match. Each sentence is yielded once.

    Written this way because a pattern that begins with "any run of non-stop characters" is retried from every
    character of the document. On a multi-megabyte ledger that took minutes, one request passed the server's
    timeout and the whole site went down (Dec 8, 2026). Here the keyword is found first, in one pass."""
    done = 0
    for m in core.finditer(text or ""):
        if m.start() < done:
            continue
        start = max(text.rfind(".", 0, m.start()), text.rfind("\n", 0, m.start())) + 1
        ends = [i for i in (text.find(".", m.end()), text.find("\n", m.end())) if i != -1]
        done = min(ends) if ends else len(text)
        yield text[start:done], m


AMOUNT = r"\(?-?\$?\s*\d[\d,]*(?:\.\d{1,2})?\)?"
LINE_RE = re.compile(rf"^(?P<label>.*?[A-Za-z&%)].*?)[\s.|:$]*(?P<amt>{AMOUNT})\s*(?:\|\s*)*$")


@dataclass
class Figure:
    field: str        # e.g. "revenue"
    label: str        # the label as written in the document
    value: float
    doc_id: int
    doc_name: str
    line: str         # the line it came from, word for word

    @property
    def source(self) -> str:
        return f'{self.doc_name}: "{self.line.strip()}"'


def _num(s: str) -> float:
    neg = s.strip().startswith("(") or "-" in s
    v = float(re.sub(r"[^\d.]", "", s) or 0)
    return -v if neg else v


def lines(text: str):
    """Yield (label, value, raw line) for every line that ends in an amount."""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("[Sheet"):
            continue
        m = LINE_RE.match(line)
        if not m:
            continue
        label = re.sub(r"^\d+[a-z]?\s+", "", m.group("label")).strip(" .|:")   # drop tax-form line numbers
        if re.fullmatch(r"(?:jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)"
                        r"[\s\-\w]*", label.lower()) and re.search(r"20\d{2}$", line):
            continue      # "January - December 2024" is a date, not an amount
        yield label, _num(m.group("amt")), raw


# field -> label patterns (first match wins, in this order)
PNL_FIELDS = {
    "revenue": [r"^total (?:income|revenue|sales)$", r"^(?:net|gross) sales$", r"^total operating revenue$"],
    "cogs": [r"^(?:total )?cost of (?:goods sold|sales)$", r"^total cogs$"],
    "gross_profit": [r"^gross profit$"],
    "total_expenses": [r"^total (?:operating )?expenses$"],
    "net_income": [r"^net (?:income|profit|ordinary income)$"],
}
TAX_FIELDS = {
    "revenue": [r"gross receipts or sales"],
    "officer_comp": [r"compensation of officers"],
    "wages": [r"salaries and wages"],
    "ordinary_income": [r"ordinary business income"],
    "net_income": [r"net profit or \(?loss\)?"],     # Schedule C
}
BANK_FIELDS = {
    "deposits": [r"^(?:total )?deposits(?: and (?:other )?credits)?$"],
    "withdrawals": [r"^(?:total )?withdrawals(?: and (?:other )?debits)?$"],
    "beginning_balance": [r"beginning balance"],
    "ending_balance": [r"ending balance"],
}
FIELDS = {"pnl": PNL_FIELDS, "tax_return": TAX_FIELDS, "bank_statement": BANK_FIELDS}


def extract(doc: dict) -> dict[str, Figure]:
    """Main numbers for one document, keyed by field."""
    table = FIELDS.get(doc["doc_type"])
    out: dict[str, Figure] = {}
    if not table:
        return out
    for label, value, raw in lines(doc["redacted_text"]):
        low = label.lower()
        for field, pats in table.items():
            if field not in out and any(re.search(p, low) for p in pats):
                out[field] = Figure(field, label, value, doc["id"], doc["original_name"], raw)
    return out


def expense_lines(doc: dict) -> list[Figure]:
    """Every line between 'Expenses' and 'Total Expenses' on a P&L (for add-back hunting)."""
    out, inside = [], False
    for raw in doc["redacted_text"].splitlines():
        low = raw.strip().lower().strip(" |")
        if low == "expenses":
            inside = True
            continue
        if re.match(r"total (?:operating )?expenses", low):
            break
        if inside:
            for label, value, r in lines(raw):
                out.append(Figure("expense", label, value, doc["id"], doc["original_name"], r))
    if not out:   # no "Expenses" heading: fall back to every line that isn't a known total
        skip = [p for pats in PNL_FIELDS.values() for p in pats]
        for label, value, r in lines(doc["redacted_text"]):
            if not any(re.search(p, label.lower()) for p in skip):
                out.append(Figure("expense", label, value, doc["id"], doc["original_name"], r))
    return out


def _table_rows(text: str) -> tuple[list[str], list[list[str]]]:
    """For spreadsheet-like text: find the header row and return (header, rows)."""
    rows = [[c.strip() for c in ln.split("|")] for ln in text.splitlines() if "|" in ln]
    for i, r in enumerate(rows):
        low = [c.lower() for c in r]
        if any(c in ("customer", "employee", "name", "role or job") for c in low):
            return low, rows[i + 1:]
    return [], []


GROUP_WORDS = re.compile(r"(?i)^(?:residential|other|all other|misc|various)|\(\d+ (?:accounts|customers|clients)\)")


def customers(doc: dict) -> dict:
    """Largest customers and their share of revenue, from a sales-by-customer report."""
    header, rows = _table_rows(doc["redacted_text"])
    if not header:
        return {}
    pct_i = next((i for i, h in enumerate(header) if "%" in h), None)
    tot_i = next((i for i, h in enumerate(header) if h in ("total", "amount", "sales", "revenue")), None)
    if tot_i is None:      # owner-portal template: a "Revenue 2025" column per year; use the latest with any figures
        years = [i for i, h in enumerate(header) if re.fullmatch(r"revenue \d{4}", h)]
        filled = [i for i in years if any(len(r) > i and r[i] and r[0].strip().lower() != "total" for r in rows)]
        tot_i = (filled or years or [1])[-1]
    parsed, total = [], None
    for r in rows:
        if len(r) <= max(tot_i, pct_i or 0) or not r[0]:
            continue
        try:
            amt = _num(r[tot_i])
        except ValueError:
            continue
        if r[0].strip().lower() in ("total", "grand total"):
            total = amt
            continue
        pct = _num(r[pct_i]) if pct_i is not None and r[pct_i] else None
        parsed.append({"name": r[0], "amount": amt, "pct": pct, "group": bool(GROUP_WORDS.search(r[0])),
                       "line": " | ".join(r)})
    if total is None:
        total = sum(p["amount"] for p in parsed) or None
    for p in parsed:
        if p["pct"] is None and total:
            p["pct"] = round(100 * p["amount"] / total, 1)
    named = sorted((p for p in parsed if not p["group"]), key=lambda p: -p["amount"])
    return {"total": total, "named": named, "groups": [p for p in parsed if p["group"]],
            "doc_name": doc["original_name"]}


def payroll(doc: dict) -> dict:
    """Owner's pay and headcount from a payroll summary."""
    header, rows = _table_rows(doc["redacted_text"])
    if not header:
        return {}
    role_i = next((i for i, h in enumerate(header) if "role" in h or "title" in h or "position" in h), None)
    pay_i = next((i for i, h in enumerate(header) if "gross" in h), None)
    status_i = next((i for i, h in enumerate(header) if "full-time" in h), None)
    owner, staff, seasonal = None, 0, 0
    roles = []
    for r in rows:
        if not r or not r[0] or (pay_i is not None and len(r) <= pay_i) or r[0].strip().lower() in ("total", "grand total"):
            continue
        role = r[role_i] if role_i is not None and len(r) > role_i else ""
        m = re.search(r"\((\d+) (?:people|employees|workers)\)", r[0])
        if m:
            seasonal += int(m.group(1))
            continue
        roles.append(role)
        if status_i is not None and len(r) > status_i and r[status_i].strip().lower() == "seasonal":
            seasonal += 1
            continue
        if re.search(r"(?i)\bowner\b", role) and pay_i is not None and owner is None:
            owner = {"name": r[0], "role": role, "pay": _num(r[pay_i]), "line": " | ".join(r)}
        else:
            staff += 1
    return {"owner": owner, "staff": staff, "seasonal": seasonal, "roles": roles,
            "doc_name": doc["original_name"], "doc_id": doc["id"]}


US_STATES = dict(AL="Alabama", AK="Alaska", AZ="Arizona", AR="Arkansas", CA="California", CO="Colorado",
                 CT="Connecticut", DE="Delaware", FL="Florida", GA="Georgia", HI="Hawaii", ID="Idaho",
                 IL="Illinois", IN="Indiana", IA="Iowa", KS="Kansas", KY="Kentucky", LA="Louisiana",
                 ME="Maine", MD="Maryland", MA="Massachusetts", MI="Michigan", MN="Minnesota",
                 MS="Mississippi", MO="Missouri", MT="Montana", NE="Nebraska", NV="Nevada",
                 NH="New Hampshire", NJ="New Jersey", NM="New Mexico", NY="New York", NC="North Carolina",
                 ND="North Dakota", OH="Ohio", OK="Oklahoma", OR="Oregon", PA="Pennsylvania",
                 RI="Rhode Island", SC="South Carolina", SD="South Dakota", TN="Tennessee", TX="Texas",
                 UT="Utah", VT="Vermont", VA="Virginia", WA="Washington", WV="West Virginia",
                 WI="Wisconsin", WY="Wyoming", DC="Washington, DC")


def state(docs: list[dict]) -> str | None:
    """Most common state in the addresses across all documents."""
    from collections import Counter
    c = Counter()
    for d in docs:
        for m in re.finditer(r",\s*([A-Z]{2})\s+\d{5}\b", d["redacted_text"]):
            if m.group(1) in US_STATES:
                c[m.group(1)] += 1
    return US_STATES[c.most_common(1)[0][0]] if c else None
