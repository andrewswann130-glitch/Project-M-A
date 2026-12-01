"""The owner's Sell-Ready Report: what the owner gets for the flat fee.

Unlike the buyer summary, this one is for the owner, so it uses their business name. It answers
the three things owners told us they don't know: what's the business worth, what will scare a buyer,
and what to do about it before listing.
"""
from __future__ import annotations

import io
from datetime import date

NO_ASSURANCE = (
    "Important: Tieout organized and compared the records you gave us. We did not audit, review or compile your "
    "financial statements and we give no assurance on them. The value range is an estimate based on published sale "
    "data for similar businesses. It is not an appraisal, and it is not legal, tax or investment advice. The asking "
    "price should be set with a licensed business broker, and tax or legal questions should go to your CPA or attorney.")

# The public sample states the same limits without the words the public site avoids.
SAMPLE_NO_ASSURANCE = (
    "Important: this is a sample built on a fictitious company. Tieout organizes and compares the records an owner "
    "provides. Tieout is not a CPA firm and gives no assurance on financial statements. The value range is an estimate "
    "based on published sale data for similar businesses. It is not an appraisal, and it is not legal, tax or investment "
    "advice. An asking price should be set with a licensed business broker, and tax or legal questions should go to a CPA "
    "or attorney."
)
SAMPLE_MARK = "SYNTHETIC SAMPLE: fictitious company, not a real report or customer"

STATUS_WORDS = {"open": "Open", "fixing": "In progress", "resolved": "Resolved", "accepted": "Accepted as-is"}


def _m(v):
    return "-" if v is None else f"${v:,.0f}"


NAVY, MUTED, OK, BAD, WARN = "0F2138", "4A5872", "0B7550", "B42331", "8A5A00"
OK_BG, BAD_BG, WARN_BG, BAND = "E6F6EE", "FDECED", "FDF4E1", "EEF0FE"
SEVERITY_WORDS = {"high": "High", "medium": "Medium", "low": "Low"}


def top_actions(a: dict, n: int = 3) -> list:
    """The few things to do first: open findings, most severe first, then the oldest outstanding requests."""
    open_issues = sorted((i for i in a["issues"] if i.kind != "missing" and i.status in ("open", "fixing")), key=lambda i: i.rank)
    return open_issues[:n]


