"""Blank templates owners fill in: revenue by customer, payroll by role, personal expenses, and
debts and equipment.

Two ways in, one result. An owner types into a simple table on the portal, or downloads the same
template as Excel, fills it in and uploads it back; the import puts the rows into the on-page table
so they check them before sending. What they type is kept as a draft (portal_db.template_drafts)
until they press Send. Then:
  * personal expenses become owner-proposed add-backs in `adjustments`, their one home;
  * the others become a CSV document sent through the same pipeline as any upload. The file
    starts with a marker line (MARKER) so classify.py knows exactly what it is.

Owners aren't always comfortable with spreadsheets, so values are forgiving: "$84,000", "84k" and
"84000" are all 84,000, and "6/2028", "June 2028" and "2028-06" are all June 2028. Anything that
still can't be read is shown next to the cell, in plain words, before anything is sent.
"""
from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime

VERSION = 1
MAX_ROWS = 200                 # per section
MAX_CELL = 200                 # characters per cell
EXAMPLE_PREFIX = "Example: "   # the grey first row of each Excel sheet; skipped on import
MARKER_SHEET = "tieout"        # hidden sheet in the Excel file: which template, which columns


@dataclass(frozen=True)
class Col:
    key: str
    label: str
    type: str = "text"         # text | money | number | year | month | choice
    hint: str = ""
    example: str = ""
    choices: tuple[str, ...] = ()
    required: bool = False
    positive: bool = False     # must be above zero
    width: int = 18            # Excel column width


@dataclass(frozen=True)
class Section:
    key: str
    title: str                 # also the Excel sheet name (31 characters at most)
    cols: tuple[Col, ...]
    add_label: str             # "Add a customer"
    totals: tuple[str, ...] = ()


@dataclass(frozen=True)
class Template:
    key: str
    title: str
    short: str                 # one line on the Templates list
    why: str                   # why a buyer cares, in plain words
    sections: tuple[Section, ...]
    doc_type: str | None       # None: rows go to `adjustments`, not into a document
    checklist_words: str = ""  # the owner checklist item this fills, matched against its label
    filename: str = ""         # name of the CSV document it becomes
    years: tuple[int, ...] = field(default_factory=tuple)


MONEY = "money"


def last_full_year(today: date | None = None) -> int:
    return (today or date.today()).year - 1


