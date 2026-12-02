"""Agent tool layer: the existing deterministic pipeline, exposed as callable tools.

This is the interface the hybrid model router (a cheap open-weight model for routine
agentic steps, Claude for synthesis/verification) calls. It is deliberately thin:

  * It NEVER computes a financial number. Every tool delegates to the trusted modules
    (``tieout``, ``adjust``, ``valuation``, ``issues``, ``analysis``) and serialises
    their results into model-safe JSON. The one authoritative home for each figure
    stays where it already is (docs/records-architecture.md); this module only reads.
  * Every figure it returns keeps its receipt - the document it came from and the
    exact line, via ``Figure.source``. Nothing here types a number in by hand, so the
    no-unsourced-number rule in CLAUDE.md holds through the tool boundary too.
  * Estimates stay labelled. ``value_estimate`` and ``readiness_score`` carry
    ``"estimate": true`` in their output, mirroring the ESTIMATE labels the pipeline
    and the public report already use. No tool here promises assurance.
  * The engagement (client_id, as_of) is bound in the Session, NOT passed by the
    model. A tool call cannot pivot to another business's room.

The model is given the structured result of each step and reasons over it; the
deterministic tools do the arithmetic. That division is the whole point of the
hybrid design: the cheap model orchestrates, the code computes, Claude verifies.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Callable

from . import adjust, analysis, issues as issues_mod, valuation
from .figures import Figure


# --------------------------------------------------------------------------- #
# Serialisation: internal objects -> model-safe JSON, receipts preserved.
# --------------------------------------------------------------------------- #

def _figure(fig: Figure | None) -> dict | None:
    """A number the pipeline read from a document, with its source line.

    Returns None when there is no figure - the pipeline uses None to mean
    "no value to compare", which is not the same as zero, so we keep it.
    """
    if fig is None:
        return None
    return {"value": fig.value, "label": fig.label, "source": fig.source}


def _money_or_none(fig: Figure | None) -> float | None:
    return fig.value if fig is not None else None


# --------------------------------------------------------------------------- #
# Session: binds one engagement and caches the one pipeline run.
# --------------------------------------------------------------------------- #

@dataclass
class Session:
    """One business's engagement. The model never chooses these fields."""
    conn: Any
    client_id: int
    as_of: date
    _bundle: dict | None = None

    def bundle(self) -> dict:
        """Run the deterministic pipeline once and cache it for this turn."""
        if self._bundle is None:
            self._bundle = analysis.run(self.conn, self.client_id, self.as_of)
        return self._bundle

    def invalidate(self) -> None:
        """Drop the cache (call after documents or decisions change)."""
        self._bundle = None


# --------------------------------------------------------------------------- #
# Tool handlers. Each takes (session) and returns a JSON-serialisable dict.
# --------------------------------------------------------------------------- #

def list_documents(session: Session) -> dict:
    """What is in the data room: each document's type, years, and whether it is a
    duplicate the pipeline set aside. No document contents, just the inventory."""
    docs = session.bundle()["docs"]
    return {
        "count": len(docs),
        "documents": [
            {
                "id": d["id"],
                "name": d["original_name"],
                "doc_type": d["doc_type"],
                "years": d.get("years") or [],
                "months": d.get("months") or [],
                "duplicate_of": d.get("duplicate_of"),
            }
            for d in docs
        ],
    }


def tie_out(session: Session) -> dict:
    """Revenue tie-out, year by year: P&L vs the tax return, and bank deposits vs
    revenue for the months on file. Every figure carries the file and line it came
    from. Status is one of: ties, off, tax only, year to date, no tax return."""
    tie = session.bundle()["tie"]
    years = []
    for row in tie["years"]:
        bank = row.get("bank")
        years.append({
            "year": row["year"],
            "status": row["status"],
            "full_year": row["full_year"],
            "revenue": _figure(row["revenue"]),
            "tax_return_revenue": _figure((row.get("tax") or {}).get("revenue")),
            "pnl_versions": [
                {
                    "file": v["doc"]["original_name"],
                    "months_covered": v["months"],
                    "revenue": _figure(v["revenue"]),
                    "ties_to_return": v["ties"],
                    "difference_to_return": v["diff"],
                }
                for v in row["versions"]
            ],
            "bank_check": None if not bank else {
                "months": bank["months"],
                "deposits": bank["deposits"],
                "expected_from_revenue": bank["expected"],
                "pct_difference": bank["pct"],
                "within_tolerance": bank["ok"],
                "sources": [f.source for f in bank["sources"]],
            },
        })
    return {"years": years}


