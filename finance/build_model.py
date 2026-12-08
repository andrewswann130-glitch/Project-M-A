"""Builds finance/Tieout_Financial_Model.xlsx: a simple model of whether Tieout makes money.

Tabs: Summary (the answer), Inputs (every number we assumed), Monthly (12 months), Actuals (what really
happened), Checks (the math adds up). Every number outside Inputs and Actuals is a formula.

Run:  python finance/build_model.py
Test: python tools/tests/test_financial_model.py
"""
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter

OUT = Path(__file__).resolve().parent / "Tieout_Financial_Model.xlsx"
FONT, BLUE, GREEN, BLACK = "Arial", "0000FF", "008000", "000000"
USD = '$#,##0;($#,##0);"-"'
NUM1 = '#,##0.0;(#,##0.0);"-"'
NUM2 = '#,##0.00;(#,##0.00);"-"'
PCT = '0%;(0%);"-"'
INT = '#,##0;(#,##0);"-"'
MONTHS = ["Oct-26", "Nov-26", "Dec-26", "Jan-27", "Feb-27", "Mar-27",
          "Apr-27", "May-27", "Jun-27", "Jul-27", "Aug-27", "Sep-27"]

# key, label, (bad, expected, good), format, guess or fact, source / why
INPUTS = [
    ("What we charge", [
        ("fee", "Flat fee per business", (2500, 3500, 5000), USD, "Guess", "Between a freelance write-up ($200-750) and Layer8 ($2,500-5,000)"),
        ("pct", "Success fee when the business sells (not offered; see D-001)", (0, 0, 0), '0.0%', "Decision", "D-001 in docs/DECISIONS.md: no success fee, no licensed partner exists"),
        ("sale_price", "Typical sale price of a client's business", (250000, 350000, 500000), USD, "Fact (expected case)", "BizBuySell Q2 2026: $350K median for service businesses"),
        ("sell_rate", "Share of our clients whose business sells", (0.30, 0.50, 0.70), PCT, "Guess", "Many listed businesses never sell"),
        ("lag", "Months from our clean-up to a closed sale", (9, 6, 4), INT, "Guess", "BizBuySell: 155 days median on market, plus time to list"),
    ]),
    ("Finding customers", [
        ("reached", "Owners we reach each month", (40, 60, 80), INT, "Guess", "CPA referrals, chamber events, letters"),
        ("reply", "Share who ask for a free check-up", (0.03, 0.06, 0.10), PCT, "Guess", "No outreach yet"),
        ("close", "Check-ups that become paying clients (next month)", (0.20, 0.35, 0.50), PCT, "Guess", "No check-ups yet"),
    ]),
    ("Cost of one clean-up", [
        ("hours", "Our hours per business (review, intake, owner call)", (24, 15, 10), NUM1, "Guess", "Measure on the practice business by Oct 1"),
        ("check_hours", "Our hours per free check-up", (2, 1.5, 1), NUM1, "Guess", "30-minute call plus a quick look"),
        ("ai", "AI cost per business", (33, 16, 10), USD, "Fact (price) + guess (usage)", "Claude Opus 5.5: $4 / $20 per million tokens; 2-3 runs"),
        ("card_pct", "Card fee on the flat fee", (0.029, 0.029, 0.029), '0.0%', "Fact", "Stripe: 2.9% + $0.30"),
        ("wage", "What we value our time at", (25, 25, 25), USD, "Guess", "We aren't paid; this shows the real cost of our time"),
    ]),
    ("Monthly costs", [
        ("subs", "AI subscriptions (3 people x $120)", (360, 360, 360), USD, "Fact", "Class syllabus: Claude $100 + ChatGPT $20 per person"),
        ("tools", "Website, email, e-signature, file storage", (40, 20, 10), USD, "Guess", "Mostly free tiers"),
        ("marketing", "Marketing (letters, chamber dues, events)", (200, 150, 100), USD, "Guess", "Local chamber and printed letters"),
        ("start_cash", "Cash we put in to start", (300, 300, 300), USD, "Guess", "Team decision"),
    ]),
]

thin = Side(style="thin", color="000000")


def f(color=BLACK, bold=False, italic=False, size=10):
    return Font(name=FONT, color=color, bold=bold, italic=italic, size=size)


def header(ws, row, values):
    for i, v in enumerate(values, start=1):
        c = ws.cell(row=row, column=i, value=v)
        c.font = f(bold=True)
        c.border = Border(bottom=thin)
        c.alignment = Alignment(wrap_text=True, vertical="bottom")


