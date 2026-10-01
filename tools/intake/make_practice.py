"""Builds a FAKE messy small business to test intake on: Hollins Creek Lawn & Landscape.

EVERYTHING HERE IS SYNTHETIC. The company, people, numbers, SSNs and account numbers are made up.
It exists so we can test without touching anyone's real records.

    .venv\\Scripts\\python.exe -m intake.make_practice

writes practice/SYNTHETIC_Hollins_Creek_Lawn/ (the files an owner might send) and
practice/SYNTHETIC_Hollins_Creek_Lawn_answer_key.json (what intake SHOULD find).

Planted problems (the answer key lists them):
  - 2023 P&L missing (only the tax return exists)
  - 2025 tax return missing (owner filed an extension)
  - bank statements for Dec 2025 and Mar 2026 missing
  - two different "final" P&Ls for 2024
  - the same May 2026 statement uploaded twice
  - lease runs out March 2027 and can't be assigned without the landlord's OK
  - a phone photo, a scanned PDF with no text, and an owner's notes file nobody can auto-sort
  - SSNs, an EIN, bank account and routing numbers, and a credit card number scattered around
"""
from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "practice" / "SYNTHETIC_Hollins_Creek_Lawn"
KEY = REPO / "practice" / "SYNTHETIC_Hollins_Creek_Lawn_answer_key.json"
CO = "Hollins Creek Lawn & Landscape LLC"
BANNER = "SYNTHETIC PRACTICE DOCUMENT - NOT A REAL COMPANY"
AS_OF = "2026-09-29"

EIN = "54-3170825"
OWNER_SSN = "219-44-8812"
ACCOUNT = "0038 4471 2290"
ROUTING = "051404260"
AMEX = "3782 822463 10005"   # a standard test card number, not a real card


def pdf(path: Path, lines: list[str], scanned: bool = False):
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)
    if scanned:
        # Just shapes, no text: what a phone scan looks like to a computer.
        c.setFillGray(0.85)
        c.rect(60, 120, 490, 600, fill=1, stroke=0)
        c.setFillGray(0.55)
        for i in range(30):
            c.rect(80, 680 - i * 18, 300 + (i * 37) % 150, 7, fill=1, stroke=0)
        c.save()
        return
    y = 750
    c.setFont("Helvetica", 8)
    c.drawString(40, 770, BANNER)
    c.setFont("Helvetica", 10)
    for line in lines:
        if y < 50:
            c.showPage()
            c.setFont("Helvetica", 10)
            y = 750
        c.drawString(40, y, line)
        y -= 14
    c.save()


def xlsx(path: Path, rows: list[list]):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append([BANNER])
    for r in rows:
        ws.append(r)
    wb.save(path)


def docx_file(path: Path, paras: list[str]):
    import docx
    d = docx.Document()
    d.add_paragraph(BANNER)
    for p in paras:
        d.add_paragraph(p)
    d.save(path)


def tax_return(year: int, receipts: int, officer: int, wages: int, income: int) -> list[str]:
    return [
        f"Form 1120-S   U.S. Income Tax Return for an S Corporation   {year}",
        "Department of the Treasury  Internal Revenue Service",
        f"For calendar year {year} or tax year beginning ________ , {year}, ending ________",
        f"Name: {CO}",
        f"Employer identification number: {EIN}",
        "Address: 412 Mill Pond Road, Buena Vista, VA 24416",
        f"1a Gross receipts or sales ........ {receipts:,}",
        f"2  Cost of goods sold ............... {int(receipts * .31):,}",
        f"7  Compensation of officers ......... {officer:,}",
        f"8  Salaries and wages ............... {wages:,}",
        f"13 Rents ............................ 38,400",
        f"21 Ordinary business income (loss) .. {income:,}",
        "Schedule K-1 (Form 1120-S)",
        f"Shareholder: Dale R. Hollins   SSN {OWNER_SSN}   Ownership 100%",
        "Schedule L  Balance Sheets per Books",
        "Total assets ...................... 412,880",
    ]


def pnl_rows(label: str, lines: list[tuple[str, int]]) -> list[list]:
    rows = [[CO], ["Profit and Loss"], [label], [], ["", "Total"]]
    for name, amt in lines:
        rows.append([name, amt])
    return rows


