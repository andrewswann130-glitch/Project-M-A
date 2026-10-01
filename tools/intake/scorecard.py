"""Scorecard: grade a practice data room against its sealed answer key.

This is how we run go/no-go condition 3 (claude/company-status.md): a teammate builds a messy company
we've never seen, keeps the answer key sealed, we run it through here, THEN open the key and score.
Pass = SDE within 5% of the key AND at least 80% of the must-find issues found.

Answer key format (JSON) - same as practice/SYNTHETIC_Hollins_Creek_Lawn_answer_key.json:
  "as_of": "2026-09-29",
  "files": {"file name": {"doc_type": ..., "years": [...], "months": [...], "hidden": {"ssn": 1, ...}}},
  "expected_missing": ["Profit & loss 2023", "Tax return 2025", "bank 2025-12"],
  "expected_analysis": {"expected_sde": {"2025": 346300},
                        "must_find": ["concentration", "contract", "owner", "lease", "pnl_versions:2024", "personal"]}
must_find uses the issue kinds from tools/intake/issues.py.
"""
from __future__ import annotations

import re

SDE_TOLERANCE = 0.05
MUST_FIND_PASS = 0.80
MONTHS = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                       "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


def _missing(items) -> list[str]:
    out = []
    for i in items:
        if i.have:
            continue
        if i.label.startswith("Bank statements"):
            tail = i.detail.split("missing", 1)[1] if "missing" in i.detail else ""
            out += [f"bank {y}-{MONTHS[m]:02d}" for m, y in re.findall(r"([A-Z][a-z]{2}) (20\d\d)", tail)]
        else:
            out.append(i.label)
    return sorted(out)


def score(a: dict, key: dict) -> dict:
    docs = {d["original_name"]: d for d in a["docs"]}
    rows, right_type, right_hidden, present = [], 0, 0, 0
    for name, want in key.get("files", {}).items():
        d = docs.get(name)
        if not d:
            rows.append({"name": name, "found": False})
            continue
        present += 1
        t_ok = d["doc_type"] == want.get("doc_type") and d["years"] == want.get("years", []) \
            and d["months"] == want.get("months", [])
        h_ok = d["redactions"] == want.get("hidden", {})
        right_type += t_ok
        right_hidden += h_ok
        rows.append({"name": name, "found": True, "type_ok": t_ok, "hidden_ok": h_ok,
                     "got": f"{d['doc_type']} {d['years'] or ''}{d['months'] or ''}",
                     "want": f"{want.get('doc_type')} {want.get('years') or ''}{want.get('months') or ''}",
                     "got_hidden": d["redactions"], "want_hidden": want.get("hidden", {})})
    n = len(key.get("files", {})) or 1

    got_missing = _missing(a["items"])
    want_missing = sorted(key.get("expected_missing", []))

    exp = key.get("expected_analysis", {})
    sde_rows = []
    for y, want in (exp.get("expected_sde") or {}).items():
        s = a["sde"].get(int(y))
        got = s["sde"] if s else None
        err = (got - want) / want if got is not None and want else None
        sde_rows.append({"year": y, "want": want, "got": got, "err": err,
                         "ok": err is not None and abs(err) <= SDE_TOLERANCE})
    kinds = {i.kind for i in a["issues"]}
    must = exp.get("must_find", [])
    found = [k for k in must if k in kinds]
    must_pct = len(found) / len(must) if must else None

    sde_ok = all(r["ok"] for r in sde_rows) if sde_rows else None
    passed = (sde_ok is not False) and (must_pct is None or must_pct >= MUST_FIND_PASS) and bool(sde_rows or must)
    return dict(rows=rows, n=len(key.get("files", {})), present=present,
                type_pct=right_type / n, hidden_pct=right_hidden / n,
                missing_ok=got_missing == want_missing, got_missing=got_missing, want_missing=want_missing,
                sde_rows=sde_rows, sde_ok=sde_ok, must=must, found=found, must_pct=must_pct,
                missed=[k for k in must if k not in kinds], passed=passed,
                leaks=[d["original_name"] for d in a["docs"] if re.search(r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])", d["redacted_text"])])