def all_templates(today: date | None = None) -> dict[str, Template]:
    """The four templates. Year columns follow the calendar, so they're built per request."""
    y = last_full_year(today)
    years = (y - 2, y - 1, y)
    revenue = Template(
        "customer_revenue", "Revenue by customer",
        "Who pays you, and about how much each year.",
        "Buyers want to know the business doesn't depend on one or two customers. We never put customer "
        "names in anything a buyer sees before you agree.",
        (Section("customers", "Customers", (
            Col("customer", "Customer", hint="A company, a neighborhood, or a person", example="Riverside HOA",
                required=True, width=30),
            Col("kind", "Type of work", "choice", hint="Is it a contract or repeat work?", example="Repeat or contract",
                choices=("Repeat or contract", "One-time", "Some of both"), width=20),
            *(Col(f"rev_{yr}", f"Revenue {yr}", MONEY, hint=f"About how much they paid you in {yr}",
                  example=ex, width=14) for yr, ex in zip(years, ("78,000", "81,500", "84,000"))),
        ), "Add a customer", totals=tuple(f"rev_{yr}" for yr in years)),),
        doc_type="customer_list", checklist_words="customer list",
        filename="Revenue by customer (Tieout template).csv", years=years)
    payroll = Template(
        "payroll", "Payroll by role",
        f"Each job in the business and what it paid in {y}.",
        "A buyer needs to know who does the work and what it costs to replace you. Names are optional, and "
        "there's no place for Social Security numbers: we don't need them.",
        (Section("people", "People", (
            Col("role", "Role or job", hint="For example: crew lead, office manager", example="Crew lead",
                required=True, width=24),
            Col("name", "Name (optional)", hint="Leave blank if you'd rather not", example="Marco Ruiz", width=20),
            Col("status", "Full-time or part-time", "choice", example="Full-time",
                choices=("Full-time", "Part-time", "Seasonal"), width=20),
            Col("family", "Family member?", "choice", hint="Family on payroll matters to buyers", example="No",
                choices=("No", "Yes"), width=14),
            Col("pay_type", "Hourly or salary", "choice", example="Hourly", choices=("Hourly", "Salary"), width=14),
            Col("pay_rate", "Pay rate", MONEY, hint="Dollars per hour, or per year if salaried", example="24.50", width=12),
            Col("hours", f"Hours worked {y}", "number", hint="A rough number is fine", example="2,210", width=14),
            Col("gross", f"Gross pay {y}", MONEY, hint="Total paid before taxes", example="54,145", width=14),
        ), "Add a person or role", totals=("gross",)),),
        doc_type="payroll", checklist_words="payroll",
        filename=f"Payroll summary {y} (Tieout template).csv", years=(y,))
    expenses = Template(
        "personal_expenses", "Personal expenses",
        "Personal or one-time costs that ran through the business.",
        "Buyers call these add-backs: costs a new owner won't have. Each one you can show adds to the profit a "
        "buyer can expect. We check every one against a receipt or statement before using it.",
        (Section("expenses", "Expenses", (
            Col("label", "What was it?", hint="For example: family trip on the business card",
                example="Owner's truck, personal use", required=True, width=34),
            Col("year", "Year", "year", example=str(y), required=True, width=8),
            Col("amount", "Amount", MONEY, hint="About how much", example="6,400", required=True,
                positive=True, width=12),
            Col("why", "Why isn't it a normal business cost?", hint="A sentence is plenty",
                example="Used mostly for family trips", width=40),
        ), "Add an expense", totals=("amount",)),),
        doc_type=None)
    debts = Template(
        "debt_equipment", "Debts and equipment",
        "Loans and credit lines, and the equipment you own or lease.",
        "Loans are usually paid off at closing, and equipment is often a big part of what a buyer pays for. "
        "A simple list now saves a lot of questions later.",
        (Section("loans", "Loans and credit", (
            Col("lender", "Lender", hint="Bank or finance company", example="Example Community Bank",
                required=True, width=26),
            Col("what", "What it's for", example="Mower fleet", width=24),
            Col("kind", "Type", "choice", example="Equipment financing",
                choices=("Loan", "Line of credit", "Equipment financing", "Vehicle loan", "Other"), width=20),
            Col("balance", "Balance owed", MONEY, hint="What you still owe today", example="48,200", width=14),
            Col("payment", "Monthly payment", MONEY, example="1,450", width=14),
            Col("ends", "Paid off by", "month", hint="Month and year, like 06/2028", example="2028-06", width=12),
        ), "Add a loan", totals=("balance", "payment")),
         Section("equipment", "Equipment", (
             Col("item", "Equipment", hint="Trucks, mowers, machines, trailers", example="2022 Ford F-250",
                 required=True, width=30),
             Col("bought", "Year bought", "year", example="2022", width=12),
             Col("owned", "Owned, financed or leased", "choice", example="Financed",
                 choices=("Owned outright", "Financed", "Leased"), width=22),
             Col("value", "About what it's worth", MONEY, hint="Your best guess is fine", example="38,000", width=16),
         ), "Add equipment", totals=("value",))),
        doc_type="debt_schedule", checklist_words="debt schedule",
        filename="Debts and equipment (Tieout template).csv")
    return {t.key: t for t in (revenue, payroll, expenses, debts)}


def get(key: str, today: date | None = None) -> Template | None:
    return all_templates(today).get(key)


# ---------------------------------------------------------------- reading what people type

class Bad(ValueError):
    """A value that can't be read, with a plain-English fix."""


