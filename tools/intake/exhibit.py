"""Exhibit A on the landing page: the revenue tie-out of the SYNTHETIC practice company.

Every figure comes out of analysis.run() on the demo room, the same numbers the data room shows
and the tests check. Nothing here is typed in (CLAUDE.md: records are connected, not re-keyed).
"""
from __future__ import annotations

from . import analysis, demo, store


def _v(fig):
    return getattr(fig, "value", None) if fig is not None else None


def rows(a: dict) -> list[dict]:
    """One line per P&L version per year: what the P&L says, what the return says, the gap."""
    out = []
    for r in a["tie"]["years"]:
        tax = _v((r.get("tax") or {}).get("revenue"))
        versions = r.get("versions") or ([r["chosen"]] if r.get("chosen") else [])
        if not versions:
            out.append(dict(year=r["year"], source="No P&L received", pnl=None, tax=tax, diff=None,
                            note="Tax return only; P&L requested from owner", cls="warn"))
        for v in versions:
            pnl, diff = _v(v.get("revenue")), v.get("diff")
            if tax is None:
                note, cls = ("Year to date; no return yet" if r["status"] == "year to date"
                             else "No return received yet"), ""
            elif diff is not None and abs(diff) < 1:
                note, cls = "Agrees to the return", "ok"
            else:
                note, cls = "Does not agree to the return", "bad"
            out.append(dict(year=r["year"], source=v["doc"]["original_name"], pnl=pnl, tax=tax,
                            diff=diff, note=note, cls=cls))
    return out


def bank_lines(a: dict) -> list[dict]:
    return [dict(year=r["year"], months=len(r["bank"]["months"]), deposits=r["bank"]["deposits"],
                 pct=r["bank"]["pct"], ok=r["bank"]["ok"])
            for r in a["tie"]["years"] if r.get("bank")]


def build(conn) -> dict | None:
    """Exhibit for the practice room, or None when it isn't in this database."""
    room = next((c for c in store.clients(conn) if c["name"] == demo.ROOM_NAME and c["n_docs"]), None)
    if not room:
        return None
    a = analysis.run(conn, room["id"], demo.as_of())
    return dict(room=room, rows=rows(a), bank=bank_lines(a), as_of=a["as_of"], n_docs=room["n_docs"],
                issues=len(a["issues"]), redactions=sum(sum(d["redactions"].values()) for d in a["docs"]))
