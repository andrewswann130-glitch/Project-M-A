"""Step 2 of intake: blank out numbers that could hurt someone if they leaked.

Runs on every file BEFORE anything is saved or sent to an AI model.
Selling a business needs none of these numbers, so we never keep them.

What gets hidden                      What it becomes
Social Security numbers               [SSN HIDDEN]
Employer ID numbers (EIN)             [EIN HIDDEN]
Credit / debit card numbers           [CARD HIDDEN]
Bank routing numbers                  [ROUTING HIDDEN]
Bank account numbers                  [ACCOUNT ...1234]  (last 4 kept so statements can be matched)
Any other long bare number (10+ dig.) [NUMBER HIDDEN]
"""
from __future__ import annotations

import re

LABELS = {
    "ssn": "[SSN HIDDEN]",
    "ein": "[EIN HIDDEN]",
    "card": "[CARD HIDDEN]",
    "routing": "[ROUTING HIDDEN]",
    "account": None,  # built per match, keeps last 4
    "long_number": "[NUMBER HIDDEN]",
}

# 13-19 digits, optionally split by single spaces or dashes (how cards are printed)
# Boundaries: not touching another digit, and not part of a decimal like 1234567890123.45.
# A period that ENDS A SENTENCE is fine (see build note 2026-09-29, defect 1).
CARD_RE = re.compile(r"(?<!\d)(?<!\d\.)(?:\d[ -]?){12,18}\d(?!\d|\.\d)")
# 9xx-xx-xxxx is not a valid SSN but IS the shape of an ITIN, which is just as sensitive
# (build note 2026-09-29, defect 3), so area numbers starting with 9 are hidden too.
SSN_RE = re.compile(r"(?<![\d-])(?!000|666)\d{3}([- ])(?!00)\d{2}\1(?!0000)\d{4}(?![\d-])")
SSN_LABELLED_RE = re.compile(r"(?i)\b(SSN|social security(?: no\.?| number| #)?)\s*[:#]?\s*(\d{9})\b")
EIN_RE = re.compile(r"(?<![\d-])\d{2}-\d{7}(?![\d-])")
ROUTING_RE = re.compile(r"(?i)(routing|aba|rtn)(\s*(?:number|no\.?|#))?\s*[:#]?\s*(\d{9})\b")
ACCOUNT_RE = re.compile(
    r"(?i)\b(account|acct)(\s*(?:number|no\.?|#))?\s*[:#]?\s*([Xx*\d][Xx*\d -]{3,24}\d)"
)
LONG_NUMBER_RE = re.compile(r"(?<![\d$-])(?<!\d[.,])\d{10,19}(?!\d|[.,]\d)")

# Table columns whose header says what's in them. extract.py writes every CSV, spreadsheet
# and Word table as "cell | cell | cell" lines, so a bare 123456789 under an "SSN" header
# has no label next to it (build note 2026-09-29, defect 2). Headers must match the WHOLE
# cell: "Social Security Withheld" is a tax amount and must not match "social security".
COLUMN_KINDS = [
    ("ssn", re.compile(r"(?i)^(ssn|ss ?#|ss no\.?|soc\.? ?sec\.? ?(no\.?|#)|social security( no\.?| number| #)?|"
                       r"itin|tin|taxpayer id(entification)?( number| no\.?)?)$")),
    ("ein", re.compile(r"(?i)^(f?ein|employer id(entification)?( number| no\.?)?|tax id( number| no\.?)?)$")),
    ("routing", re.compile(r"(?i)^(routing|aba|rtn)( number| no\.?| #)?$")),
    ("account", re.compile(r"(?i)^((bank )?(account|acct)( number| no\.?| #)|acct\.?)$")),
    ("card", re.compile(r"(?i)^((credit |debit )?card( number| no\.?| #)?)$")),
]


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def _column_kind(header: str) -> str | None:
    h = header.strip()
    return next((kind for kind, rx in COLUMN_KINDS if rx.match(h)), None)


def _redact_columns(text: str, counts: dict[str, int]) -> str:
    """Hide every cell under a sensitive column header, until the table ends."""
    out, active = [], {}
    for line in text.split("\n"):
        if " | " not in line:
            active = {}                      # a non-table line ends the table
            out.append(line)
            continue
        cells = line.split(" | ")
        kinds = {i: _column_kind(c) for i, c in enumerate(cells)}
        kinds = {i: k for i, k in kinds.items() if k}
        if kinds:                            # a header row starts (or restarts) a table
            active = kinds
            out.append(line)
            continue
        for i, kind in active.items():
            if i < len(cells) and re.search(r"\d", cells[i]) and "HIDDEN" not in cells[i]:
                digits = re.sub(r"\D", "", cells[i])
                cells[i] = (f"[ACCOUNT ...{digits[-4:]}]" if kind == "account"
                            else LABELS[kind])
                counts[kind] += 1
        out.append(" | ".join(cells))
    return "\n".join(out)


def redact(text: str) -> tuple[str, dict[str, int]]:
    counts = {k: 0 for k in LABELS}
    text = _redact_columns(text, counts)

    def card(m):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            counts["card"] += 1
            return LABELS["card"]
        return m.group(0)

    def ssn(m):
        counts["ssn"] += 1
        return LABELS["ssn"]

    def ssn_labelled(m):
        counts["ssn"] += 1
        return f"{m.group(1)}: {LABELS['ssn']}"

    def ein(m):
        counts["ein"] += 1
        return LABELS["ein"]

    def routing(m):
        counts["routing"] += 1
        return f"{m.group(1)}{m.group(2) or ''}: {LABELS['routing']}"

    def account(m):
        raw = m.group(3)
        digits = re.sub(r"\D", "", raw)
        if len(digits) < 6:
            return m.group(0)
        counts["account"] += 1
        return f"{m.group(1)}{m.group(2) or ''}: [ACCOUNT ...{digits[-4:]}]"

    def long_number(m):
        counts["long_number"] += 1
        return LABELS["long_number"]

    # Order matters: the most specific patterns run first (columns ran above).
    text = CARD_RE.sub(card, text)
    text = SSN_LABELLED_RE.sub(ssn_labelled, text)
    text = SSN_RE.sub(ssn, text)
    text = EIN_RE.sub(ein, text)
    text = ROUTING_RE.sub(routing, text)
    text = ACCOUNT_RE.sub(account, text)
    text = LONG_NUMBER_RE.sub(long_number, text)
    return text, {k: v for k, v in counts.items() if v}


def leftovers(text: str) -> list[str]:
    """Anything that still looks sensitive after redaction. Should always be empty.
    The tests and the web page both use this as a safety net."""
    found = []
    for m in CARD_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            found.append("card")
    if SSN_RE.search(text) or SSN_LABELLED_RE.search(text):
        found.append("ssn")
    if EIN_RE.search(text):
        found.append("ein")
    if ROUTING_RE.search(text):
        found.append("routing")
    return found
