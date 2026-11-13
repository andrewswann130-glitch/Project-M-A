"""The public sample report: what an owner receives, shown on the SYNTHETIC practice company.

It is built once per process in its own throwaway database, seeded only from practice/. It never
reads the application's database, so nothing in a room (real or demo, including notes typed by
anyone signed in to the demo) can reach this public page. The routes take no input.

Figures come from analysis.run(), report.to_docx() and exhibit.rows(), the same code real rooms use.
"""
from __future__ import annotations

import shutil
import tempfile
import threading
from pathlib import Path

from . import analysis, briefing, demo, exhibit, report, store

_lock = threading.Lock()
_built: dict | None = None


def _left_out_reason(x: dict) -> str:
    if x["status"] == "accepted":
        return " ".join(x["problems"]) or "Not counted."
    if x["overlap_held"]:
        return "May be the same expense as another record; a person has to decide."
    if not x["evidence"]:
        return "Awaiting a supporting document and a decision."
    return "Awaiting a decision."


def _build() -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="tieout_sample_"))
    conn = store.connect(tmp / "sample.db")
    try:
        cid = demo.seed(conn)
        client = store.client(conn, cid)
        a = analysis.run(conn, cid, demo.as_of())
        counted = [x for x in a["adjustments"] if x["counts"]]
        left_out = [dict(x, why=_left_out_reason(x)) for x in a["adjustments"]
                    if x["status"] == "proposed" or (x["status"] == "accepted" and not x["counts"])]
        years = a["tie"]["years"]
        established = [f"FY{r['year']} revenue in the financial statements agrees with the tax return." for r in years
                       if r["status"] == "ties"]
        established += [f"{len(r['bank']['months'])} months of FY{r['year']} bank deposits are consistent with reported revenue."
                        for r in years if r["bank"] and r["bank"]["ok"]]
        established += [f"{len(counted)} add-back(s) rest on a document in the room and a stated basis."] if counted else []
        uncertain = [f"FY{r['year']} has no tax return to compare yet." for r in years if r["status"] == "no tax return"]
        uncertain += [f"FY{r['year']} has a tax return but no financial statements." for r in years if r["status"] == "tax only"]
        uncertain += [f"Two FY{r['year']} P&L files exist; the owner hasn't confirmed which is final." for r in years
                      if len(r["versions"] or []) > 1]
        uncertain += [f"{len(left_out)} proposed add-back(s) are undecided and left out of earnings."] if left_out else []
        return {
            "client_name": client["name"],
            "n_docs": len(store.documents(conn, cid)),
            "as_of": a["as_of"],
            "overview": briefing.build(a, client)["overview"],
            "rows": exhibit.rows(a),
            "bank": exhibit.bank_lines(a),
            "sde": [{"year": y, "net": s["net_income"].value, "counted": s["accepted"], "sde": s["sde"]}
                    for y, s in sorted(a["sde"].items())],
            "counted": [{"year": x["year"], "label": x["label"], "amount": x["amount"], "name": x["evidence"]["name"],
                         "excerpt": x["evidence"]["excerpt"]} for x in counted],
            "left_out": [{"year": x["year"], "label": x["label"], "amount": x["amount"], "why": x["why"]} for x in left_out],
            "missing": [i.label for i in a["items"] if not i.have],
            "issues": [{"severity": i.severity, "title": i.title, "detail": i.detail, "fix": i.fix}
                       for i in a["issues"] if i.kind != "missing"],
            "readiness": a["readiness"],
            "value": {"low": a["value"]["likely_low"], "high": a["value"]["likely_high"], "sde": a["value"]["sde"]} if a["value"] else None,
            "established": established,
            "uncertain": uncertain,
            "docx": report.to_docx(a, client, "the Tieout team", sample=True),
        }
    finally:
        conn.close()
        shutil.rmtree(tmp, ignore_errors=True)


def get() -> dict:
    """The sample, built on first use. Raises if the practice files are missing."""
    global _built
    with _lock:
        if _built is None:
            _built = _build()
        return _built
