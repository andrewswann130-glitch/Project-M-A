# Decisions

One entry per decision that changes what we sell, charge, record or promise. Newest last. An entry is
never edited after the fact; a reversal is a new entry that names the one it replaces.

## D-001: AI tool subscriptions are company costs (2026-12-08)

**Decision.** The team's AI tool subscriptions (Claude Max, ChatGPT, GitHub Copilot, Grok) are company costs and are
recorded in `finance/costs.csv` with the hosting, domain and API charges.

**Decided by.** Andrew Swann, 2026-12-08 ("these cost are company costs", in a Claude Code session).

**What it replaces.** `docs/records-architecture.md` and `tools/intake/ledger.py` said course subscriptions were each
member's personal cost under Team Agreement §6.1 and stayed out of `finance/costs.csv`.

**Effect.** `finance/costs.csv` totals $1,071.14 spent to 2026-12-08 ($1,050.00 AI tools, $21.14 services) and a
$275.00 monthly commitment, as computed by `tools/intake/ledger.py`.