_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def parse_money(s: str) -> float:
    t = s.strip().lower().replace(",", "").replace("$", "").replace(" ", "").replace("usd", "")
    neg = t.startswith("(") and t.endswith(")") or t.startswith("-")
    t = t.strip("()-")
    mult = 1
    if t.endswith("k"):
        mult, t = 1_000, t[:-1]
    elif t.endswith("m"):
        mult, t = 1_000_000, t[:-1]
    try:
        v = float(t) * mult
    except ValueError:
        raise Bad("type a dollar amount, like 84,000") from None
    if not math.isfinite(v):           # float() also reads "nan" and "inf"
        raise Bad("type a dollar amount, like 84,000")
    return -v if neg else v


def parse_number(s: str) -> float:
    try:
        v = float(s.strip().replace(",", ""))
    except ValueError:
        raise Bad("type a number, like 2,000") from None
    if not math.isfinite(v):
        raise Bad("type a number, like 2,000")
    return v


def parse_year(s: str) -> int:
    t = s.strip()
    if not re.fullmatch(r"\d{4}", t) or not 1950 <= int(t) <= 2100:
        raise Bad("type a four-digit year, like 2024")
    return int(t)


def parse_month(s: str) -> str:
    """'2028-06', '6/2028', '06/28', 'June 2028', 'Jun 28' -> '2028-06'."""
    t = s.strip().lower().replace(".", "")
    m = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-\d{1,2})?", t)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
    elif m := re.fullmatch(r"(\d{1,2})[/-](\d{2}|\d{4})", t):
        mo, y = int(m.group(1)), int(m.group(2))
    elif m := re.fullmatch(r"([a-z]+),?\s*'?(\d{2}|\d{4})", t):
        mo, y = _MONTHS.get(m.group(1)[:3], 0), int(m.group(2))
    else:
        raise Bad("type a month and year, like 06/2028")
    y += 2000 if y < 100 else 0
    if not (1 <= mo <= 12 and 1950 <= y <= 2100):
        raise Bad("type a month and year, like 06/2028")
    return f"{y}-{mo:02d}"


def parse_choice(s: str, choices: tuple[str, ...]) -> str:
    for c in choices:
        if s.strip().lower() == c.lower():
            return c
    raise Bad("choose one of: " + ", ".join(choices))


def value(col: Col, s: str):
    """The typed text as a real value (float, int, 'YYYY-MM', a choice), or None when blank."""
    if not s.strip():
        return None
    if col.type == MONEY:
        return parse_money(s)
    if col.type == "number":
        return parse_number(s)
    if col.type == "year":
        return parse_year(s)
    if col.type == "month":
        return parse_month(s)
    if col.type == "choice":
        return parse_choice(s, col.choices)
    return s.strip()


def blank_data(t: Template) -> dict[str, list[dict]]:
    return {s.key: [] for s in t.sections}


def tidy(t: Template, data: dict | None) -> dict[str, list[dict]]:
    """Keep only known sections and columns, trim and cap every cell, drop rows that are all blank.
    Values stay as text, exactly as typed, so a half-finished draft is never rejected."""
    out = blank_data(t)
    for s in t.sections:
        keys = [c.key for c in s.cols]
        for row in ((data or {}).get(s.key) or [])[:MAX_ROWS]:
            if not isinstance(row, dict):
                continue
            r = {k: str(row.get(k) or "").strip()[:MAX_CELL] for k in keys}
            if any(r.values()):
                out[s.key].append(r)
    return out


@dataclass
class Problem:
    section: str
    row: int                   # 0-based
    col: str
    message: str


