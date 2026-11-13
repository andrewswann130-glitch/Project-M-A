"""Exhibit A on the landing page: the revenue tie-out of the SYNTHETIC practice company.

Every figure comes from the isolated public sample's analysis.run(), using the checked-in
practice files. Runtime data rooms are never a source for this public example.
"""
from __future__ import annotations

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


def build() -> dict:
    """Use only the immutable practice sample; fail if that source cannot be built.

    Import locally because sample uses the pure row serializers above while building its
    own throwaway database. No application connection or caller-selected room is accepted.
    """
    from . import sample

    public = sample.get()
    return {key: public[key] for key in ("rows", "bank", "as_of", "n_docs")}
