# Existing Tieout offer

This records the current offer. Decisions that change it are in `docs/DECISIONS.md`.

- The engagement fee is quoted for the client. Do not publish a fixed $3,500 fee from model
  assumptions. The signed engagement remains authoritative for an individual client.
- There is no success fee and no share of the sale price (D-001, 2026-12-08: no licensed partner
  exists). The model input `pct` in `finance/build_model.py` is 0 and labeled "not offered; see D-001".
- Financial-model scenario amounts and conversion assumptions remain ESTIMATE values, not
  actual revenue, agreed customer prices, or evidence of a sale.

Public wording must retain the existing CPA/no-assurance/advice disclosures. This document
does not authorize brokerage activity, change fee terms, or clear the service for real clients.
See `docs/runbook-real-client.md` for unresolved launch requirements.

Source: `docs/DECISIONS.md` D-001. Until 2026-12-08 this file recorded a 2% success fee "through a
licensed partner"; D-001 removed it. The quoted-engagement policy is also recorded in `AGENTS.md`
and current public page copy.