def earnings(session: Session) -> dict:
    """Adjusted earnings (SDE) by year: net income plus add-backs a person has
    accepted, with pending (proposed, not yet decided) shown separately. An add-back
    only counts with a supporting document and a stated basis, so counted and pending
    are never mixed. Each net-income figure keeps its source."""
    a = session.bundle()
    sde = a["sde"]
    out = []
    for year in sorted(sde):
        s = sde[year]
        out.append({
            "year": year,
            "net_income": _figure(s["net_income"]),
            "accepted_addbacks": s["accepted"],
            "pending_addbacks": s["pending"],
            "sde": s["sde"],
            "sde_if_all_pending_accepted": s["sde_if_all"],
            "n_pending": s["n_pending"],
            "n_pending_without_amount": s["unpriced"],
        })
    return {"latest_year": a["latest"], "years": out}


def addback_candidates(session: Session) -> dict:
    """Every proposed add-back the pipeline found, with its amount (or null when the
    owner named it without a figure), the reason, its source line, and whether a
    person has accepted it and it currently counts toward SDE. A person decides each
    one; this tool only reports. Overlaps (possibly the same expense) are flagged."""
    adjustments = session.bundle()["adjustments"]
    out = []
    for a in adjustments:
        out.append({
            "year": a["year"],
            "label": a["label"],
            "amount": a["amount"],
            "reason": a["reason"],
            "source": a.get("source") or "",
            "status": a["status"],
            "counts_toward_sde": bool(a.get("counts")),
            "problems": a.get("problems") or [],
        })
    return {"candidates": out}


def value_estimate(session: Session) -> dict:
    """ESTIMATE, not an appraisal. Indicative value range = latest SDE x multiples
    from published sold-business data for the industry. Returns the range on accepted
    add-backs, and what it could be if every pending add-back were accepted, plus the
    published basis (source and quote) behind the multiples."""
    a = session.bundle()
    v, v_all = a.get("value"), a.get("value_all")
    if not v:
        return {"estimate": True, "available": False,
                "note": "No full-year SDE yet, so no value range can be estimated."}
    return {
        "estimate": True,
        "available": True,
        "sde_used": v["sde"],
        "likely_low": v["likely_low"],
        "likely_high": v["likely_high"],
        "point": v["point"],
        "market_low": v["market_low"],
        "market_high": v["market_high"],
        "multiple": v["multiple"],
        "if_all_pending_accepted": None if not v_all else {
            "likely_low": v_all["likely_low"],
            "likely_high": v_all["likely_high"],
            "point": v_all["point"],
        },
        "basis": {
            "label": v["basis"]["label"],
            "source": v["basis"]["source"],
            "url": v["basis"]["url"],
            "quote": v["basis"]["quote"],
        },
        "adjustments_to_range": [{"nudge": n, "reason": why} for n, why in v["reasons"]],
    }


def list_issues(session: Session) -> dict:
    """What a buyer or their lender will ask about, found in the owner's own
    documents: severity (high/medium/low), what the buyer worries about, the next
    action before listing, the source line, and whether a person has marked it
    resolved or accepted. 'missing' issues are outstanding documents."""
    found = session.bundle()["issues"]
    out = []
    for i in found:
        out.append({
            "severity": i.severity,
            "title": i.title,
            "detail": i.detail,
            "buyer_asks": i.buyer_asks,
            "next_action": i.fix,
            "source": i.source,
            "source_documents": [d["name"] for d in i.source_docs],
            "kind": i.kind,
            "status": i.status,
            "buyer_facing": i.buyer_facing,
        })
    return {"issues": out}


