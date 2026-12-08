"""Issues: what a buyer will worry about, found in the owner's own documents.

Each issue says how serious it is, what the buyer will ask, what the owner can do before
listing, and the exact words in the documents that raised it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .figures import customers, payroll, sentences_with


@dataclass
class Issue:
    severity: str          # "high" | "medium" | "low"
    title: str
    detail: str
    buyer_asks: str
    fix: str
    source: str = ""
    buyer_facing: bool = False   # True = a fact about the business a buyer should hear from us up front.
                                 # False = a mess to clean up before listing (not something to advertise).
    kind: str = ""               # stable id ("lease", "pnl_versions:2024") so a person's status sticks to it
    status: str = "open"         # open | fixing | resolved | accepted  (set by a person on the Issues page)
    status_note: str = ""
    source_docs: list[dict] = field(default_factory=list)

    @property
    def rank(self):
        return {"high": 0, "medium": 1, "low": 2}[self.severity]


# Each of these finds a keyword; figures.sentences_with() then takes the sentence around it.
OWNER_DEP_RE = re.compile(
    r"(?i)\b(?:(?:i|me)\s+(?:still\s+)?(?:do|run|handle|price|quote|bid)\b[^.\n]*\b(?:myself|every|all|most)"
    r"|only (?:call|talk to|deal with) (?:me|my cell)|never priced|relationships? (?:are|is) with me"
    r"|nobody else (?:can|knows))")
NOTICE_RE = re.compile(r"(?i)\b(?:cancel|terminat)\w*[^.\n]*?\b(\d{1,3})\s*days?\b")
ASSIGN_RE = re.compile(r"(?i)\bassign\w*[^.\n]*\bconsent\b")


def _money(v: float) -> str:
    return f"${v:,.0f}"


def _source_docs(source: str, docs: list[dict]) -> list[dict]:
    """The room's documents named in an issue's source text, in order. Sources join names with "; " or ", ", and a
    name can itself contain ", ", so a shorter name found inside a longer named document's span is not linked."""
    hits = []
    for doc in docs:
        name = doc.get("original_name")
        if not name:
            continue
        for m in re.finditer(rf"(?:^|(?<=[;,] )|(?<=[;,])){re.escape(name)}(?=:\s|[;,]\s|$)", source):
            hits.append((m.start(), m.end(), doc["id"], name))
    keep = [h for h in hits if not any(o[0] <= h[0] and h[1] <= o[1] and (o[1] - o[0]) > (h[1] - h[0]) for o in hits)]
    out, seen = [], set()
    for start, _, doc_id, name in sorted(keep):
        if doc_id not in seen:
            seen.add(doc_id)
            out.append({"id": doc_id, "name": name})
    return out


