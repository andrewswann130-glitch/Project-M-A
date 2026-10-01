"""Value range: SDE x what similar businesses actually sold for.

ESTIMATE, NOT AN APPRAISAL. It gives the owner a realistic range before they talk to a broker.
The licensed broker partner sets the actual asking price.

Where the multiples come from (retrieved 2026-09-29; every one is a published figure, not ours):
  - BizBuySell valuation benchmarks by industry: sold listings 2021-2025.
    "Half of [businesses] are valued between LOW and HIGH times their annual SDE" (the middle 50%).
  - IBBA / M&A Source Market Pulse Q1 2026: median SDE multiple by deal size, used
    when we don't have an industry benchmark.
TODO for the team: import these into evidence/evidence.db with the importer so they live
in the one place market evidence is supposed to live (docs/records-architecture.md).
"""
from __future__ import annotations

BENCHMARKS = {
    "landscaping": dict(
        name="Landscaping, lawn care & yard service", low=1.70, median=2.30, high=3.01, n=945,
        source="BizBuySell Valuation Benchmarks: Landscaping & Yard Service (945 sold listings, 2021-2025)",
        url="https://www.bizbuysell.com/learning-center/valuation-benchmarks/landscaping-yard-service/",
        quote="half of landscaping, lawn care, and yard service businesses are valued between 1.70- and "
              "3.01-times their annual seller discretionary earnings"),
    "hvac": dict(
        name="HVAC", low=1.99, median=2.58, high=3.33, n=562,
        source="BizBuySell Valuation Benchmarks: HVAC (562 sold listings, 2021-2025)",
        url="https://www.bizbuysell.com/learning-center/valuation-benchmarks/hvac/",
        quote="Median SDE multiple 2.58; lower quartile 1.99, upper quartile 3.33"),
    "plumbing": dict(
        name="Plumbing", low=1.66, median=2.24, high=3.15, n=226,
        source="BizBuySell Valuation Benchmarks: Plumbing (2021-2025)",
        url="https://www.bizbuysell.com/learning-center/valuation-benchmarks/plumbing/",
        quote="half of plumbing businesses are valued between 1.66 and 3.15 times their annual seller "
              "discretionary earnings"),
}

INDUSTRY_CHOICES = {k: v["name"] for k, v in BENCHMARKS.items()} | {"other": "Something else"}

# IBBA Market Pulse Q1 2026 medians (SDE multiples) by purchase price
IBBA = dict(
    source="IBBA / M&A Source Market Pulse, Q1 2026 highlights (median SDE multiple by deal size)",
    url="https://www.ibba.org/wp-content/uploads/2026/05/mp-highlights-q1-2026.pdf",
    bands=[(500_000, 2.0), (1_000_000, 2.5), (2_000_000, 2.8)],
)
FALLBACK_SPREAD = 0.5   # ESTIMATE: +/- 0.5x around the IBBA median. Our assumption, not published.

# How much each finding moves us within the range (0 = bottom of range, 1 = top). ESTIMATE, our judgment.
NUDGE = {"high": -0.10, "medium": -0.04, "low": -0.01, "ties": +0.10, "growth": +0.05}

TIEOUT_FEE = 0.02   # our cut of the sale price, through the licensed broker partner (business model, Sept 28)


def _ibba_median(sde: float) -> float:
    guess = sde * 2.5
    for top, mult in IBBA["bands"]:
        if guess < top:
            return mult
    return IBBA["bands"][-1][1]


def _interp(pos: float, low: float, mid: float, high: float) -> float:
    return low + (mid - low) * pos * 2 if pos <= 0.5 else mid + (high - mid) * (pos - 0.5) * 2


def _round(v: float, to: int = 5000) -> int:
    return int(round(v / to) * to)


def estimate(sde: float, industry: str | None, issues: list, ties_out: bool, growth: float | None) -> dict:
    b = BENCHMARKS.get(industry or "")
    if b:
        low, mid, high = b["low"], b["median"], b["high"]
        basis = dict(label=b["name"], source=b["source"], url=b["url"], quote=b["quote"], estimate_spread=False)
    else:
        mid = _ibba_median(sde)
        low, high = mid - FALLBACK_SPREAD, mid + FALLBACK_SPREAD
        basis = dict(label="All industries", source=IBBA["source"], url=IBBA["url"],
                     quote=f"median {mid}x SDE for this deal size", estimate_spread=True)

    pos, reasons = 0.5, []
    for i in issues:
        pos += NUDGE[i.severity]
        reasons.append((NUDGE[i.severity], i.title))
    if ties_out:
        pos += NUDGE["ties"]
        reasons.append((NUDGE["ties"], "Revenue agrees to tax returns"))
    if growth is not None and growth >= 0.03:
        pos += NUDGE["growth"]
        reasons.append((NUDGE["growth"], f"Revenue growth {growth:.0%} per year"))
    pos = min(max(pos, 0.0), 1.0)

    m = _interp(pos, low, mid, high)
    m_lo, m_hi = max(low, m - 0.2), min(high, m + 0.2)
    return dict(sde=sde, low=low, median=mid, high=high, position=pos, multiple=m,
                likely_low=_round(sde * m_lo), likely_high=_round(sde * m_hi), point=_round(sde * m),
                market_low=_round(sde * low), market_high=_round(sde * high),
                mult_lo=m_lo, mult_hi=m_hi, basis=basis, reasons=reasons,
                fee=_round(sde * m * TIEOUT_FEE, 100))