def check(t: Template, data: dict) -> list[Problem]:
    """Everything that would stop the rows being sent."""
    problems = []
    for s in t.sections:
        for i, row in enumerate(data.get(s.key, [])):
            for c in s.cols:
                raw = row.get(c.key, "")
                if not raw:
                    if c.required:
                        problems.append(Problem(s.key, i, c.key, "please fill this in"))
                    continue
                try:
                    v = value(c, raw)
                except Bad as exc:
                    problems.append(Problem(s.key, i, c.key, str(exc)))
                    continue
                if c.positive and v <= 0:
                    problems.append(Problem(s.key, i, c.key, "type an amount above zero"))
    return problems


def row_count(data: dict) -> int:
    return sum(len(v) for k, v in data.items() if not k.startswith("_"))


YEARS_KEY = "_years"   # stored beside a draft's rows: the year columns it was started with (not a section)


def draft_years(t: Template, data: dict | None) -> tuple[int, ...] | None:
    """The years a saved draft was typed against, so rows keep their year after the calendar moves on. None when the
    current columns already hold everything (including an empty draft).

    Drafts saved before the years were recorded are judged by their revenue columns: only a value in a year older than
    today's first column means the draft belongs to an earlier window, which then ends as late as it can while still
    showing that oldest value."""
    if not data or not row_count(data) or not t.years:
        return None
    if data.get(YEARS_KEY):
        years = tuple(int(y) for y in data[YEARS_KEY])
        return years if max(years) != max(t.years) else None
    found = sorted({int(k[4:]) for rows in data.values() if isinstance(rows, list) for r in rows if isinstance(r, dict)
                    for k, v in r.items() if re.fullmatch(r"rev_20\d{2}", k) and str(v or "").strip()})
    if not found or found[0] >= t.years[0]:
        return None
    end = min(t.years[-1], found[0] + len(t.years) - 1)
    return tuple(range(end - len(t.years) + 1, end + 1))


def for_draft(key: str, data: dict | None, today: date | None = None, sent_unchanged: bool = False) -> Template | None:
    """The template as this draft was started: its year columns stay put until the draft is sent. Once what's on the
    page has been sent (the sent document keeps every year), the columns follow the calendar again."""
    t = get(key, today)
    years = None if (not t or sent_unchanged) else draft_years(t, data)
    if years:
        t = get(key, date(max(years) + 1, 1, 1))
    return t


def with_years(t: Template, data: dict) -> dict:
    """Rows to save, with the year columns they belong to recorded beside them."""
    return {**data, YEARS_KEY: list(t.years)} if t.years and row_count(data) else data


def totals(t: Template, data: dict) -> dict[str, dict[str, float]]:
    """Section -> column -> total of the cells that can be read (unreadable ones are left out)."""
    out = {}
    for s in t.sections:
        cols = {c.key: c for c in s.cols}
        sums = {}
        for k in s.totals:
            total = 0.0
            for row in data.get(s.key, []):
                try:
                    total += value(cols[k], row.get(k, "")) or 0
                except Bad:
                    pass
            sums[k] = total
        out[s.key] = sums
    return out


def show(col: Col, raw: str) -> str:
    """Tidy display of a readable value: '84000' -> '84,000'. Unreadable text is shown as typed."""
    try:
        v = value(col, raw)
    except Bad:
        return raw
    if v is None:
        return ""
    if col.type in (MONEY, "number"):
        return f"{v:,.2f}".rstrip("0").rstrip(".") if v % 1 else f"{v:,.0f}"
    return str(v)


# ---------------------------------------------------------------- the CSV document it becomes

def marker(t: Template) -> str:
    """First line of every generated file. classify.py reads it; keep the two in step."""
    line = f"TIEOUT TEMPLATE {t.key} v{VERSION}"
    return line + (" years " + " ".join(map(str, t.years)) if t.years else "")