def build():
    wb = Workbook()
    summ = wb.active
    summ.title = "Summary"

    # ---------------------------------------------------------------- Inputs
    inp = wb.create_sheet("Inputs")
    inp["A1"] = "Inputs: every number we assumed"
    inp["A1"].font = f(bold=True, size=12)
    inp["A3"] = "Which case? Type 1 (bad), 2 (expected) or 3 (good)"
    inp["A3"].font = f(bold=True)
    inp["C3"] = 2
    inp["C3"].font = f(BLUE, bold=True)
    inp["D3"] = '=CHOOSE($C$3,"Bad","Expected","Good")'
    inp["D3"].font = f(bold=True)
    header(inp, 5, ["Input", "", "Bad", "Expected", "Good", "Using", "Guess or fact", "Source / why"])
    ref, r = {}, 6
    for section, items in INPUTS:
        inp.cell(row=r, column=1, value=section).font = f(bold=True)
        r += 1
        for key, label, vals, fmt, status, why in items:
            inp.cell(row=r, column=1, value=label).font = f()
            for j, v in enumerate(vals):
                c = inp.cell(row=r, column=3 + j, value=v)
                c.font, c.number_format = f(BLUE), fmt
            c = inp.cell(row=r, column=6, value=f"=CHOOSE($C$3,C{r},D{r},E{r})")
            c.font, c.number_format = f(bold=True), fmt
            inp.cell(row=r, column=7, value=status).font = f()
            inp.cell(row=r, column=8, value=why).font = f()
            ref[key] = f"Inputs!$F${r}"
            r += 1
        r += 1
    last_input = r - 2
    for col, w in zip("ABCDEFGH", (48, 2, 11, 11, 11, 11, 22, 60)):
        inp.column_dimensions[col].width = w
    inp.freeze_panes = "A6"

    # ---------------------------------------------------------------- Monthly
    m = wb.create_sheet("Monthly")
    m["A1"] = "Month by month, Oct 2026 to Sep 2027"
    m["A1"].font = f(bold=True, size=12)
    m["A2"] = '="Showing the "&LOWER(Inputs!$D$3)&" case. Fractions are averages (0.5 client = one every two months)."'
    m["A2"].font = f(GREEN, italic=True)
    header(m, 4, ["", "Month #"] + MONTHS + ["Year total"])
    FIRST, LAST, TOT = 3, 14, 15
    for j in range(FIRST, LAST + 1):
        c = m.cell(row=4, column=j)
        m.cell(row=5, column=j, value=j - FIRST + 1).font = f(BLUE)
    m.cell(row=5, column=1, value="Month number").font = f()
    m.column_dimensions["A"].width = 44
    m.column_dimensions["B"].width = 3
    for j in range(FIRST, TOT + 1):
        m.column_dimensions[get_column_letter(j)].width = 10
    m.freeze_panes = "C6"
    L, row = {}, [6]
    col = get_column_letter

    def sec(title):
        row[0] += 1
        m.cell(row=row[0], column=1, value=title).font = f(bold=True)
        row[0] += 1

    def line(key, label, formula, fmt, total="sum", bold=False):
        r_ = row[0]
        L[key] = r_
        m.cell(row=r_, column=1, value=label).font = f(bold=bold)
        for j in range(FIRST, LAST + 1):
            c = col(j)
            prev = col(j - 1) if j > FIRST else None
            cell = m.cell(row=r_, column=j, value="=" + formula(c, prev))
            cell.font, cell.number_format = f(bold=bold), fmt
        if total:
            t = {"sum": f"=SUM({col(FIRST)}{r_}:{col(LAST)}{r_})", "last": f"={col(LAST)}{r_}",
                 "min": f"=MIN({col(FIRST)}{r_}:{col(LAST)}{r_})"}[total]
            cell = m.cell(row=r_, column=TOT, value=t)
            cell.font, cell.number_format = f(bold=bold), fmt
        row[0] += 1

    R = lambda k, c: f"{c}{L[k]}"  # noqa: E731

    sec("Customers")
    line("reached", "Owners reached", lambda c, p: ref["reached"], INT)
    line("checks", "Free check-ups", lambda c, p: f"{R('reached', c)}*{ref['reply']}", NUM1)
    line("clients", "New paying clients", lambda c, p: "0" if p is None else f"{R('checks', p)}*{ref['close']}", NUM2, bold=True)
    # a sale closes `lag` months after the clean-up: look back with OFFSET on the clients row
    line("sales", "Client businesses that sell", lambda c, p: (
        f"IF({c}$5>{ref['lag']},OFFSET({c}{L['clients']},0,-{ref['lag']})*{ref['sell_rate']},0)"), NUM2)

    sec("Money in")
    line("fees", "Flat fees", lambda c, p: f"{R('clients', c)}*{ref['fee']}", USD)
    line("cuts", "Success fee (not offered; D-001)", lambda c, p: f"{R('sales', c)}*{ref['sale_price']}*{ref['pct']}", USD)
    line("revenue", "Total money in", lambda c, p: f"{R('fees', c)}+{R('cuts', c)}", USD, bold=True)

    sec("Money out")
    line("card", "Card fees", lambda c, p: f"{R('fees', c)}*{ref['card_pct']}+{R('clients', c)}*0.3", USD)
    line("ai", "AI", lambda c, p: f"({R('clients', c)}+{R('checks', c)}*0.5)*{ref['ai']}", USD)
    line("monthly", "Monthly costs (subscriptions, tools, marketing)",
         lambda c, p: f"{ref['subs']}+{ref['tools']}+{ref['marketing']}", USD)
    line("costs", "Total money out", lambda c, p: f"{R('card', c)}+{R('ai', c)}+{R('monthly', c)}", USD, bold=True)

    sec("Cash")
    line("net", "Money in minus money out", lambda c, p: f"{R('revenue', c)}-{R('costs', c)}", USD, bold=True)
    line("cash", "Cash in the bank", lambda c, p: (f"{ref['start_cash']}+{R('net', c)}" if p is None
                                                     else f"{R('cash', p)}+{R('net', c)}"), USD, total="last")
    line("low", "Lowest cash so far", lambda c, p: f"MIN(${col(FIRST)}${L['cash']}:{c}{L['cash']})", USD, total="last")

    sec("Our time")
    line("hours", "Our hours", lambda c, p: (f"{R('clients', c)}*{ref['hours']}+{R('checks', c)}*{ref['check_hours']}"
                                             f"+{R('reached', c)}*10/60"), NUM1)
    line("time_cost", "Our time at our hourly value", lambda c, p: f"{R('hours', c)}*{ref['wage']}", USD)
    line("profit", "Profit after paying ourselves", lambda c, p: f"{R('net', c)}-{R('time_cost', c)}", USD, bold=True)

    # ---------------------------------------------------------------- Summary
    summ["A1"] = "Tieout: does it make money?"
    summ["A1"].font = f(bold=True, size=14)
    summ["A2"] = '="Showing the "&LOWER(Inputs!$D$3)&" case. To switch, type 1, 2 or 3 in Inputs, cell C3."'
    summ["A2"].font = f(GREEN, italic=True)
    rows = [
        ("One client", None, None),
        ("Flat fee we charge", f"={ref['fee']}", USD),
        ("Our costs for the job (our time, AI, card fee)", f"={ref['hours']}*{ref['wage']}+{ref['ai']}+{ref['fee']}*{ref['card_pct']}+0.3", USD),
        ("We keep from the flat fee", "=B5-B6", USD),
        ("Plus a success fee if the business sells (not offered; D-001)", f"={ref['sale_price']}*{ref['pct']}", USD),
        ("Success fee expected on average (not offered; D-001)", f"=B8*{ref['sell_rate']}", USD),
        ("Expected total per client", "=B7+B9", USD),
        ("", None, None),
        ("Running the company", None, None),
        ("Monthly costs", f"={ref['subs']}+{ref['tools']}+{ref['marketing']}", USD),
        ("Clients a month to cover them (flat fee only)", "=IF(B7<=0,\"never\",B13/B7)", NUM2),
        ("", None, None),
        ("First year (Oct 2026 to Sep 2027)", None, None),
        ("Paying clients", f"=Monthly!{col(TOT)}{L['clients']}", NUM1),
        ("Money from flat fees", f"=Monthly!{col(TOT)}{L['fees']}", USD),
        ("Money from a success fee (not offered; D-001)", f"=Monthly!{col(TOT)}{L['cuts']}", USD),
        ("Total money in", f"=Monthly!{col(TOT)}{L['revenue']}", USD),
        ("Lowest cash in the bank", f"=Monthly!{col(TOT)}{L['low']}", USD),
        ("Profit after paying ourselves", f"=SUM(Monthly!{col(FIRST)}{L['profit']}:{col(LAST)}{L['profit']})", USD),
        ("", None, None),
        ("All checks pass (see Checks tab)", "=Checks!B12", None),
    ]
    for i, (label, formula, fmt) in enumerate(rows):
        r_ = 4 + i
        summ.cell(row=r_, column=1, value=label).font = f(bold=formula is None and bool(label))
        if formula:
            c = summ.cell(row=r_, column=2, value=formula)
            c.font = f(bold=True)
            if fmt:
                c.number_format = fmt
    summ["A26"] = "There is no success fee (D-001): all revenue is the flat fee per business."
    summ["A27"] = "Blue numbers on Inputs are our guesses or sourced facts. Change them and everything updates."
    summ["A28"] = "Real results go on the Actuals tab. As of Sept 28, 2026 there are none."
    for a in ("A26", "A27", "A28"):
        summ[a].font = f(italic=True)
    summ.column_dimensions["A"].width = 54
    summ.column_dimensions["B"].width = 14

    # ---------------------------------------------------------------- Actuals
    act = wb.create_sheet("Actuals")
    act["A1"] = "Actuals: what really happened (nothing here is a guess)"
    act["A1"].font = f(bold=True, size=12)
    act["A2"] = "Type must be one of the list below. Nothing goes here unless it really happened."
    act["A2"].font = f(italic=True)
    header(act, 4, ["Type", "Count", "Amount ($)"])
    types = ["conversation", "check-up", "deposit", "paid client", "sale closed", "cost"]
    for i, t in enumerate(types):
        r_ = 5 + i
        act.cell(row=r_, column=1, value=t).font = f()
        c = act.cell(row=r_, column=2, value=f"=COUNTIF($B$14:$B$500,A{r_})")
        c.font, c.number_format = f(), INT
        c = act.cell(row=r_, column=3, value=f"=SUMIF($B$14:$B$500,A{r_},$D$14:$D$500)")
        c.font, c.number_format = f(), USD
    header(act, 13, ["Date", "Type", "Who (role, business, town)", "Amount ($)", "Where the proof is", "Notes"])
    for c_, w in zip("ABCDEF", (14, 16, 36, 12, 28, 44)):
        act.column_dimensions[c_].width = w

    # ---------------------------------------------------------------- Checks
    ck = wb.create_sheet("Checks")
    ck["A1"] = "Checks: the math adds up (all should say TRUE)"
    ck["A1"].font = f(bold=True, size=12)
    header(ck, 3, ["Check", "Result"])
    mc = lambda k, c: f"Monthly!{c}{L[k]}"  # noqa: E731
    lastc, totc = col(LAST), col(TOT)
    checks = [
        ("Case picked is 1, 2 or 3", "=OR(Inputs!$C$3=1,Inputs!$C$3=2,Inputs!$C$3=3)"),
        ("Every input in use matches the case picked",
         f"=SUMPRODUCT(ABS(Inputs!F7:F{last_input}-CHOOSE(Inputs!$C$3,Inputs!C7:C{last_input},Inputs!D7:D{last_input},Inputs!E7:E{last_input})))<0.000001"),
        ("Year-end cash = starting cash + money in - money out",
         f"=ABS({mc('cash', lastc)}-({ref['start_cash']}+{mc('revenue', totc)}-{mc('costs', totc)}))<0.01"),
        ("Flat fees = paying clients x fee", f"=ABS({mc('fees', totc)}-{mc('clients', totc)}*{ref['fee']})<0.01"),
        ("Success fee money = sales x sale price x fee (0, D-001)", f"=ABS({mc('cuts', totc)}-{mc('sales', totc)}*{ref['sale_price']}*{ref['pct']})<0.01"),
        ("Sales never exceed clients", f"={mc('sales', totc)}<={mc('clients', totc)}+0.0001"),
        ("Summary matches Monthly", f"=ABS(Summary!B20-{mc('revenue', totc)})<0.01"),
    ]
    for i, (label, formula) in enumerate(checks):
        ck.cell(row=4 + i, column=1, value=label).font = f()
        ck.cell(row=4 + i, column=2, value=formula).font = f(bold=True)
    ck["A12"] = "All checks pass"
    ck["A12"].font = f(bold=True)
    ck["B12"] = f"=AND(B4:B{3 + len(checks)})"
    ck["B12"].font = f(bold=True)
    ck.column_dimensions["A"].width = 60
    ck.column_dimensions["B"].width = 10

    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = False
    wb.save(OUT)
    return OUT


if __name__ == "__main__":
    print(f"wrote {build()}")
