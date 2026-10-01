"""Time and money for one engagement: did this business make us money?

The model's inputs are read straight from finance/build_model.py (expected case), not typed in
again here, so the site and the spreadsheet can't disagree (CLAUDE.md: records are connected,
not re-keyed). If that file can't be read, the fallbacks below are used and labelled.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MODEL_FILE = REPO / "finance" / "build_model.py"

TASKS = ["Owner intake call", "Document intake & filing", "Numbers & tie-out review", "Add-back review",
         "Issues & fixes with owner", "Valuation", "Buyer summary", "Owner report & walkthrough", "Other"]

# Go/no-go condition 2 (Sept 29 packet, claude/company-status.md): human review hours per package <= 12.
REVIEW_HOURS_LIMIT = 12

_FALLBACK = {"fee": 3500, "hours": 15, "ai": 16, "card_pct": 0.029, "wage": 25, "pct": 0.02, "sell_rate": 0.50}


def model_inputs() -> tuple[dict, str]:
    """Expected-case inputs from the financial model, and where they came from."""
    try:
        spec = importlib.util.spec_from_file_location("tieout_build_model", MODEL_FILE)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        vals = {key: vals[1] for _, rows in mod.INPUTS for key, _, vals, *_ in rows}
        return {k: vals.get(k, v) for k, v in _FALLBACK.items()}, "finance/build_model.py (expected case)"
    except Exception:
        return dict(_FALLBACK), "fallback copy in tools/intake/economics.py (could not read finance/build_model.py)"


def summary(entries: list[dict], fee_override: float | None, value_point: float | None) -> dict:
    m, source = model_inputs()
    fee = fee_override or m["fee"]
    minutes = sum(e["minutes"] for e in entries)
    hours = minutes / 60
    by_task = {}
    for e in entries:
        by_task[e["task"]] = by_task.get(e["task"], 0) + e["minutes"]
    by_person = {}
    for e in entries:
        by_person[e["who"]] = by_person.get(e["who"], 0) + e["minutes"]
    card = fee * m["card_pct"] + 0.30
    time_cost = hours * m["wage"]
    contribution = fee - card - m["ai"] - time_cost
    success = value_point * m["pct"] * m["sell_rate"] if value_point else None
    return dict(model=m, source=source, fee=fee, hours=hours, minutes=minutes, by_task=by_task, by_person=by_person,
                card=card, ai=m["ai"], time_cost=time_cost, contribution=contribution,
                model_hours=m["hours"], limit=REVIEW_HOURS_LIMIT,
                under_limit=hours <= REVIEW_HOURS_LIMIT, success_expected=success,
                effective_rate=(fee - card - m["ai"]) / hours if hours else None)