PNL_2024_A = [("Income", None), ("Lawn maintenance", 812400), ("Landscape installs", 301250),
              ("Snow removal", 44100), ("Total Income", 1157750), ("Cost of Goods Sold", 356120),
              ("Gross Profit", 801630), ("Expenses", None), ("Payroll expenses", 402300),
              ("Rent", 38400), ("Truck fuel & repairs", 71880), ("Owner auto", 18200),
              ("Meals & entertainment", 9150), ("Insurance", 27400), ("Total Expenses", 567330),
              ("Net Income", 234300)]
# The "v2" the owner's bookkeeper sent later: $12,650 less in installs revenue, same everything else.
PNL_2024_B = [(n, a - 12650 if n in ("Landscape installs", "Total Income", "Gross Profit", "Net Income") else a)
              for n, a in PNL_2024_A]


def statement(month_start: str, month_end: str, begin: int, dep: int, wd: int) -> list[str]:
    return [
        "FIRST VALLEY BANK   Business Checking",
        CO,
        "412 Mill Pond Road, Buena Vista, VA 24416",
        f"Account Number: {ACCOUNT}",
        f"Routing Number: {ROUTING}",
        f"Statement Period: {month_start} - {month_end}",
        f"Beginning Balance .................. ${begin:,}.00",
        f"Deposits and Other Credits ......... ${dep:,}.00",
        f"Withdrawals and Other Debits ....... ${wd:,}.00",
        f"Ending Balance ..................... ${begin + dep - wd:,}.00",
        "Deposits and Other Credits",
        f"  Mobile deposit - Riverside Commons HOA ....... {int(dep * .21):,}.00",
        f"  Card settlement - Square ..................... {int(dep * .44):,}.00",
        "Withdrawals and Other Debits",
        f"  ADP PAYROLL .................................. {int(wd * .52):,}.00",
        f"  Tuckahoe Properties - rent ................... 3,200.00",
        f"  Shell Oil 5561 ............................... {int(wd * .06):,}.00",
    ]


BANK_FILES = [  # (file name, period start, period end)  -- Dec 2025 and Mar 2026 deliberately missing
    ("Statement_2025-09.pdf", "09/01/2025", "09/30/2025"),
    ("stmt oct 2025.pdf", "10/01/2025", "10/31/2025"),
    ("Nov25.pdf", "11/01/2025", "11/30/2025"),
    ("bank jan.pdf", "01/01/2026", "01/31/2026"),
    ("02-2026 statement.pdf", "02/01/2026", "02/28/2026"),
    ("April.pdf", "04/01/2026", "04/30/2026"),
    ("stmt_2026_05.pdf", "05/01/2026", "05/31/2026"),
    ("June 2026 checking.pdf", "06/01/2026", "06/30/2026"),
    ("jul26.pdf", "07/01/2026", "07/31/2026"),
    ("Aug 2026.pdf", "08/05/2026", "09/04/2026"),   # bank cycle doesn't start on the 1st
]