def _safe(s: str) -> str:
    # A cell starting with = + - @ is run as a formula by spreadsheet programs. Owner text is data, never a formula.
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def to_csv(t: Template, data: dict, room_name: str, who: str, synthetic: bool, when: datetime | None = None,
           *, source_note: str | None = None) -> bytes:
    """Export checked rows; an upload supplies its own source note instead of claiming portal authorship."""
    when = when or datetime.now()
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    if synthetic:
        w.writerow(["SYNTHETIC PRACTICE DATA - NOT REAL"])
    w.writerow([marker(t)])
    w.writerow([t.title, _safe(room_name)])
    if source_note is None:
        w.writerow([f"Filled in on the Tieout portal by {_safe(who)}, {when.strftime('%B %d, %Y').replace(' 0', ' ')}"])
    else:
        w.writerow([_safe(source_note)])
    sums = totals(t, data)
    for s in t.sections:
        w.writerow([])
        if len(t.sections) > 1:
            w.writerow([s.title])
        w.writerow([c.label for c in s.cols])
        for row in data.get(s.key, []):
            out = []
            for c in s.cols:
                v = value(c, row.get(c.key, ""))
                if v is None:
                    out.append("")
                elif c.type in (MONEY, "number"):
                    out.append(f"{v:.2f}".rstrip("0").rstrip("."))
                else:
                    out.append(_safe(str(v)))
            w.writerow(out)
        if s.totals:
            w.writerow(["Total"] + [f"{sums[s.key][c.key]:.2f}".rstrip("0").rstrip(".") if c.key in s.totals else ""
                                    for c in s.cols[1:]])
    return buf.getvalue().encode("utf-8")


# ---------------------------------------------------------------- Excel: the blank template and reading it back

