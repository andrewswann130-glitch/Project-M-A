# Decisions

One entry per decision that changes what we sell, charge, record or promise. Newest last. An entry is
never edited after the fact; a reversal is a new entry that names the one it replaces.

## D-001: No success fee (2026-12-08)

**Decision.** Remove the 2% success fee from all public surfaces; no licensed partner exists.

**Decided by.** Andrew Swann and Luke Noack, 2026-12-08 (stated by Andrew Swann in a Claude Code session, 2026-12-08).

**What it replaces.** The offer recorded in `docs/pricing.md` and `AGENTS.md` before this date: a quoted engagement
fee "then 2% of the sale price, through a licensed partner." No partner agreement was ever signed, so the public
pages promised something we could not deliver.

**What changes.**
- Public pages (`/`, `/brokers`, `/pricing`) say the engagement fee is quoted before work starts and nothing more is
  charged when the business sells. `tools/tests/test_broker_path.py::test_no_public_page_offers_a_success_fee`
  fails if the old wording returns.
- `finance/build_model.py` keeps the `pct` input so the model's structure is unchanged, set to 0 and labeled
  "not offered; see D-001".
