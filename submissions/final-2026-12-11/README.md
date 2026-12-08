# Final company package, BUS 3221, due 2026-12-11

The submitted deliverables are Claude artifacts, private to Andrew Swann until he shares each one.

| Deliverable | Link | Copy in this folder |
|---|---|---|
| Investor memo (2 pages) | https://claude.ai/artifact/SZkKcYz5FMithkk141LRQE | not yet (export the PDF and add it) |
| Financial model | https://claude.ai/artifact/C3ro9Zwn4j5vemmbpty1ts | `Tieout Financial Model.xlsx` (downloaded 2026-12-08) |
| Traction records | https://claude.ai/artifact/F7MPSc8Ni1R6WWCnXx1Ngb | not yet |
| Operating handbook: system map; experiments, failures and fixes; code and live links | https://claude.ai/artifact/193DYTbUftfy6y4XbpHaaR | not yet |
| Reviewer guide for Prof. Schatten | https://claude.ai/artifact/Ew5Rnajhc33DquLyDbEY9V | not yet |

Live system: https://tieoutbusiness.com (Render service `tieout-clients`, auto-deploys `main`).

## Records behind the package

- Spending: `finance/costs.csv` ($1,071.14 to 2026-12-08; see `docs/DECISIONS.md` D-001).
- Revenue: `finance/actuals.csv` has no rows. There has been no revenue.
- Customer contact: `docs/interviews/2026-11-08-P-001.md`, also logged in `evidence/evidence.db` (not committed).
- Who built what: `docs/contributions.md`.

## The model and `finance/build_model.py`

The submitted model is the workbook above. `finance/build_model.py` builds the older
`finance/Tieout_Financial_Model.xlsx` and was not changed for the final package. Its assumptions differ from the
final workbook (for example, it still assumes $16 of AI cost per job and a 2% success fee). Use the final workbook's
Assumptions tab for the submitted figures.
