"""Step 3 of intake: figure out what each file is, and which year or month it covers.

This is plain rules (look for tell-tale words), not AI. That's on purpose:
  * it's free, fast, and gives the same answer every time;
  * it is the BASELINE the AI version has to beat (same idea as the evidence importer);
  * when the rules aren't sure, the file is flagged for a person (or for Claude, see ai_assist.py).
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

DOC_TYPES = {
    "pnl": "Profit & loss",
    "tax_return": "Tax return",
    "bank_statement": "Bank statement",
    "balance_sheet": "Balance sheet",
    "customer_list": "Customer revenue",
    "payroll": "Payroll",
    "lease": "Lease",
    "contract": "Contract",
    "debt_schedule": "Debt schedule",
    "other": "Unclassified",
}

# Files made from the owner portal's templates (owner_templates.py) say what they are on their first
# lines, e.g. "TIEOUT TEMPLATE payroll v1 years 2025". No guessing needed. debt_schedule is only ever
# set this way (or by a person relabeling a file), so no file that was classified before changes type.
TEMPLATE_TYPES = {"customer_revenue": "customer_list", "payroll": "payroll", "debt_equipment": "debt_schedule"}
TEMPLATE_RE = re.compile(r"^TIEOUT TEMPLATE ([a-z_]+) v\d+(?: years((?: 20\d{2})+))?\s*$", re.M)

# (phrase, weight). Phrases are matched case-insensitively.
# Heavy weights go to phrases that basically only appear in that kind of document.
CONTENT_RULES: dict[str, list[tuple[str, int]]] = {
    "tax_return": [
        (r"form\s*1120-?s", 4), (r"form\s*1120\b", 4), (r"form\s*1065", 4), (r"schedule\s*c\b", 3),
        (r"u\.?s\.? (?:income|return of partnership) (?:tax return|income)", 4),
        (r"internal revenue service", 2), (r"employer identification number", 1),
        (r"ordinary business income", 2),
    ],
    "pnl": [
        (r"profit\s*(?:and|&)\s*loss", 4), (r"income statement", 4), (r"statement of operations", 3),
        (r"net (?:income|profit)", 1), (r"gross profit", 2), (r"total (?:income|revenue)", 1),
        (r"(?:total )?(?:cost of goods sold|cogs)", 1), (r"total expenses", 1),
    ],
    "bank_statement": [
        (r"statement period", 4), (r"beginning balance", 3), (r"ending balance", 3),
        (r"deposits and (?:other )?credits", 3), (r"withdrawals and (?:other )?debits", 3),
        (r"daily (?:ending )?balance", 2),
    ],
    "balance_sheet": [
        (r"balance sheet", 4), (r"total assets", 2), (r"total liabilities", 2), (r"total equity", 2),
    ],
    "customer_list": [
        (r"sales by customer", 5), (r"revenue by customer", 5), (r"customer (?:list|summary)", 3),
        (r"\bcustomer\b", 1), (r"% of (?:total|revenue|sales)", 2),
    ],
    "payroll": [
        (r"payroll (?:summary|register|report)", 5), (r"gross pay", 3), (r"pay rate", 2),
        (r"\bemployee\b", 1), (r"hours worked", 2), (r"(?:fica|federal withholding|net pay)", 2),
    ],
    "lease": [
        (r"lease agreement", 5), (r"\blandlord\b", 3), (r"\btenant\b", 3), (r"\bpremises\b", 2),
        (r"monthly rent|base rent", 2),
    ],
    "contract": [
        (r"\bagreement\b", 1), (r"\bcontract\b", 2), (r"terms and conditions", 1),
        (r"(?:this|the) (?:service|supply|vendor|master) agreement", 3), (r"in witness whereof", 2),
    ],
}

FILENAME_RULES: dict[str, list[str]] = {
    "tax_return": [r"tax", r"1120", r"1065", r"sched(?:ule)?[\s_-]*c", r"return"],
    "pnl": [r"p\s*&?\s*l\b", r"pnl", r"profit", r"income[\s_-]*stmt", r"income[\s_-]*statement"],
    "bank_statement": [r"bank", r"stmt", r"statement", r"checking"],
    "balance_sheet": [r"balance[\s_-]*sheet", r"\bbs\b"],
    "customer_list": [r"customer", r"sales[\s_-]*by"],
    "payroll": [r"payroll", r"\bw-?2", r"wages"],
    "lease": [r"lease"],
    "contract": [r"contract", r"agreement"],
}

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], start=1)}
MONTH_RE = "(" + "|".join(MONTHS) + "|" + "|".join(m[:3] for m in MONTHS) + r")\.?"


@dataclass
class Classified:
    doc_type: str
    confidence: str                 # "high" | "medium" | "low"
    reason: str
    years: list[int] = field(default_factory=list)      # e.g. [2024] for a 2024 tax return
    months: list[str] = field(default_factory=list)     # e.g. ["2025-03"] for a bank statement
    lease_end: str | None = None                        # "YYYY-MM-DD" when we can find it


def _score(name: str, text: str) -> tuple[dict[str, int], dict[str, list[str]]]:
    scores: dict[str, int] = {t: 0 for t in CONTENT_RULES}
    hits: dict[str, list[str]] = {t: [] for t in CONTENT_RULES}
    head = text[:6000].lower()
    stem = Path(name).stem.lower()
    for t, rules in CONTENT_RULES.items():
        for pattern, weight in rules:
            m = re.search(pattern, head)
            if m:
                scores[t] += weight
                hits[t].append(f'"{m.group(0)}"')
    for t, rules in FILENAME_RULES.items():
        for pattern in rules:
            if re.search(pattern, stem):
                scores[t] += 2
                hits[t].append(f"file name has '{re.search(pattern, stem).group(0)}'")
                break
    return scores, hits


def _years_in(text: str) -> Counter:
    return Counter(int(y) for y in re.findall(r"(?<!\d)(20[0-4]\d)(?!\d)", text))


def _periods(doc_type: str, name: str, text: str) -> tuple[list[int], list[str]]:
    low = text.lower()
    years: set[int] = set()
    months: list[str] = []

    if doc_type == "tax_return":
        for pat in (r"(?:tax year|calendar year|for (?:the )?year)\s*(?:beginning\s*[^\n]*?)?(20\d{2})",
                    r"form\s*1120-?s?\s*\(?(20\d{2})\)?", r"form\s*1065\s*\(?(20\d{2})\)?"):
            m = re.search(pat, low)
            if m:
                years.add(int(m.group(1)))
                break

    elif doc_type in ("pnl", "balance_sheet"):
        pats = [
            rf"jan(?:uary)?\.?\s*1?,?\s*(?:20\d{{2}})?\s*(?:-|–|through|to|thru)\s*{MONTH_RE}\s*\d{{0,2}},?\s*(20\d{{2}})",
            r"(?:year|twelve months|12 months)\s*ended\s*[a-z]*\s*\d{0,2},?\s*(20\d{2})",
            r"\bfy\s*'?(20\d{2})",
            r"as of\s*[a-z]*\s*\d{0,2},?\s*(20\d{2})",
        ]
        for pat in pats:
            for m in re.finditer(pat, low):
                years.add(int(m.groups()[-1]))
        if doc_type == "pnl" and not years:
            # column headers in an export, e.g. "2024 | 2023" or "Jan - Dec 2024"
            for m in re.finditer(r"(?:total|jan\s*-\s*dec)\s*(20\d{2})", low):
                years.add(int(m.group(1)))

    elif doc_type == "bank_statement":
        m = re.search(r"statement period\D{0,20}(\d{1,2})/(\d{1,2})/(20\d{2})\s*(?:-|–|to|through)\s*(\d{1,2})/(\d{1,2})/(20\d{2})", low)
        if m:
            y1, m1, y2, m2 = int(m.group(3)), int(m.group(1)), int(m.group(6)), int(m.group(4))
            y, mo = y1, m1
            while (y, mo) <= (y2, m2) and len(months) < 13:
                months.append(f"{y}-{mo:02d}")
                mo += 1
                if mo == 13:
                    y, mo = y + 1, 1
            # A statement that runs e.g. 3/5 to 4/4 counts as the month it mostly covers.
            if len(months) == 2 and int(m.group(2)) > 1:
                months = months[:1]
        else:
            m = re.search(rf"{MONTH_RE}\s*\d{{0,2}},?\s*(20\d{{2}})", low)
            if m:
                word = m.group(1)[:3]
                mo = next(v for k, v in MONTHS.items() if k.startswith(word))
                months.append(f"{m.group(2)}-{mo:02d}")
        years = {int(x[:4]) for x in months}

    if not years and doc_type not in ("bank_statement", "lease", "contract", "other"):
        fy = re.search(r"(?<!\d)(20[0-4]\d)(?!\d)", Path(name).stem)
        if fy:
            years.add(int(fy.group(1)))
        else:
            common = _years_in(text).most_common(1)
            if common:
                years.add(common[0][0])
    return sorted(years), months


def _lease_end(text: str) -> str | None:
    low = text.lower()
    m = re.search(
        rf"(?:expir\w*|terminat\w*|end\w*)\s*(?:on|date)?\s*[:,]?\s*(?:on\s*)?{MONTH_RE}\s*(\d{{1,2}}),?\s*(20\d{{2}})", low)
    if m:
        mo = next(v for k, v in MONTHS.items() if k.startswith(m.group(1)[:3]))
        return f"{m.group(3)}-{mo:02d}-{int(m.group(2)):02d}"
    m = re.search(r"(?:expir\w*|terminat\w*|end\w*)\s*(?:on|date)?\s*[:,]?\s*(\d{1,2})/(\d{1,2})/(20\d{2})", low)
    if m:
        return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    return None


def _from_template(text: str) -> Classified | None:
    from datetime import date
    from . import owner_templates

    m = TEMPLATE_RE.search(text)
    if not m or m.group(1) not in TEMPLATE_TYPES:
        return None
    years = sorted(int(y) for y in (m.group(2) or "").split())
    prefix = text[:m.start()].strip()
    if prefix not in ("", "SYNTHETIC PRACTICE DATA - NOT REAL"):
        return None
    t = owner_templates.get(m.group(1), date(max(years) + 1, 1, 1) if years else None)
    if not t or owner_templates.marker(t) != m.group(0).strip():
        return None
    headers = {tuple(cell.strip().lower() for cell in line.split("|"))
               for line in text.splitlines() if "|" in line}
    if any(tuple(c.label.lower() for c in section.cols) not in headers for section in t.sections):
        return None
    # A matching format is a classification hint, not proof of who created or approved a file.
    return Classified(TEMPLATE_TYPES[m.group(1)], "high", "Matches the Tieout template format and columns", years)


def classify(name: str, text: str) -> Classified:
    made = _from_template(text)
    if made:
        return made
    scores, hits = _score(name, text)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, top), (_, second) = ranked[0], ranked[1]

    if top < 3:
        return Classified("other", "low", "No clear signs of any document we expect.")

    margin = top - second
    confidence = "high" if top >= 6 and margin >= 3 else "medium" if margin >= 2 else "low"
    reason = "Found " + ", ".join(hits[best][:4])
    if confidence == "low":
        reason += f" (but it also looks a bit like a {DOC_TYPES[ranked[1][0]].lower()})"
    years, months = _periods(best, name, text)
    lease_end = _lease_end(text) if best == "lease" else None
    return Classified(best, confidence, reason, years, months, lease_end)
