# Final company package, BUS 3221, due 2026-12-11

The package goes to Prof. Schatten as one folder of Word and Excel files. Links inside the
documents open the other files in that folder, plus the live site and this repository.

| File in the package | Deliverable | Copy in this folder |
|---|---|---|
| 0 Cover Letter.docx | What is in the package | no |
| 1 Reviewer Guide for Prof Schatten.docx | How to review everything | no: it holds his login, so it is never committed |
| 2 Investor Memo.docx | Investor memo (2 pages) | no |
| 3 Tieout Financial Model.xlsx | Financial model | `Tieout Financial Model.xlsx` (2026-12-08) |
| 4 Tieout Traction Records.xlsx | Traction records | no |
| 5 Operating Handbook.docx | System map; experiments, failures and fixes; code and live links | no |
| Repository records/ | Copies of `finance/costs.csv`, `docs/DECISIONS.md`, `docs/contributions.md`, `docs/interviews/2026-11-08-P-001.md` | they live at those paths |
| Earlier course submissions/ | The `submissions/*.docx` files and the Oct 6 build note | `submissions/` |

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
