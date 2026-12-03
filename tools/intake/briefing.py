"""The buyer summary: a short, no-names briefing a buyer can read in five minutes.

"Blind" means a buyer can't tell which business it is until they sign an NDA:
no company name, owner or employee names, customer names, or street address.
The blind check at the bottom scans the finished text for any of those and flags them.
"""
from __future__ import annotations

import io
import re
from datetime import date

from .figures import PNL_FIELDS, lines, payroll
from .valuation import BENCHMARKS


def _m(v: float) -> str:
    return f"${v / 1e6:.2f}M" if abs(v) >= 1e6 else f"${v:,.0f}"


def revenue_mix(chosen: dict | None) -> list[tuple[str, float]]:
    """The income lines above 'Total Income' on the P&L, e.g. Lawn maintenance / Installs."""
    if not chosen:
        return []
    out = []
    for label, value, _ in lines(chosen["doc"]["redacted_text"]):
        if any(re.search(p, label.lower()) for p in PNL_FIELDS["revenue"]):
            break
        if value > 0 and not re.fullmatch(r"(?i)income|revenue|sales", label):
            out.append((label, value))
    total = sum(v for _, v in out)
    return [(l, v / total) for l, v in out] if total else []


def build(a: dict, client: dict, show_issues: bool = True, show_price: bool = False) -> dict:
    p, tie, sde, latest = a["profile"], a["tie"], a["sde"], a["latest"]
    industry = BENCHMARKS.get(p.get("industry") or "", {}).get("name") or "Service"
    where = p.get("region") or a["state"] or "the United States"
    founded = f", in business since {p['founded']}" if p.get("founded") else ""
    title = f"{industry} business in {where}"

    trend = a["trend"]
    rev_latest = trend[-1][1] if trend else None
    staff, seasonal = a["payroll"].get("staff", 0), a["payroll"].get("seasonal", 0)
    cust = a["customers"]
    groups = cust.get("groups", []) if cust else []
    accounts = next((int(m.group(1)) for g in groups for m in [re.search(r"\((\d+) accounts?\)", g["name"])] if m), None)

    if p.get("description"):
        overview = p["description"]
    else:
        bits = [f"An established {industry.lower()} company in {where}{founded}."]
        if rev_latest:
            bits.append(f"Revenue was {_m(rev_latest)} in {trend[-1][0]}"
                        + (f", growing about {a['growth']:.0%} a year since {trend[0][0]}." if a["growth"] else "."))
        if staff or seasonal:
            bits.append(f"The team is {staff} year-round employees" + (f" plus {seasonal} seasonal crew." if seasonal else "."))
        if accounts:
            bits.append(f"It serves {accounts} residential accounts alongside a group of larger commercial customers.")
        overview = " ".join(bits)

    chosen = tie["by_year"][latest]["chosen"] if latest else None
    mix = revenue_mix(chosen)

    fin = []
    for r in tie["years"]:
        if not (r["full_year"] or r["status"] == "tax only") or not r["revenue"]:
            continue
        s = sde.get(r["year"])
        # Only show SDE for a year once someone has actually reviewed its add-backs
        reviewed = any(x["year"] == r["year"] and x["status"] != "proposed" for x in a["adjustments"])
        fin.append(dict(year=r["year"], revenue=r["revenue"].value,
                        source="tax return" if r["tax"].get("revenue") else "P&L",
                        sde=s["sde"] if s and reviewed else None,
                        sde_note="Not final" if s and not reviewed else "Not available"))
    addbacks = [x for x in a["adjustments"] if x["year"] == latest and x["counts"]]

    verified = []
    for r in tie["years"]:
        if r["status"] == "ties":
            verified.append(f"{r['year']} revenue in the books matches the filed tax return.")
    for r in tie["years"]:
        b = r["bank"]
        if b and b["ok"]:
            if b["pct"] is None:
                verified.append(f"Bank deposits and reported revenue for {len(b['months'])} months of {r['year']} "
                                "are both $0; a percentage comparison is not available.")
            else:
                verified.append(f"{len(b['months'])} months of {r['year']} bank deposits line up with reported revenue "
                                f"(within {abs(b['pct']):.0%}).")
    if addbacks:
        verified.append(f"{len(addbacks)} add-back(s) to earnings checked one by one against source documents.")
    verified.append("Financial figures here come from documents provided by the owner.")

    customers_txt = []
    named = cust.get("named", []) if cust else []
    if named and named[0]["pct"] is not None:      # None: a customer list with no amounts in it
        customers_txt.append(f"Largest customer: {named[0]['pct']:.0f}% of revenue.")
        top3 = sum(n["pct"] or 0 for n in named[:3])
        customers_txt.append(f"Top three customers: {top3:.0f}% of revenue.")
    if accounts:
        customers_txt.append(f"{accounts} residential accounts make up the rest.")

    ops = []
    o = a["payroll"].get("owner") if a["payroll"] else None
    if o:
        ops.append(f"The owner currently works in the business ({o['role'].lower()}).")
    if staff or seasonal:
        ops.append(f"{staff} year-round employees" + (f" and {seasonal} seasonal workers." if seasonal else "."))
    lease = next((d for d in a["live"] if d["doc_type"] == "lease"), None)
    if lease:
        end = date.fromisoformat(lease["lease_end"]).strftime("%B %Y") if lease.get("lease_end") else None
        ops.append("Operates from a leased facility" + (f"; current lease runs through {end}." if end else "."))
    if p.get("included"):
        ops.append(f"Included in the sale: {p['included']}")

    known = [i.title for i in a["issues"] if i.buyer_facing and i.status != "resolved"] if show_issues else []

    price = None
    if show_price and a["value"]:
        v = a["value"]
        price = (f"Indicative value {_m(v['likely_low'])} to {_m(v['likely_high'])}, based on {v['sde'] and _m(v['sde'])} "
                 f"of SDE and published multiples for sold {industry.lower()} businesses. An estimate, not an appraisal.")

    content = dict(title=title, overview=overview, mix=mix, fin=fin, latest=latest, addbacks=addbacks,
                   verified=verified, customers=customers_txt, ops=ops, reason=p.get("reason"),
                   known=known, price=price, synthetic=bool(client["is_synthetic"]))
    content["leaks"] = blind_check(content, a, client)
    return content