def to_docx(a: dict, client: dict, prepared_by: str, sample: bool = False) -> bytes:
    import docx
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    d = docx.Document()
    for s in d.sections:
        s.left_margin = s.right_margin = Inches(0.9)
        s.top_margin = s.bottom_margin = Inches(0.8)
        if sample:                     # headers and footers repeat, so every printed page carries the label
            for part in (s.header, s.footer):
                run = part.paragraphs[0].add_run(SAMPLE_MARK)
                run.bold, run.font.size = True, Pt(9)
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    st.font.color.rgb = RGBColor.from_string(NAVY)
    st.paragraph_format.space_after = Pt(4)
    st.paragraph_format.line_spacing = 1.12

    def shade(cell, fill):
        tc = cell._tc.get_or_add_tcPr()
        sh = OxmlElement("w:shd")
        sh.set(qn("w:val"), "clear"), sh.set(qn("w:color"), "auto"), sh.set(qn("w:fill"), fill)
        tc.append(sh)

    def no_borders(t):
        tbl = t._tbl.tblPr
        borders = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            el = OxmlElement(f"w:{edge}")
            el.set(qn("w:val"), "nil")
            borders.append(el)
        tbl.append(borders)

    def head(text, size=14):
        p = d.add_paragraph()
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(16), Pt(6)
        p.paragraph_format.keep_with_next = True
        r = p.add_run(text)
        r.bold, r.font.size, r.font.color.rgb = True, Pt(size), RGBColor.from_string(NAVY)
        return p

    def para(text, size=10.5, italic=False, bold=False, color=None):
        p = d.add_paragraph()
        r = p.add_run(text)
        r.font.size, r.italic, r.bold = Pt(size), italic, bold
        if color:
            r.font.color.rgb = RGBColor.from_string(color)
        return p

    def bullet(text, style="List Bullet"):
        p = d.add_paragraph(style=style)
        p.add_run(text)
        p.paragraph_format.space_after = Pt(2)
        return p

    def cell_text(cell, text, bold=False, size=10, color=None, right=False):
        cell.text = ""
        para_ = cell.paragraphs[0]
        r = para_.add_run(str(text))
        r.bold, r.font.size = bold, Pt(size)
        if color:
            r.font.color.rgb = RGBColor.from_string(color)
        if right:
            para_.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    def table(header, rows, widths, right=(), fills=None):
        t = d.add_table(rows=1, cols=len(header))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.LEFT
        for i, (c, h) in enumerate(zip(t.rows[0].cells, header)):
            cell_text(c, h, bold=True, size=9.5, color=MUTED, right=i in right)
            shade(c, "F4F6FA")
        for n, row in enumerate(rows):
            cells = t.add_row().cells
            for i, v in enumerate(row):
                cell_text(cells[i], v, right=i in right)
            if fills and fills[n]:
                col, fill, color = fills[n]
                shade(cells[col], fill)
                for r in cells[col].paragraphs[0].runs:
                    r.font.color.rgb, r.bold = RGBColor.from_string(color), True
        for r in t.rows:
            for c, w in zip(r.cells, widths):
                c.width = Inches(w)
        d.add_paragraph().paragraph_format.space_after = Pt(2)     # breathing room before the notes that follow
        return t

    # ---------------- cover block
    if client["is_synthetic"]:
        para("Practice document. Fictitious company.", 9, italic=True, color=MUTED)
    para("SELL-READY REPORT · CONFIDENTIAL", 9, bold=True, color=MUTED)
    para(client["name"], 24, bold=True)
    para(f"Prepared {date.today():%B %d, %Y} · Records as of {a['as_of']:%B %d, %Y}", 10, color=MUTED)

    r, v, vf = a["readiness"], a["value"], a["value_fixed"]

    # ---------------- at a glance: three figures side by side, then the score as a bar
    head("Summary")
    glance = d.add_table(rows=2, cols=3)
    no_borders(glance)
    acts = top_actions(a)
    figures = [("Readiness score", f"{r['score']} / 100", r["label"]),
               ("Indicative value, current", f"{_m(v['likely_low'])} – {_m(v['likely_high'])}" if v else "Not yet",
                f"After the fixes below: {_m(vf['likely_low'])} – {_m(vf['likely_high'])}" if v else "Needs adjusted earnings first"),
               ("Findings to act on", str(len([i for i in a["issues"] if i.kind != "missing" and i.status in ("open", "fixing")])),
                f"{sum(1 for i in acts if i.severity == 'high')} high priority among the first three" if acts else "None open")]
    for col, (label, big, small) in enumerate(figures):
        top, bottom = glance.rows[0].cells[col], glance.rows[1].cells[col]
        shade(top, BAND), shade(bottom, BAND)
        cell_text(top, label, size=9, color=MUTED)
        cell_text(bottom, big, bold=True, size=15)
        sp = bottom.add_paragraph()
        rr = sp.add_run(small)
        rr.font.size, rr.font.color.rgb = Pt(8.5), RGBColor.from_string(MUTED)
    para("", 4)
    # The readiness score as twenty segments, filled in proportion: readable in print and in black and white.
    bar = d.add_table(rows=1, cols=20)
    no_borders(bar)
    bar.autofit = False
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    bar._tbl.tblPr.append(layout)
    filled = round(r["score"] / 5)
    for gc in bar._tbl.tblGrid.findall(qn("w:gridCol")):
        gc.set(qn("w:w"), str(int(Inches(0.335).twips)))
    for i, c in enumerate(bar.rows[0].cells):
        c.width = Inches(0.335)
        shade(c, "4338CA" if i < filled else "DDE3EC")
        cell_text(c, "", size=3)
    para(f"{r['score']} of 100 points ({r['label']}). How the score is made up:", 9, color=MUTED)
    for name, w, got in r["parts"]:
        bullet(f"{name}: {got} / {w}")
    if v:
        para(f"Indicative value after remediation of the findings below: {_m(vf['likely_low'])} to {_m(vf['likely_high'])} "
             f"(midpoint +{_m(vf['point'] - v['point'])}).")
        para(f"Basis: FY{a['latest']} seller's discretionary earnings (SDE) of {_m(v['sde'])} and SDE multiples for "
             f"comparable sold businesses ({v['basis']['source']}).", 9, color=MUTED)
    if acts:
        head("Do these first", 12)
        for i in acts:
            p = bullet("", style="List Number")
            p.add_run(f"{i.title}. ").bold = True
            p.add_run(i.fix)

    # ---------------- financial verification: one row per year, the result cell coloured by meaning
    head("Financial verification")
    rows, fills = [], []
    for row in a["tie"]["years"]:
        taxrev = row["tax"].get("revenue") if row["tax"] else None
        fs = row["chosen"]["revenue"].value if row.get("chosen") and row["chosen"].get("revenue") else None
        diff = row["chosen"].get("diff") if row.get("chosen") else None
        word, fill = {"ties": ("Agrees", (OK_BG, OK)), "off": ("Differs", (BAD_BG, BAD)),
                      "tax only": ("Statements outstanding", (WARN_BG, WARN)),
                      "no tax return": ("Return outstanding", (WARN_BG, WARN))}.get(row["status"], (row["status"].capitalize(), None))
        months = row["chosen"].get("months") if row.get("chosen") else None
        fs_text = _m(fs) + (f" ({months} months)" if fs is not None and months and months != 12 else "")
        # The difference is shown as computed: a year that agrees can still differ by up to the tolerance.
        rows.append([f"FY{row['year']}", fs_text, _m(taxrev.value if taxrev else None),
                     _m(diff) if row["status"] in ("off", "ties") and diff is not None else "-", word])
        fills.append((4, *fill) if fill else None)
    if rows:
        table(["Year", "Financial statements", "Tax return", "Difference", "Result"], rows,
              (0.8, 1.6, 1.4, 1.2, 1.7), right=(1, 2, 3), fills=fills)
    for row in a["tie"]["years"]:
        if row["status"] == "ties":
            bullet(f"FY{row['year']}: revenue per financial statements ({_m(row['chosen']['revenue'].value)}) agrees to the tax return.")
        elif row["status"] == "off":
            bullet(f"FY{row['year']}: variance of {_m(row['chosen']['diff'])} between financial statements and tax return.")
        if row["bank"]:
            b = row["bank"]
            if b["pct"] is None:
                bullet(f"FY{row['year']}: {len(b['months'])} months of bank deposits total {_m(b['deposits'])} "
                       "against zero reported revenue. "
                       + ("The amounts agree. " if b["ok"] else "The amounts differ. ")
                       + "A percentage comparison is not available.")
            else:
                bullet(f"FY{row['year']}: {len(b['months'])} months of bank deposits "
                       + ("consistent with" if b["ok"] else "inconsistent with") + f" reported revenue ({b['pct']:+.0%}).")
        if row.get("bank_excluded"):
            bullet(f"FY{row['year']}: multi-month bank totals were excluded from the monthly comparison. "
                   "Separate monthly statements are needed: "
                   + "; ".join(item["doc"]["original_name"] for item in row["bank_excluded"]) + ".")

    if a["sde"]:
        head("Adjusted earnings (SDE)")
        para("Seller's discretionary earnings: net income plus owner compensation and documented personal or "
             "non-recurring expenses.", 9.5, color=MUTED)
        rows = []
        for y, s in sorted(a["sde"].items()):
            rows.append([y, _m(s["net_income"].value), _m(s["accepted"]), _m(s["sde"]),
                         f"{s['n_pending']} pending" if s["n_pending"] else "Decided"])
        table(["Year", "Net income", "Add-backs", "SDE", "Status"], rows, (0.8, 1.5, 1.4, 1.5, 1.5), right=(1, 2, 3))
        acc = [x for x in a["adjustments"] if x["counts"]]
        if acc:
            para("Accepted add-backs: " + "; ".join(f"{x['year']} {x['label']} {_m(x['amount'])}" for x in acc) + ".", 9)
        left_out = [x for x in a["adjustments"] if x["status"] == "proposed" or (x["status"] == "accepted" and not x["counts"])]
        if left_out:
            para(f"Not counted above: {len(left_out)} item(s) still undecided, unsupported or awaiting an overlap decision.", 9)

    head("Diligence findings and recommended actions")
    for i in sorted((i for i in a["issues"] if i.kind != "missing"), key=lambda i: (i.status in ("resolved", "accepted"), i.rank)):
        p = d.add_paragraph(style="List Bullet")
        tag = p.add_run(f"{SEVERITY_WORDS.get(i.severity, i.severity)} · ")
        tag.bold, tag.font.color.rgb = True, RGBColor.from_string({"high": BAD, "medium": WARN}.get(i.severity, MUTED))
        p.add_run(f"{i.title} ").bold = True
        p.add_run(f"({STATUS_WORDS.get(i.status, i.status).lower()}). ")
        p.add_run(f"{i.detail} Recommended action: {i.fix}")
        if i.status_note:
            p.add_run(f" Note: {i.status_note}").italic = True

    todo = [q for q in a["requests"] if q["status"] in ("open", "sent")]
    if todo:
        head("Outstanding items")
        for q in todo:
            bullet(q["text"])

    head("Next steps")
    for step in ("Provide the outstanding items and begin the recommended actions marked Open.",
                 "This report and the indicative value are updated as items are received.",
                 "At a readiness score of 85 or above, the blind buyer summary and organized records are provided to "
                 "a licensed broker of the owner's choosing to set the asking price and market the business."):
        bullet(step, style="List Number")

    p = d.add_paragraph()
    p.paragraph_format.space_before = Pt(18)
    r = p.add_run(SAMPLE_NO_ASSURANCE if sample else NO_ASSURANCE)
    r.italic, r.font.size, r.font.color.rgb = True, Pt(8.5), RGBColor.from_string(MUTED)
    para(f"Prepared by {prepared_by}." if sample else f"Prepared by {prepared_by}, Tieout.", 9, italic=True, color=MUTED)

    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
