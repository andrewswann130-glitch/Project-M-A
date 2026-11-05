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


def to_docx(a: dict, client: dict, prepared_by: str, sample: bool = False) -> bytes:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt

    d = docx.Document()
    for s in d.sections:
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Inches(1)
        if sample:                     # headers and footers repeat, so every printed page carries the label
            for part in (s.header, s.footer):
                run = part.paragraphs[0].add_run(SAMPLE_MARK)
                run.bold, run.font.size = True, Pt(9)
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Times New Roman", Pt(11)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    st.paragraph_format.space_after = Pt(4)

    def head(text, size=13):
        p = d.add_paragraph()
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(12), Pt(4)
        p.paragraph_format.keep_with_next = True
        r = p.add_run(text)
        r.bold, r.font.size = True, Pt(size)

    def para(text, size=11, italic=False, bold=False):
        p = d.add_paragraph()
        r = p.add_run(text)
        r.font.size, r.italic, r.bold = Pt(size), italic, bold
        return p

    def bullet(text):
        p = d.add_paragraph(style="List Bullet")
        p.add_run(text)
        p.paragraph_format.space_after = Pt(2)

    def table(header, rows, widths, right=()):
        t = d.add_table(rows=1, cols=len(header))
        t.style = "Table Grid"
        for c, h in zip(t.rows[0].cells, header):
            c.text = ""
            c.paragraphs[0].add_run(h).bold = True
        for row in rows:
            cells = t.add_row().cells
            for i, v in enumerate(row):
                cells[i].text = str(v)
                if i in right:
                    cells[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for r in t.rows:
            for c, w in zip(r.cells, widths):
                c.width = Inches(w)

    if client["is_synthetic"]:
        para("Practice document. Fictitious company.", 9, italic=True)
    para("SELL-READY REPORT · CONFIDENTIAL", 9)
    p = para(client["name"], 18, bold=True)
    para(f"Prepared {date.today():%B %d, %Y} · Records as of {a['as_of']:%B %d, %Y}", 10)

    r, v, vf = a["readiness"], a["value"], a["value_fixed"]
    head("Summary")
    para(f"Readiness score: {r['score']} / 100 ({r['label']}).", bold=True)
    for name, w, got in r["parts"]:
        bullet(f"{name}: {got} / {w}")
    if v:
        para(f"Indicative value, current: {_m(v['likely_low'])} to {_m(v['likely_high'])}.", bold=True)
        para(f"Indicative value after remediation of the findings below: {_m(vf['likely_low'])} to {_m(vf['likely_high'])} "
             f"(midpoint +{_m(vf['point'] - v['point'])}).")
        para(f"Basis: FY{a['latest']} seller's discretionary earnings (SDE) of {_m(v['sde'])} and SDE multiples for "
             f"comparable sold businesses ({v['basis']['source']}).", 10)

    head("Financial verification")
    for row in a["tie"]["years"]:
        taxrev = row["tax"].get("revenue") if row["tax"] else None
        if row["status"] == "ties":
            bullet(f"FY{row['year']}: revenue per financial statements ({_m(row['chosen']['revenue'].value)}) agrees to the tax return.")
        elif row["status"] == "off":
            bullet(f"FY{row['year']}: variance of {_m(row['chosen']['diff'])} between financial statements and tax return.")
        elif row["status"] == "tax only":
            bullet(f"FY{row['year']}: tax return received ({_m(taxrev.value)}); financial statements outstanding.")
        elif row["status"] == "no tax return":
            bullet(f"FY{row['year']}: financial statements received; tax return outstanding.")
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
             "non-recurring expenses.", 10)
        rows = []
        for y, s in sorted(a["sde"].items()):
            rows.append([y, _m(s["net_income"].value), _m(s["accepted"]), _m(s["sde"]),
                         f"{s['n_pending']} pending" if s["n_pending"] else "Decided"])
        table(["Year", "Net income", "Add-backs", "SDE", "Status"], rows, (0.7, 1.3, 1.2, 1.3, 1.5), right=(1, 2, 3))
        acc = [x for x in a["adjustments"] if x["counts"]]
        if acc:
            para("Accepted add-backs: " + "; ".join(f"{x['year']} {x['label']} {_m(x['amount'])}" for x in acc) + ".", 9)
        left_out = [x for x in a["adjustments"] if x["status"] == "proposed" or (x["status"] == "accepted" and not x["counts"])]
        if left_out:
            para(f"Not counted above: {len(left_out)} item(s) still undecided, unsupported or awaiting an overlap decision.", 9)

    head("Diligence findings and recommended actions")
    for i in a["issues"]:
        if i.kind == "missing":
            continue
        p = d.add_paragraph(style="List Bullet")
        p.add_run(f"{i.title} ").bold = True
        p.add_run(f"({i.severity}, {STATUS_WORDS.get(i.status, i.status).lower()}). ")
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
        bullet(step)

    p = d.add_paragraph()
    p.paragraph_format.space_before = Pt(16)
    r = p.add_run(SAMPLE_NO_ASSURANCE if sample else NO_ASSURANCE)
    r.italic, r.font.size = True, Pt(9)
    para(f"Prepared by {prepared_by}." if sample else f"Prepared by {prepared_by}, Tieout.", 9, italic=True)

    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