GENERIC = {"llc", "inc", "co", "company", "corp", "the", "and", "lawn", "landscape", "landscaping", "hvac",
           "plumbing", "heating", "air", "services", "service", "group", "synthetic", "residential", "crew",
           "seasonal", "owner", "people", "accounts", "total", "road", "street", "suite", "drive",
           "properties", "north", "south", "east", "west"}


def _text(content: dict) -> str:
    parts = [content["title"], content["overview"], content.get("reason") or "", content.get("price") or ""]
    parts += content["verified"] + content["customers"] + content["ops"] + content["known"]
    parts += [l for l, _ in content["mix"]]
    return "\n".join(parts)


def blind_check(content: dict, a: dict, client: dict) -> list[str]:
    """Names that must not appear in a blind summary. Returns any that do."""
    return names_in_text(_text(content), a, client)


def names_in_text(text: str, a: dict, client: dict) -> list[str]:
    """The room's names (business, owner, landlord, staff, named customers) that appear
    in a piece of text. Shared by the buyer summary and the AI analysis write-up."""
    names = set()
    for w in re.findall(r"[A-Za-z']{4,}", client["name"]):
        names.add(w)
    for d in a["live"]:
        if d["doc_type"] == "payroll":
            p = payroll(d)
            for r in [p.get("owner")] if p.get("owner") else []:
                names.update(re.findall(r"[A-Za-z']{3,}", r["name"]))
        for m in re.finditer(r"(?im)^(?:name|landlord|tenant|shareholder|address)\s*:\s*(.+)$", d["redacted_text"]):
            names.update(re.findall(r"[A-Za-z']{4,}", m.group(1)))
    for n in (a["customers"] or {}).get("named", []):
        names.update(re.findall(r"[A-Za-z']{4,}", n["name"]))
    for d in a["live"]:
        if d["doc_type"] == "payroll":
            for ln in d["redacted_text"].splitlines()[1:]:
                first = ln.split("|")[0].strip()
                if re.fullmatch(r"[A-Z][a-z]+ [A-Z][a-z]+", first):
                    names.update(first.split())
    names = {n for n in names if n.lower() not in GENERIC}
    return sorted(n for n in names if re.search(rf"\b{re.escape(n)}\b", text))


