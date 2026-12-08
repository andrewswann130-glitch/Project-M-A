"""Add-backs and SDE (seller's discretionary earnings).

SDE is the number small businesses are priced on:
    SDE = net income + owner's salary + personal or one-time costs run through the business

Our job: find every candidate, show where it came from, and let a PERSON accept or reject each one.
Buyers' biggest complaint about broker listings is "wishful" add-backs (see the Sept 23 market scan),
so nothing counts toward SDE until someone on our team accepts it, and every accepted one has a receipt.
"""
from __future__ import annotations

import re
from functools import lru_cache
from itertools import combinations

from . import store
from .figures import expense_lines, payroll, sentences_with

# (pattern on the P&L line label, why it might be an add-back)
RULES = [
    (r"\bowner\b|personal|family|shareholder", "Personal expense. Receipts required."),
    (r"meals|entertainment", "Partly personal. Personal share only."),
    (r"depreciation|amortization", "Non-cash expense."),
    (r"^interest(?: expense)?$", "Financing cost. Excluded from SDE."),
    (r"charit|donation|contribution", "Discretionary expense."),
    (r"one[- ]time|non-?recurring|settlement|moving|relocation", "Non-recurring expense."),
]

# Phrases in an owner's notes that point at personal spending (amount unknown until we ask)
# The keyword only; figures.sentences_with() takes the sentence around it.
MENTION_RE = re.compile(
    r"(?i)\b(beach trip|vacation|family trip|personal|my wife'?s|my husband'?s|my kids?'?|"
    r"my truck|my phone|my car|country club|boat)\b")


# A summary P&L has a few dozen expense lines. A document with more matches than this is a ledger or a detail
# export sorted as a P&L: its thousands of "vehicle" and "meals" rows are transactions, not add-backs, and proposing
# them all froze every page of the room (Dec 8, 2026: 7,000+ proposals, each compared with every other).
MAX_AUTO_PER_DOC = 40
# annotate() compares records pairwise within a year.
# shortcut: only the first OVERLAP_MAX records of a year are checked for overlaps, raise it if a real room needs more.
OVERLAP_MAX = 250


def candidates(tie: dict, docs: list[dict], skipped: list[str] | None = None) -> list[dict]:
    """Proposed add-backs. A document with more than MAX_AUTO_PER_DOC matches proposes none; its name goes in `skipped`."""
    out = []
    skipped = [] if skipped is None else skipped
    pays = {y: payroll(d) for d in docs if d["doc_type"] == "payroll" for y in d["years"]}
    for row in tie["years"]:
        y, chosen = row["year"], row["chosen"]
        if not chosen or not row["full_year"]:
            continue
        # 1. The owner's own salary
        pay = pays.get(y) or {}
        officer = row["tax"].get("officer_comp") if row["tax"] else None
        if pay.get("owner"):
            o = pay["owner"]
            out.append(dict(year=y, label="Owner's salary", amount=o["pay"],
                            reason="Owner compensation. Confirm it is included in P&L payroll.",
                            source=f'{pay["doc_name"]}: "{o["line"]}"'))
        elif officer:
            out.append(dict(year=y, label="Owner's salary", amount=officer.value,
                            reason="Officer compensation per tax return.",
                            source=officer.source))
        # 2. P&L lines that look personal or one-time
        lines = []
        for f in expense_lines(chosen["doc"]):
            for pat, why in RULES:
                if re.search(pat, f.label.lower()):
                    lines.append(dict(year=y, label=f.label, amount=f.value, reason=why, source=f.source))
                    break
            if len(lines) > MAX_AUTO_PER_DOC:
                break                       # a ledger: no need to read the other thousands of rows
        if len(lines) > MAX_AUTO_PER_DOC:
            skipped.append(chosen["doc"]["original_name"])
        else:
            out += lines
    # 3. Things the owner mentioned in notes, with no amount yet
    latest = max((r["year"] for r in tie["years"] if r["full_year"]), default=None)
    if latest:
        for d in docs:
            if d["doc_type"] in ("other", "contract") and d["redacted_text"]:
                mentions = []
                for found, _ in sentences_with(MENTION_RE, d["redacted_text"]):
                    sentence = " ".join(found.split())
                    short = re.sub(r"\s*\[[A-Z ]+HIDDEN\]|\s*\[ACCOUNT[^\]]*\]", "", sentence).rstrip(" .")
                    mentions.append(dict(year=latest, label=f"Per owner notes: {short[:80]}", amount=None,
                                         reason="Owner-identified personal expense. Amount, support and year to be confirmed.",
                                         source=f'{d["original_name"]}: "{sentence}"'))
                    if len(mentions) > MAX_AUTO_PER_DOC:
                        break
                if len(mentions) > MAX_AUTO_PER_DOC:
                    skipped.append(d["original_name"])
                else:
                    out += mentions
    return out