def readiness_score(session: Session) -> dict:
    """ESTIMATE. How close the business is to going to market, 0-100, from four
    weighted parts (documents received, financials agreeing to returns, add-backs
    decided, issues addressed). The weights are the team's judgment, not a standard."""
    r = session.bundle()["readiness"]
    return {
        "estimate": True,
        "score": r["score"],
        "label": r["label"],
        "parts": [{"name": n, "weight": w, "earned": earned} for n, w, earned in r["parts"]],
    }


def overview(session: Session) -> dict:
    """A one-call headline for the engagement: readiness score, latest SDE, value
    range, and counts of open issues, pending add-backs and missing documents. A
    starting point before drilling into the other tools."""
    a = session.bundle()
    v = a.get("value")
    serious_open = [i for i in a["issues"]
                    if i.severity in ("high", "medium") and i.kind != "missing"
                    and i.status not in ("resolved", "accepted")]
    return {
        "readiness": {"score": a["readiness"]["score"], "label": a["readiness"]["label"],
                      "estimate": True},
        "latest_sde_year": a["latest"],
        "latest_sde": a["sde"][a["latest"]]["sde"] if a["latest"] else None,
        "value_range": None if not v else {
            "likely_low": v["likely_low"], "likely_high": v["likely_high"],
            "point": v["point"], "estimate": True},
        "open_serious_issues": len(serious_open),
        "pending_addbacks": a["pending"],
        "missing_documents": a["n_missing"],
    }


# --------------------------------------------------------------------------- #
# Registry. Each entry is model-agnostic; input_schema takes no arguments in v1
# (every tool reports on the bound engagement), which is also the safe default -
# the model cannot name a different client or path.
# --------------------------------------------------------------------------- #

@dataclass
class Tool:
    name: str
    description: str
    handler: Callable[[Session], dict]

    @property
    def input_schema(self) -> dict:
        return {"type": "object", "properties": {}, "additionalProperties": False}


TOOLS: list[Tool] = [
    Tool("overview", overview.__doc__, overview),
    Tool("list_documents", list_documents.__doc__, list_documents),
    Tool("tie_out", tie_out.__doc__, tie_out),
    Tool("earnings", earnings.__doc__, earnings),
    Tool("addback_candidates", addback_candidates.__doc__, addback_candidates),
    Tool("value_estimate", value_estimate.__doc__, value_estimate),
    Tool("list_issues", list_issues.__doc__, list_issues),
    Tool("readiness_score", readiness_score.__doc__, readiness_score),
]

_BY_NAME = {t.name: t for t in TOOLS}


def specs(flavor: str = "anthropic") -> list[dict]:
    """Tool definitions for a model API.

    flavor="anthropic": {name, description, input_schema}
    flavor="openai":    {type:"function", function:{name, description, parameters}}
                        (also what OpenAI-compatible open-weight hosts expect -
                        Together, DeepInfra, Groq, DeepSeek).
    """
    if flavor == "anthropic":
        return [{"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in TOOLS]
    if flavor == "openai":
        return [{"type": "function",
                 "function": {"name": t.name, "description": t.description,
                              "parameters": t.input_schema}}
                for t in TOOLS]
    raise ValueError(f"unknown flavor: {flavor!r} (use 'anthropic' or 'openai')")


def dispatch(session: Session, name: str, arguments: dict | None = None) -> dict:
    """Run one tool by name. Unknown names and handler errors come back as an
    ``{"error": ...}`` dict rather than raising, so an agent loop can read the
    failure and recover instead of crashing. ``arguments`` is accepted for API
    shape (models always send an object) but ignored in v1."""
    tool = _BY_NAME.get(name)
    if tool is None:
        return {"error": "unknown_tool", "name": name,
                "available": sorted(_BY_NAME)}
    try:
        return tool.handler(session)
    except Exception as exc:  # surfaced to the agent, not raised into the loop
        return {"error": "tool_failed", "name": name, "message": str(exc)}