def to_docx(content: dict) -> bytes:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt, Inches

    d = docx.Document()
    for s in d.sections:
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Inches(1)
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Times New Roman", Pt(11)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    st.paragraph_format.space_after = Pt(4)

    def head(text, size=12):
        p = d.add_paragraph()
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(10), Pt(3)
        p.paragraph_format.keep_with_next = True
        r = p.add_run(text)
        r.bold, r.font.size = True, Pt(size)

    def bullet(text):
        p = d.add_paragraph(style="List Bullet")
        p.add_run(text)
        p.paragraph_format.space_after = Pt(2)

    if content["synthetic"]:
        p = d.add_paragraph()
        r = p.add_run("Practice document. Fictitious company.")
        r.italic, r.font.size = True, Pt(9)
    p = d.add_paragraph()
    r = p.add_run("CONFIDENTIAL BUSINESS SUMMARY")
    r.font.size = Pt(9)
    p = d.add_paragraph()
    r = p.add_run(content["title"])
    r.bold, r.font.size = True, Pt(16)
    d.add_paragraph(content["overview"])

    if content["fin"]:
        head("Financial summary")
        t = d.add_table(rows=1, cols=3)
        t.style = "Table Grid"
        for c, h in zip(t.rows[0].cells, ["Year", "Revenue", "Seller's discretionary earnings (SDE)"]):
            c.text = ""
            c.paragraphs[0].add_run(h).bold = True
        for row in content["fin"]:
            cells = t.add_row().cells
            cells[0].text = str(row["year"])
            cells[1].text = f"${row['revenue']:,.0f}" + (" (tax return)" if row["source"] == "tax return" else "")
            cells[2].text = f"${row['sde']:,.0f}" if row["sde"] is not None else row["sde_note"]
            for c in cells[1:]:
                c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for row in t.rows:
            for c, w in zip(row.cells, (Inches(0.9), Inches(2.6), Inches(3.0))):
                c.width = w
        if content["addbacks"]:
            p = d.add_paragraph()
            r = p.add_run(f"{content['latest']} SDE = net income plus: " +
                          "; ".join(f"{x['label']} ${x['amount']:,.0f}" for x in content["addbacks"]) + ".")
            r.font.size = Pt(9)
        if content["mix"]:
            p = d.add_paragraph()
            r = p.add_run("Revenue mix: " + ", ".join(f"{l} {s:.0%}" for l, s in content["mix"]) + ".")
            r.font.size = Pt(10)

    for heading, key in (("What has been checked", "verified"), ("Customers", "customers"),
                         ("Operations", "ops"), ("Items a buyer should know", "known")):
        if content[key]:
            head(heading)
            for b in content[key]:
                bullet(b)
    if content["reason"]:
        head("Reason for sale")
        d.add_paragraph(content["reason"])
    if content["price"]:
        head("Price guidance")
        d.add_paragraph(content["price"])

    p = d.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    r = p.add_run("Prepared by Tieout from the owner's records. Figures are unaudited. The business name and "
                  "full records are available after a signed confidentiality agreement.")
    r.italic, r.font.size = True, Pt(9)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
