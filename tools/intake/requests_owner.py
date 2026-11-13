"""Requests to the owner: everything we still need from them, in one list, with a status.

Most requests write themselves from the other steps (a missing tax return, a file nobody can read,
two versions of a P&L, a personal cost with no amount). A person can add their own.
Status is stored so the team knows what's been sent and what came back.
"""
from __future__ import annotations

STATUSES = ("open", "sent", "received", "closed")


def auto(a: dict) -> list[dict]:
    out = []

    def add(key, text, why):
        out.append({"key": key, "text": text, "why": why, "source": "auto"})

    for i in a["items"]:
        if not i.have:
            what = i.label if not i.label.startswith("Bank statements") else \
                f"Bank statements ({i.detail.split('missing', 1)[-1].strip()})"
            add(f"missing:{i.label}", f"{what}.", "Required document")
    for d in a["live"]:
        if d["needs_human"] and d["doc_type"] == "other":
            add(f"unreadable:{d['original_name']}",
                f"Native or legible copy of \"{d['original_name']}\", with a description of the document.",
                d["human_reason"] or "")
    for i in a["issues"]:
        if i.kind.startswith("pnl_versions:"):
            add(i.kind, f"Written confirmation of the final {i.kind.split(':')[1]} P&L (two versions received).",
                i.detail)
        elif i.kind.startswith("bank_periods:"):
            add(i.kind, f"Separate monthly bank statements for {i.kind.split(':')[1]} to support the deposit comparison.",
                i.detail)
        elif i.kind == "lease":
            add("lease", "Status of lease extension and landlord consent to assignment.",
                i.detail)
        elif i.kind == "contract":
            add("contract", "Largest customer: willingness to extend the contract term or provide a letter of intent.",
                i.detail)
        elif i.kind == "owner":
            add("owner", "Proposed successor for estimating and key-account relationships.",
                i.detail)
    for x in a["adjustments"]:
        if x["amount"] is None and x["status"] == "proposed":
            add(f"addback:{x['id']}", f"Amount and receipts for: {x['label'].replace('Per owner notes: ', '')}.",
                "Add-back support")
        elif x["status"] == "accepted" and x["label"] != "Owner's salary":
            add(f"receipts:{x['id']}", f"Receipts for {x['label']} ({x['year']}, ${x['amount']:,.0f}).",
                "Add-back support")
    return out


def merged(a: dict, rows: dict[str, dict]) -> list[dict]:
    """Auto requests + typed-in ones, each with its saved status."""
    out = []
    def portal(saved):   # client-portal fields: sent to the owner? in what words?
        return {"id": saved.get("id"), "sent_at": saved.get("sent_at"), "client_text": saved.get("client_text")}
    for r in auto(a):
        saved = rows.get(r["key"], {})
        out.append({**r, "status": saved.get("status", "open"), "who": saved.get("who"), "at": saved.get("at"),
                    **portal(saved)})
    for key, row in rows.items():
        if row["source"] == "manual":
            out.append({"key": key, "text": row["text"], "why": "Added by hand", "source": "manual",
                        "status": row["status"], "who": row["who"], "at": row["at"], **portal(row)})
    order = {s: i for i, s in enumerate(STATUSES)}
    return sorted(out, key=lambda r: order.get(r["status"], 0))


def email(client_name: str, reqs: list[dict], who: str) -> str:
    """Plain email the team can paste and send. Only open/sent items."""
    todo = [r for r in reqs if r["status"] in ("open", "sent")]
    lines = [f"Subject: {client_name} - outstanding items", "", "Hello,", "",
             "Thank you for the documents provided to date. To complete the file, please send the following:", ""]
    lines += [f"{n}. {r['text']}" for n, r in enumerate(todo, 1)]
    lines += ["", "Documents may be sent by reply or uploaded as before. Account and Social Security numbers are "
              "redacted on receipt.", "", "Regards,", who]
    return "\n".join(lines)
