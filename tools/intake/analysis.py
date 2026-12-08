"""Runs every step for one business and hands the pages one bundle of results.

    documents --> checklist --> tie-out --> add-backs --> SDE --> issues --> value --> buyer summary
"""
from __future__ import annotations

from datetime import date

from . import adjust, checklist, economics, issues as issues_mod, requests_owner, store, tieout, valuation
from .figures import customers, payroll, state


def run(conn, client_id: int, as_of: date) -> dict:
    all_docs = store.documents(conn, client_id)
    docs = [d for d in all_docs if not d["duplicate_of"]]
    items, warnings = checklist.build(all_docs, as_of)
    tie = tieout.build(docs)
    too_detailed: list[str] = []
    adjust.sync(conn, client_id, tie, docs, too_detailed)
    warnings += [f"\"{name}\" has too many matching lines to be a summary statement, so no add-backs were proposed from it. "
                 "Ask for a summary P&L, or add the add-backs by hand." for name in too_detailed]
    # Proposals an earlier version saved from such a document stay in the database but off the pages: nobody decided
    # on them, and thousands of them made the add-backs page tens of megabytes.
    stale = tuple(name + ":" for name in too_detailed)
    adjustments = [x for x in store.adjustments(conn, client_id)
                   if not (stale and x["kind"] == "auto" and x["status"] == "proposed" and (x["source"] or "").startswith(stale))]
    overlaps = adjust.annotate(adjustments, docs, store.overlap_resolutions(conn, client_id))
    sde = adjust.sde_by_year(tie, adjustments)
    found = issues_mod.build(docs, tie, items, adjustments, as_of, store.issue_statuses(conn, client_id))
    counting = issues_mod.live(found)          # resolved issues no longer move the price
    profile = store.profile(conn, client_id)

    trend = tieout.revenue_trend(tie)
    growth = None
    if len(trend) >= 2 and trend[0][1]:
        (y0, r0), (y1, r1) = trend[0], trend[-1]
        growth = (r1 / r0) ** (1 / (y1 - y0)) - 1 if y1 > y0 else None
    tied_years = [r["year"] for r in tie["years"] if r["status"] == "ties"]

    latest = max(sde) if sde else None
    value = value_all = value_fixed = None
    if latest:
        args = (profile.get("industry"), counting, bool(tied_years), growth)
        value = valuation.estimate(sde[latest]["sde"], *args)                  # only accepted add-backs
        value_all = valuation.estimate(sde[latest]["sde_if_all"], *args)       # if every pending one is accepted
        # What it could be worth if the owner fixed every issue before listing
        value_fixed = valuation.estimate(sde[latest]["sde_if_all"], profile.get("industry"), [], True, growth)

    cust_docs = sorted((d for d in docs if d["doc_type"] == "customer_list"), key=lambda d: max(d["years"] or [0]))
    pay_docs = sorted((d for d in docs if d["doc_type"] == "payroll"), key=lambda d: max(d["years"] or [0]))

    out = dict(
        docs=all_docs, live=docs, items=items, warnings=warnings, tie=tie, adjustments=adjustments,
        overlaps=overlaps["all"], unresolved_overlaps=overlaps["unresolved"], held=adjust.held(adjustments),
        sde=sde, latest=latest, issues=found, profile=profile, value=value, value_all=value_all, value_fixed=value_fixed, trend=trend, growth=growth,
        tied_years=tied_years, customers=customers(cust_docs[-1]) if cust_docs else {},
        payroll=payroll(pay_docs[-1]) if pay_docs else {}, state=state(docs), as_of=as_of,
        n_missing=sum(not i.have for i in items),
        pending=sum(a["status"] == "proposed" for a in adjustments),
    )
    out["requests"] = requests_owner.merged(out, store.request_rows(conn, client_id))
    out["open_requests"] = sum(r["status"] in ("open", "sent") for r in out["requests"])
    out["engagement"] = store.engagement(conn, client_id)
    out["time"] = economics.summary(store.time_entries(conn, client_id), out["engagement"].get("fee"),
                                    value["point"] if value else None)
    out["readiness"] = readiness(out)
    return out


def readiness(a: dict) -> dict:
    """How close the business is to going to market, 0-100. ESTIMATE: the weights are our judgment.
      40  documents: share of checklist items received
      20  numbers:   share of years with both a P&L and a tax return that tie out
      20  add-backs: share of add-backs a person has decided on
      20  issues:    share of high/medium issues resolved or knowingly accepted
    """
    items = a["items"]
    docs = sum(i.have for i in items) / len(items) if items else 0
    both = [r for r in a["tie"]["years"] if r["tax"] and r["versions"] and r["full_year"]]
    nums = (sum(r["status"] == "ties" for r in both) / len(both)) if both else 0
    adj = a["adjustments"]
    adds = (sum(x["status"] == "rejected" or x["counts"] for x in adj) / len(adj)) if adj else 1
    serious = [i for i in a["issues"] if i.severity in ("high", "medium") and i.kind != "missing"]
    iss = (sum(i.status in ("resolved", "accepted") for i in serious) / len(serious)) if serious else 1
    parts = [("Documents received", 40, docs), ("Financials agree to returns", 20, nums),
             ("Add-backs decided", 20, adds), ("Issues addressed", 20, iss)]
    score = round(sum(w * v for _, w, v in parts))
    label = "Market ready" if score >= 85 else "Near ready" if score >= 65 else "In preparation"
    return {"score": score, "label": label, "parts": [(n, w, round(w * v)) for n, w, v in parts]}