def build(docs: list[dict], tie: dict, items: list, adjustments: list[dict], as_of: date,
          statuses: dict | None = None) -> list[Issue]:
    """statuses: {kind: {"status":..., "note":...}} from store.issue_statuses - what a person has marked."""
    out: list[Issue] = []

    # 1. Customer concentration
    cust_docs = [d for d in docs if d["doc_type"] == "customer_list"]
    top = None
    if cust_docs:
        c = customers(sorted(cust_docs, key=lambda d: max(d["years"] or [0]))[-1])
        if c.get("named"):
            top = c["named"][0]
            if top["pct"] and top["pct"] >= 10:
                out.append(Issue(
                    "high" if top["pct"] >= 20 else "medium",
                    f"Customer concentration: {top['pct']:.0f}% of revenue from one customer",
                    f"{top['name']}: {_money(top['amount'])}. Lenders typically flag a single customer above 10-20% of revenue.",
                    "Revenue durability if the customer leaves after closing.",
                    "Extend the customer's contract term before listing and document that the relationship "
                    "doesn't depend only on the owner.",
                    f'{c["doc_name"]}: "{top["line"]}"', buyer_facing=True, kind="concentration"))

    # 2. Contracts that can be cancelled quickly - worse if it's the big customer's
    for d in docs:
        if d["doc_type"] != "contract":
            continue
        sentence, m = next(sentences_with(NOTICE_RE, d["redacted_text"]), (None, None))
        if m and int(m.group(1)) <= 90:
            big = top and top["name"].split()[0].lower() in d["redacted_text"].lower()
            out.append(Issue(
                "high" if big else "medium",
                f"{'Largest customer contract' if big else 'Customer contract'} terminable on {m.group(1)} days' notice",
                f"{d['original_name']} allows either party to terminate on short notice."
                + (" This is the largest customer by revenue." if big else ""),
                "Contracted vs. at-will revenue.",
                "Renew on a multi-year term, or obtain a letter of intent to continue.",
                f'{d["original_name"]}: "{" ".join(sentence.split())}"', buyer_facing=True, kind="contract"))

    # 3. Owner dependence
    for d in docs:
        sentence, m = next(sentences_with(OWNER_DEP_RE, d["redacted_text"]), (None, None))
        if m:
            out.append(Issue(
                "high", "Owner dependence",
                "Owner's notes indicate key functions (estimating, customer relationships) sit with the owner.",
                "Continuity of estimating and key accounts after transition.",
                "Train a successor on estimating, introduce them to key accounts, and document the estimating process.",
                f'{d["original_name"]}: "{" ".join(sentence.split())}"', buyer_facing=True, kind="owner"))
            break
    else:
        for d in docs:
            if d["doc_type"] == "payroll":
                p = payroll(d)
                o = p.get("owner")
                if o and re.search(r"(?i)estimat|sales|manager|lead", o["role"]):
                    out.append(Issue("medium", "Owner holds a key role",
                                     f"Payroll lists the owner as \"{o['role']}\".",
                                     "Coverage of the owner's role after transition.",
                                     "Name and train a successor before listing.",
                                     f'{p["doc_name"]}: "{o["line"]}"', buyer_facing=True, kind="owner"))
                    break

    # 4. Lease
    for d in docs:
        if d["doc_type"] != "lease":
            continue
        text = d["redacted_text"]
        assign = next((sentence for sentence, _ in sentences_with(ASSIGN_RE, text)), None)
        if d.get("lease_end"):
            end = date.fromisoformat(d["lease_end"])
            months = (end.year - as_of.year) * 12 + end.month - as_of.month
            if months <= 24:
                out.append(Issue(
                    "high" if months <= 12 else "medium",
                    f"Lease expires {end.strftime('%B %Y')}",
                    f"{max(months, 0)} months remaining."
                    + (" Assignment requires landlord consent." if assign else ""),
                    "Security of premises after closing.",
                    "Negotiate an extension and obtain written consent to assignment.",
                    f'{d["original_name"]}: "{" ".join(assign.split())}"' if assign else d["original_name"],
                    buyer_facing=True, kind="lease"))

    # 5. Numbers that don't agree
    for row in tie["years"]:
        vs = row["versions"]
        if len(vs) > 1:
            revs = [v["revenue"].value for v in vs if v["revenue"]]
            gap = max(revs) - min(revs) if revs else 0
            good = next((v for v in vs if v["ties"]), None)
            out.append(Issue(
                "medium", f"Conflicting {row['year']} P&L versions",
                f"Revenue differs by {_money(gap)} between versions."
                + (f" {good['doc']['original_name']} agrees to the tax return and is used." if good else ""),
                "Reliability of the financial statements.",
                "Bookkeeper to confirm the final version in writing; withdraw the other.",
                "; ".join(v["revenue"].source for v in vs if v["revenue"]), kind=f"pnl_versions:{row['year']}"))
        elif row["status"] == "off":
            v = row["chosen"]
            out.append(Issue(
                "high", f"{row['year']} revenue variance to tax return",
                f"Variance of {_money(v['diff'])}.",
                "Difference between books and filed return.",
                "CPA to reconcile in writing (timing, cash vs. accrual, or error).",
                f"{v['revenue'].source}; {row['tax']['revenue'].source}", kind=f"tie_off:{row['year']}"))
        excluded = row.get("bank_excluded", [])
        if excluded:
            out.append(Issue(
                "medium", f"{row['year']} bank totals need monthly detail",
                "One deposit total covers multiple months in each listed statement. These totals were excluded "
                "from the monthly comparison; no monthly amounts were assumed.",
                "Support for revenue in the individual months.",
                "Provide separate monthly bank statements, then reconcile their deposits to revenue.",
                "; ".join(item["figure"].source for item in excluded), kind=f"bank_periods:{row['year']}"))
        if row["bank"] and not row["bank"]["ok"]:
            b = row["bank"]
            if b["pct"] is None:
                out.append(Issue(
                    "high" if b["deposits"] < b["expected"] else "low",
                    f"{row['year']} deposits with zero reported revenue",
                    f"{len(b['months'])} months of deposits total {_money(b['deposits'])} against "
                    "$0 of reported revenue for the same months. A percentage comparison is not available.",
                    "Source of deposits when the financial statements report no revenue.",
                    "Reconcile deposits to invoices, loans and transfers for the affected months.",
                    ", ".join(f.doc_name for f in b["sources"]), kind=f"bank:{row['year']}"))
            else:
                out.append(Issue(
                    "high" if b["pct"] < 0 else "low",
                    f"{row['year']} deposits {'below' if b['pct'] < 0 else 'above'} reported revenue",
                    f"{len(b['months'])} months of deposits total {_money(b['deposits'])} against about "
                    f"{_money(b['expected'])} of revenue for the same months ({b['pct']:+.0%}).",
                    "Support for reported revenue." if b["pct"] < 0 else "Non-sales deposits (loans, transfers).",
                    "Reconcile deposits to invoices for the affected months.",
                    ", ".join(f.doc_name for f in b["sources"]), kind=f"bank:{row['year']}"))

    # 6. Personal expenses in the books
    latest = max((a["year"] for a in adjustments), default=None)
    personal = [a for a in adjustments if a["year"] == latest and a["label"] != "Owner's salary"
                and a["status"] != "rejected"]
    if personal:
        priced = [a for a in personal if a["amount"] is not None and not a.get("overlap_held")]
        unpriced = len(personal) - len(priced)
        detail = f"In {latest}: " + (f"{len(priced)} item(s) worth {_money(sum(a['amount'] for a in priced))}"
                                     if priced else "no priced items yet")
        detail += (f", plus {unpriced} identified by the owner without an amount" if unpriced else "") + "."
        out.append(Issue(
            "medium", "Personal expenses in operating costs", detail,
            "Documentation supporting each add-back.",
            "Assemble receipts for each item and discontinue personal expenses before listing.",
            "; ".join(a["source"] or "" for a in personal[:3]), kind="personal"))

    # 7. Missing documents
    missing = [i.label for i in items if not i.have]
    if missing:
        out.append(Issue("medium" if len(missing) > 2 else "low", f"{len(missing)} document{'s' if len(missing) != 1 else ''} outstanding",
                         ", ".join(missing) + ".", "Completeness of the diligence file.",
                         "Request from the owner, CPA or bank; required by lenders.", "Checklist",
                         kind="missing"))

    for i in out:
        st = (statuses or {}).get(i.kind)
        if st:
            i.status, i.status_note = st["status"], st.get("note") or ""
        i.source_docs = _source_docs(i.source, docs)
    return sorted(out, key=lambda i: (i.status in ("resolved", "accepted"), i.rank))


def live(issues: list[Issue]) -> list[Issue]:
    """Issues that still count against the business (not fixed, not knowingly accepted)."""
    return [i for i in issues if i.status not in ("resolved",)]