def to_xlsx(t: Template) -> bytes:
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    start = wb.active
    start.title = "Start here"
    start.column_dimensions["A"].width = 100
    lines = [(t.title, Font(bold=True, size=16)), (t.why, None), ("", None), ("How to fill it in", Font(bold=True, size=13))]
    sheets = " and ".join(f"“{s.title}”" for s in t.sections)
    lines += [(f"1. Go to the {sheets} sheet{'s' if len(t.sections) > 1 else ''} (tabs at the bottom of the window).", None),
              ("2. Use one row for each line. The grey first row is an example: type over it or leave it, we skip it.", None),
              ("3. Rough numbers are fine. Leave a cell blank if you don't know.", None),
              ("4. Save the file. Then in your Tieout portal open Templates, choose "
               f"“{t.title}” and press “Upload your filled-in Excel file”.", None),
              ("", None),
              ("You'll see your rows on the page to check before anything is sent to us.", None)]
    for n, (text, font) in enumerate(lines, 1):
        cell = start.cell(n, 1, text)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        if font:
            cell.font = font

    head_fill, head_font = PatternFill("solid", fgColor="1F2A37"), Font(bold=True, color="FFFFFF")
    ex_font = Font(italic=True, color="7A828C")
    last = MAX_ROWS + 1
    for s in t.sections:
        ws = wb.create_sheet(s.title[:31])
        ws.freeze_panes = "A2"
        for j, c in enumerate(s.cols, 1):
            letter = ws.cell(1, j).column_letter
            h = ws.cell(1, j, c.label)
            h.fill, h.font = head_fill, head_font
            h.alignment = Alignment(wrap_text=True, vertical="center")
            if c.hint:
                h.comment = Comment(c.hint, "Tieout")
            ws.column_dimensions[letter].width = c.width
            ex = ws.cell(2, j, (EXAMPLE_PREFIX + c.example) if j == 1 else c.example)
            ex.font = ex_font
            rng = f"{letter}3:{letter}{last}"
            if c.type == "choice":
                dv = DataValidation(type="list", formula1='"' + ",".join(c.choices) + '"', allow_blank=True,
                                    showErrorMessage=True, errorTitle="Choose from the list",
                                    error="Please choose one of: " + ", ".join(c.choices))
            elif c.type == "year":
                dv = DataValidation(type="whole", operator="between", formula1="1950", formula2="2100", allow_blank=True,
                                    showErrorMessage=True, errorTitle="A year", error="Please type a four-digit year, like 2024.")
            elif c.type in (MONEY, "number"):
                dv = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="-1000000000", allow_blank=True,
                                    showErrorMessage=True, errorTitle="A number",
                                    error="Please type just the number, like 84000. No words.")
                for r in range(3, last + 1):
                    ws.cell(r, j).number_format = "#,##0.##"
            else:
                dv = None
            if dv:
                ws.add_data_validation(dv)
                dv.add(rng)
        ws.row_dimensions[1].height = 32

    tag = wb.create_sheet(MARKER_SHEET)
    tag.sheet_state = "hidden"
    tag.cell(1, 1, marker(t))
    for n, s in enumerate(t.sections, 2):
        tag.cell(n, 1, s.key)
        for j, c in enumerate(s.cols, 2):
            tag.cell(n, j, c.key)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _cell_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def from_xlsx(t: Template, data: bytes) -> dict[str, list[dict]]:
    """Rows from a filled-in Excel template. Raises Bad with a plain reason when it isn't this template."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True)
    except Exception:
        raise Bad("we couldn't open that file. Save it again in Excel (as .xlsx) and try once more.") from None
    names = {ws.title: ws for ws in wb.worksheets}
    tag = names.get(MARKER_SHEET)
    found = _cell_text(tag.cell(1, 1).value) if tag else ""
    m = re.fullmatch(r"TIEOUT TEMPLATE ([a-z_]+) v(\d+)(?: years((?: 20\d{2})+))?", found)
    if not m:
        raise Bad(f"that file isn't one of our templates. Download the blank “{t.title}” template from this page, "
                  "fill it in, and upload that.")
    if m.group(1) != t.key:
        other = get(m.group(1))
        raise Bad(f"that's our “{other.title if other else m.group(1)}” template. Open that template to upload it, "
                  f"or download the “{t.title}” one from this page.")
    if int(m.group(2)) != VERSION:
        raise Bad("that template version isn't supported. Download a fresh template and copy your rows into it.")
    years = tuple(int(y) for y in (m.group(3) or "").split())
    if years != t.years:
        raise Bad("that file uses different years from the current template. Download a fresh template and copy "
                  "each amount into its matching year column; keep the old file for any earlier years.")
    out = blank_data(t)
    for s in t.sections:
        ws = names.get(s.title[:31])
        if ws is None:
            raise Bad(f"the “{s.title}” sheet is missing from the file. Download a fresh template and copy your rows into it.")
        header = [_norm(v) for v in next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())]
        by_label = {_norm(c.label): c.key for c in s.cols}
        # An old or edited year heading must not silently become a different financial period.
        if any(re.search(r"\b20\d{2}\b", h) and h not in by_label for h in header):
            raise Bad("the year columns don't match this template. Download a fresh template and copy each amount "
                      "into its matching year column.")
        # Match columns by heading; a heading someone retyped falls back to its original position.
        pos = {}
        for j, h in enumerate(header):
            if h in by_label:
                pos[by_label[h]] = j
        for j, c in enumerate(s.cols):
            if re.search(r"\b20\d{2}\b", c.label) and c.key not in pos:
                raise Bad("the year columns are missing or changed. Download a fresh template and copy each amount "
                          "into its matching year column.")
            if c.key not in pos and j < len(header) and j not in pos.values():
                pos[c.key] = j
        for vals in ws.iter_rows(min_row=2, values_only=True):
            cells = {k: _cell_text(vals[j]) if j < len(vals) else "" for k, j in pos.items()}
            first = cells.get(s.cols[0].key, "")
            if first.startswith(EXAMPLE_PREFIX.strip()):
                continue
            if any(cells.values()):
                out[s.key].append(cells)
            if len(out[s.key]) > MAX_ROWS:
                raise Bad(f"the “{s.title}” sheet has more than {MAX_ROWS} rows. Export the full list as an ordinary "
                          "CSV or report from your bookkeeping system (not this Tieout template), and upload that "
                          "from Documents.")
    return tidy(t, out)