def sync(conn, client_id: int, tie: dict, docs: list[dict], skipped: list[str] | None = None) -> int:
    """Add any new candidates to the store. Never touches ones a person already decided on."""
    return sum(store.add_adjustment(conn, client_id, kind="auto", **c) for c in candidates(tie, docs, skipped))


# ---- what supports an add-back, and which ones may be the same expense ----

MENTION = "Per owner notes"       # a sentence in the owner's notes: it points at a cost, it doesn't prove one
_STOP = {"the", "a", "an", "on", "in", "of", "to", "for", "and", "or", "my", "our", "per", "owner", "owners", "note", "notes", "company", "business",
         "went", "paid", "charged", "by", "from", "with", "at", "was", "were", "is", "are", "also", "that", "this", "it", "card", "expense",
         "expenses", "cost", "costs", "personal"}
_SAME = {"vacation": "trip", "travel": "trip", "truck": "vehicle", "pickup": "vehicle", "car": "vehicle", "auto": "vehicle", "cell": "phone"}


@lru_cache(maxsize=8192)
def _words(label: str) -> frozenset[str]:
    out = set()
    for w in re.findall(r"[a-z]+", label.lower()):
        w = re.sub(r"(?<=[a-z]{3})s$", "", w) if w not in _SAME else w
        if w not in _STOP and len(w) > 2:
            out.add(_SAME.get(w, w))
    return frozenset(out)


def _quoted(source: str | None) -> str | None:
    m = re.search(r'"(.+)"', source or "", re.S)
    return m.group(1) if m else None


def evidence(a: dict, docs: list[dict]) -> dict | None:
    """The live document in this room behind an add-back, or None. Typed words never count."""
    by_id = {d["id"]: d for d in docs}
    if a.get("evidence_doc_id"):
        d = by_id.get(a["evidence_doc_id"])
        return {"doc_id": d["id"], "name": d["original_name"], "excerpt": a.get("evidence_excerpt")} if d else None
    if a["kind"] == "auto" and not a["label"].startswith(MENTION):       # read from a line of the document itself
        for d in docs:
            if (a["source"] or "").startswith(d["original_name"] + ":"):
                return {"doc_id": d["id"], "name": d["original_name"], "excerpt": _quoted(a["source"])}
    return None


def _basis(a: dict, ev: dict | None) -> str | None:
    if (a.get("basis") or "").strip():
        return a["basis"].strip()
    return a["reason"] if ev and a["kind"] == "auto" and not a.get("evidence_doc_id") else None


def _overlap_why(a: dict, b: dict) -> tuple[str, list[str]] | None:
    """Why two records in one year might be one expense. Equal dollars alone are never a reason."""
    xa, xb = (a["evidence"] or {}).get("excerpt"), (b["evidence"] or {}).get("excerpt")
    if xa and xa == xb:
        return "exact", [f"Both rest on the same text in {a['evidence']['name']}: “{xa}”."]
    shared = _words(a["label"]) & _words(b["label"])
    same_amount = a["amount"] is not None and a["amount"] == b["amount"]
    no_amount = a["amount"] is None or b["amount"] is None
    same_doc = a["evidence"] and b["evidence"] and a["evidence"]["doc_id"] == b["evidence"]["doc_id"]
    why = []
    if shared and (len(shared) >= 2 or same_amount or no_amount):
        why.append("The descriptions both mention " + ", ".join(sorted(shared)) + ".")
        if same_amount:
            why.append(f"The amounts match (${a['amount']:,.0f}).")
        elif no_amount:
            why.append("One has no amount yet, so the two can't be told apart by dollars.")
    elif same_amount and same_doc:
        why.append(f"The amounts match (${a['amount']:,.0f}) and both cite {a['evidence']['name']}.")
    return ("possible", why) if why else None