def build() -> dict:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    key: dict = {"company": CO, "synthetic": True, "as_of": AS_OF, "files": {}}

    def expect(name, doc_type, years=(), months=(), needs_human=False, hidden=None):
        key["files"][name] = {"doc_type": doc_type, "years": list(years), "months": list(months),
                              "needs_human": needs_human, "hidden": hidden or {}}

    pdf(OUT / "scan_0012.pdf", tax_return(2023, 1082300, 95000, 253200, 188400))
    expect("scan_0012.pdf", "tax_return", [2023], hidden={"ein": 1, "ssn": 1})
    pdf(OUT / "taxes 2024 final.pdf", tax_return(2024, 1157750, 95000, 307300, 221650))  # P&L payroll 402,300 = officer 95,000 + wages 307,300
    expect("taxes 2024 final.pdf", "tax_return", [2024], hidden={"ein": 1, "ssn": 1})

    xlsx(OUT / "QB export FINAL.xlsx", pnl_rows("January - December 2024", PNL_2024_A))
    expect("QB export FINAL.xlsx", "pnl", [2024])
    xlsx(OUT / "QB export FINAL v2.xlsx", pnl_rows("January - December 2024", PNL_2024_B))
    expect("QB export FINAL v2.xlsx", "pnl", [2024])

    with open(OUT / "P and L 2025.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([BANNER])
        for r in pnl_rows("January - December 2025", [
                ("Lawn maintenance", 861900), ("Landscape installs", 322400), ("Snow removal", 18300),
                ("Total Income", 1202600), ("Cost of Goods Sold", 372800), ("Gross Profit", 829800),
                ("Expenses", None), ("Payroll expenses", 431000), ("Rent", 38400), ("Owner auto", 19650),
                ("Total Expenses", 598150), ("Net Income", 231650)]):
            w.writerow(["" if v is None else v for v in r])
    expect("P and L 2025.csv", "pnl", [2025])

    xlsx(OUT / "YTD thru Aug 2026.xlsx", pnl_rows("January - August 2026", [
        ("Total Income", 874300), ("Gross Profit", 603300), ("Net Income", 171200)]))
    expect("YTD thru Aug 2026.xlsx", "pnl", [2026])

    pdf(OUT / "Balance Sheet 12-31-2025.pdf", [
        CO, "Balance Sheet", "As of December 31, 2025", "ASSETS",
        f"  First Valley Bank checking (Account {ACCOUNT}) ..... 61,420",
        "  Trucks & equipment, net ............ 288,300", "Total Assets ........................ 421,550",
        "Total Liabilities ................... 164,200", "Total Equity ........................ 257,350"])
    expect("Balance Sheet 12-31-2025.pdf", "balance_sheet", [2025], hidden={"account": 1})

    balance = 48210
    for i, (name, start, end) in enumerate(BANK_FILES):
        dep, wd = 88000 + (i * 7919) % 41000, 81000 + (i * 5501) % 36000
        pdf(OUT / name, statement(start, end, balance, dep, wd))
        balance += dep - wd
        m, _, y = start.split("/")
        expect(name, "bank_statement", [int(y)], [f"{y}-{m}"], hidden={"account": 1, "routing": 1})
    shutil.copyfile(OUT / "stmt_2026_05.pdf", OUT / "stmt_2026_05 (1).pdf")
    expect("stmt_2026_05 (1).pdf", "bank_statement", [2026], ["2026-05"], hidden={"account": 1, "routing": 1})
    key["files"]["stmt_2026_05 (1).pdf"]["duplicate_of"] = "stmt_2026_05.pdf"

    xlsx(OUT / "Sales by Customer 2025.xlsx", [
        [CO], ["Sales by Customer Summary"], ["January - December 2025"], [],
        ["Customer", "Total", "% of total"],
        ["Riverside Commons HOA", 457000, "38.0%"], ["Buena Vista Parks & Rec", 132300, "11.0%"],
        ["Maury River Apartments", 96200, "8.0%"], ["Residential (212 accounts)", 517100, "43.0%"],
        ["TOTAL", 1202600, "100.0%"]])
    expect("Sales by Customer 2025.xlsx", "customer_list", [2025])

    with open(OUT / "payroll_summary_2025.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([BANNER])
        w.writerow(["Payroll Summary 2025", CO])
        w.writerow(["Employee", "Role", "SSN", "Pay Rate", "Hours Worked", "Gross Pay", "Federal Withholding", "Net Pay"])
        for row in [("Dale Hollins", "Owner / estimator", OWNER_SSN, "salary", 2600, 95000, 14200, 71400),
                    ("Marco Ruiz", "Crew lead", "412-55-0981", 24.50, 2210, 54145, 5400, 44100),
                    ("Tyler Beane", "Crew", "388-10-4417", 18.00, 1980, 35640, 2900, 29800),
                    ("Jess Alvarez", "Crew", "527-73-2046", 18.00, 1760, 31680, 2500, 26700),
                    ("Kim Hollins", "Office / billing", "219-44-9021", 21.00, 1500, 31500, 2600, 26100),
                    ("Seasonal crew (9 people)", "Crew", "", 17.00, 9800, 166600, 11900, 142300)]:
            w.writerow(row)
    expect("payroll_summary_2025.csv", "payroll", [2025], hidden={"ssn": 5})

    docx_file(OUT / "Shop lease signed.docx", [
        "COMMERCIAL LEASE AGREEMENT",
        "Landlord: Tuckahoe Properties LLC",
        f"Tenant: {CO}",
        "Premises: shop building and equipment yard at 412 Mill Pond Road, Buena Vista, VA 24416",
        "Term: The lease begins April 1, 2022 and expires on March 31, 2027.",
        "Base Rent: $3,200 per month, due on the first of each month.",
        "Assignment: Tenant may not assign this lease or sublet the Premises without Landlord's prior written consent.",
    ])
    expect("Shop lease signed.docx", "lease")
    key["files"]["Shop lease signed.docx"]["lease_end"] = "2027-03-31"

    docx_file(OUT / "mowing contract - Riverside HOA.docx", [
        "LAWN MAINTENANCE SERVICE AGREEMENT",
        f"This Service Agreement is made between Riverside Commons Homeowners Association and {CO}.",
        "Scope: weekly mowing, edging and leaf removal for all common areas, April through November.",
        "Price: $38,000 per month during the season.",
        "Either party may cancel with 30 days written notice.",
        "IN WITNESS WHEREOF the parties have signed below.",
    ])
    expect("mowing contract - Riverside HOA.docx", "contract")

    pdf(OUT / "truck loan docs.pdf", [], scanned=True)
    expect("truck loan docs.pdf", "other", needs_human=True)

    try:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (900, 1200), (236, 232, 222))
        d = ImageDraw.Draw(img)
        for i in range(24):
            d.rectangle([90, 120 + i * 40, 90 + 380 + (i * 53) % 300, 132 + i * 40], fill=(120, 116, 110))
        img.save(OUT / "IMG_4471.jpg", quality=80)
    except ImportError:  # Pillow not installed; any bytes will do, intake treats .jpg as a photo
        (OUT / "IMG_4471.jpg").write_bytes(b"\xff\xd8\xff\xe0 fake photo \xff\xd9")
    expect("IMG_4471.jpg", "other", needs_human=True)

    (OUT / "notes for whoever buys this.txt").write_text(
        f"{BANNER}\n\n"
        "Notes - Dale\n"
        "I still do almost every estimate myself and most of the big HOA folks only call my cell.\n"
        "Marco can run a crew but he's never priced a job.\n"
        f"The family beach trip in July went on the company Amex {AMEX}. My accountant says that's an add back.\n"
        "My truck and my wife's phone are also paid by the business.\n"
        f"If the bank needs it my social is {OWNER_SSN}.\n",
        encoding="utf-8")
    expect("notes for whoever buys this.txt", "other", needs_human=True, hidden={"card": 1, "ssn": 1})

    key["expected_missing"] = ["Profit & loss 2023", "Tax return 2025", "bank 2025-12", "bank 2026-03"]
    key["expected_warnings"] = [
        "two different profit & loss files for 2024",
        "stmt_2026_05 (1).pdf is the same file as stmt_2026_05.pdf",
        "lease ends March 2027",
        "needs a person: truck loan docs.pdf, IMG_4471.jpg, notes for whoever buys this.txt",
    ]
    # What the analysis pages (Numbers, Add-backs, Issues, Value) should find.
    key["expected_analysis"] = {
        "revenue": {"2023": 1082300, "2024": 1157750, "2025": 1202600},
        "pnl_2024_that_ties_to_tax_return": "QB export FINAL.xlsx",
        "pnl_2024_versions_differ_by": 12650,
        "addback_candidates_2025": {"Owner's salary": 95000, "Owner auto": 19650},
        "addback_candidates_2024": {"Owner's salary": 95000, "Owner auto": 18200, "Meals & entertainment": 9150},
        "sde_2025_if_salary_and_auto_accepted": 231650 + 95000 + 19650,
        # For the Scorecard page (tools/intake/scorecard.py): SDE once the legitimate add-backs are accepted,
        # and the issue kinds a good pipeline must find.
        "expected_sde": {"2025": 231650 + 95000 + 19650},
        "must_find": ["concentration", "contract", "owner", "lease", "pnl_versions:2024", "personal"],
        "top_customer_share_pct": 38.0,
        "issues": [
            "Riverside Commons HOA is 38% of revenue (customer concentration)",
            "That same customer's contract can be cancelled on 30 days notice",
            "Owner does almost all estimates (owner dependence)",
            "Owner personal expenses run through the business (add-backs to verify)",
            "Lease ends March 2027 and needs landlord consent to assign",
            "Two 2024 P&Ls that differ by $12,650",
        ],
    }
    KEY.write_text(json.dumps(key, indent=2), encoding="utf-8")
    return key


if __name__ == "__main__":
    k = build()
    print(f"Wrote {len(k['files'])} fake files to {OUT}")
    print(f"Answer key: {KEY}")