def annotate(adjustments: list[dict], docs: list[dict], resolutions: list[dict]) -> dict:
    """Adds to each record: evidence, problems, counts. Returns the overlaps. One place decides what counts,
    and SDE, value, reports and the buyer summary all read it."""
    for a in adjustments:
        a["evidence"] = evidence(a, docs)
        a["basis_text"] = _basis(a, a["evidence"])
        a["problems"], a["overlap_held"] = [], False
    by_pair = {(r["low_id"], r["high_id"]): r for r in resolutions}
    by_year: dict = {}
    for a in sorted(adjustments, key=lambda x: x["id"]):
        by_year.setdefault(a["year"], []).append(a)
    overlaps = []
    for live in by_year.values():
        for a, b in combinations(live[:OVERLAP_MAX], 2):
            res = by_pair.get((a["id"], b["id"]))
            found = _overlap_why(a, b)
            if res or (found and "rejected" not in (a["status"], b["status"])):
                level, why = found or ("possible", [])
                overlaps.append({"a": a, "b": b, "level": level, "why": why, "resolution": res})
    overlaps.sort(key=lambda o: (o["a"]["id"], o["b"]["id"]))      # the order the all-pairs loop gave
    for o in overlaps:
        if o["resolution"]:
            continue
        a, b = o["a"], o["b"]               # a is the older record
        b["overlap_held"] = True
        if b["status"] == "accepted" and a["status"] == "accepted":
            b["problems"].append(f"Overlaps “{a['label']}”, which also counts. Resolve the overlap.")
    for a in adjustments:
        if a["status"] != "accepted":
            a["counts"] = False
            continue
        if a["amount"] is None:
            a["problems"].append("No amount.")
        if not a["evidence"]:
            a["problems"].append("No supporting document in this room.")
        if not a["basis_text"]:
            a["problems"].append("No stated basis.")
        a["counts"] = not a["problems"] and not a.get("duplicate_of")
    return {"all": overlaps, "unresolved": [o for o in overlaps if not o["resolution"]]}


def held(adjustments: list[dict]) -> list[dict]:
    """Accepted records that fail today's checks: kept as they are, flagged, and left out of earnings."""
    return [a for a in adjustments if a["status"] == "accepted" and not a["counts"]]


def acceptance_problems(conn, row: dict, amount, evidence_doc_id, excerpt, basis) -> list[str]:
    docs = store.documents(conn, row["client_id"])
    all_rows = store.adjustments(conn, row["client_id"])
    mine = next(x for x in all_rows if x["id"] == row["id"])
    problems = []
    if evidence_doc_id is not None and evidence_doc_id not in {d["id"] for d in docs}:
        problems.append("That document isn't in this room.")
    mine.update(amount=amount, evidence_doc_id=evidence_doc_id or mine.get("evidence_doc_id"),
                evidence_excerpt=excerpt or mine.get("evidence_excerpt"), basis=basis or mine.get("basis"), status="proposed")
    overlaps = annotate(all_rows, docs, store.overlap_resolutions(conn, row["client_id"]))
    if amount is None:
        problems.append("Type an amount before accepting it. We don't count add-backs without a number.")
    if not mine["evidence"]:
        problems.append("Choose the document that supports it. A typed note isn't support.")
    if not mine["basis_text"]:
        problems.append("Write the basis: why this is a personal or one-time cost.")
    for o in overlaps["unresolved"]:
        other = o["b"] if o["a"]["id"] == mine["id"] else o["a"] if o["b"]["id"] == mine["id"] else None
        if other and other["status"] == "accepted":
            problems.append(f"Possible overlap with “{other['label']}”, which already counts. Resolve the overlap first.")
    return problems


def sde_by_year(tie: dict, adjustments: list[dict]) -> dict[int, dict]:
    out = {}
    for row in tie["years"]:
        chosen = row["chosen"]
        if not chosen or not row["full_year"] or "net_income" not in chosen["figs"]:
            continue
        y = row["year"]
        net = chosen["figs"]["net_income"]
        mine = [a for a in adjustments if a["year"] == y]
        accepted = sum(a["amount"] or 0 for a in mine if a["counts"])
        pending = sum(a["amount"] or 0 for a in mine if a["status"] == "proposed" and not a["overlap_held"])
        out[y] = {"year": y, "net_income": net, "accepted": accepted, "pending": pending,
                  "sde": net.value + accepted, "sde_if_all": net.value + accepted + pending,
                  "n_pending": sum(a["status"] == "proposed" for a in mine),
                  "unpriced": sum(a["amount"] is None and a["status"] == "proposed" for a in mine),
                  "revenue": row["revenue"]}
    return out
