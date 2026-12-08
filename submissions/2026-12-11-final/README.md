# Tieout: the whole company

BUS 3221 final package, December 11, 2026. Andrew Swann and Luke Noack.

This folder is the index. The company itself is the repository around it. The test is whether someone who has never met
the team could run it on Monday, so every item below says where to look and how to check it.

**Status in one paragraph.** The product is built, tested and live. It has no customers, no revenue and no logged
customer conversation. It is not cleared to take a real client's documents. The team's draft call is to pivot the sales
channel to brokers and CPAs and run one decisive demand test (`investor-memo.md`).

## The six deliverables

| # | Deliverable | File | Authoritative records behind it |
|---|---|---|---|
| 1 | Investor memo (2 pages) | `investor-memo.md` (also `investor-memo.docx` and `investor-memo.pdf`) | Everything below |
| 2 | Financial model | `finance/Tieout_Financial_Model.xlsx` (a copy is at the repository root) | Inputs: `finance/build_model.py`. Actuals: `finance/actuals.csv`, `finance/costs.csv` |
| 3 | Traction records | `traction-records.md` | `finance/actuals.csv`, `evidence/evidence.db`, the `inquiries` database, `docs/interviews/` |
| 4 | System map | `system-map.md` | `docs/records-architecture.md` and the code |
| 5 | Experiments, failures, and fixes | `experiments-failures-fixes.md` | `docs/build-notes/`, git history, pull requests, `tools/tests/` |
| 6 | Code and live links | This file, below | GitHub and the live site |

### Reading the financial model

Open `finance/Tieout_Financial_Model.xlsx`. Type 1, 2 or 3 in `Inputs!C3` to switch between the bad, expected and good cases.

| Tab | What it holds |
|---|---|
| Summary | The answer for one client, the company's monthly costs, and year one |
| Inputs | Every assumption, with three cases, a "Guess or fact" label and its source. **Assumptions live only here** |
| Monthly | Twelve months, all formulas |
| Unit economics | Cost to acquire a customer, margin per sale, AI cost per transaction, break-even. All formulas, plus labelled reference rows for the AI cost of one run |
| Actuals | What really happened. Copied from the two ledger files each time the model is built. **Actuals live only here** |
| Checks | Seven checks that the math agrees; all TRUE |

To rebuild and verify it:

```bash
python finance/build_model.py
```

```bash
soffice --headless --calc --convert-to xlsx --outdir finance finance/Tieout_Financial_Model.xlsx
```

```bash
python tools/tests/test_financial_model.py
```

The second command recalculates the workbook so the test can read its values; opening it in Excel and saving does the
same. The last run printed: "PASS: 108 numbers compared, 0 mismatches, 0 formulas out of line, checks tab all TRUE".

## Code and live links

| What | Where | Checked |
|---|---|---|
| Source, tests, version history | https://github.com/andrewswann130-glitch/Project-M-A (private; the instructor needs to be added as a collaborator) | December 8, 2026 |
| Live site | https://tieoutbusiness.com | HTTP 200, December 8, 2026 |
| Health check | https://tieoutbusiness.com/healthz | Reported commit `734cb4c`, schema 7, status ok. That is the head of `main` |
| Sample report (synthetic) | https://tieoutbusiness.com/sample-report | HTTP 200 |
| Pricing | https://tieoutbusiness.com/pricing | HTTP 200 |
| Marketplace (synthetic) | https://tieoutbusiness.com/marketplace | HTTP 200 |
| Sign-in | https://tieoutbusiness.com/login | HTTP 200. Sign-in itself was not exercised in this check |
| Privacy | https://tieoutbusiness.com/privacy | HTTP 200 |
| Older demo service | https://tieout-app.onrender.com | HTTP 503: suspended by the team (`docs/client-ready-handoff.md`) |

Repository facts at `734cb4c`: 224 commits from September 30 to December 3, 2026; 67 pull requests (56 merged);
41 test files with 546 test functions; 15,664 lines of Python outside tests. The latest CI runs on `main` succeeded
(run 177, December 8; run 175, December 3).

**What the instructor can and cannot see without an account.** The public pages, sample report and marketplace are open.
The staff data room and the owner portal need an account, and the live service is not in demo mode, so the demo logins
in `README.md` at the repository root do not work there. To show those surfaces, run the app locally in demo mode
(next section) or have a team member sign in and share the screen.

## Running the company on Monday

| To do this | Do this | Reference |
|---|---|---|
| Run the app locally with the synthetic company | `start_demo_rehearsal.bat` on Windows, or the "To try demo mode locally" steps | `README.md` (repository root) |
| Run the tests | `python -m pytest tools/tests -q` | `CLAUDE.md` |
| Answer a website inquiry | Sign in, open `/pipeline`, record the contact and next action | `tools/intake/prospects.py` |
| Log a conversation | Copy `docs/interviews/TEMPLATE.md`, then `python -m evidence_importer conversation …` | `traction-records.md` §3a |
| Take on a real client | Do not, until every item in the launch list is closed | `docs/client-ready-handoff.md`, `docs/runbook-real-client.md` |
| Record money received or spent | Add a row to `finance/actuals.csv` or `finance/costs.csv`, then rebuild the model | `docs/records-architecture.md` |
| Change code | Issue, branch, tests, review, pull request; a person approves every merge and deploy | `AGENTS.md`, `docs/AGENT_WORKFLOW.md` |
| Deploy | A merge to `main` goes live on the `tieout-clients` service within minutes | `docs/client-ready-handoff.md` |
| Find where a record lives | One table lists every record type and its single home | `docs/records-architecture.md` |

## Obligations and open risks a new operator inherits

- **No customer obligations exist.** No engagement has been signed and no money has been taken.
- **A storage key was exposed in a chat on November 13** and its replacement is not recorded (`docs/demo-2026-12-01-readiness.md`).
- **The 2% sale percentage assumes a licensed partner.** None is in place (`docs/pricing.md`).
- **The NDA wording has not been reviewed by a lawyer** (`tools/intake/nda.py`).
- **Consent for AI processing rests on the NDA clause, not on a check in code** (issue #73).
- **A failed test run does not block a deploy** (`.github/workflows/python-package.yml`).
- Nine places where documents and code disagree are listed in `system-map.md` §5.

## What the team still has to add before submitting

1. The Lexington owner conversations: dates, business types and what was said (`traction-records.md` §3a).
2. The real inquiry count from the live site (`traction-records.md` §3b).
3. Any hosting or domain charges actually paid, in `finance/costs.csv`.
4. The call. The memo's recommendation is a draft; the decision is the team's.
5. Each member's own account of their contribution. The memo's table is counted from git history.

## How this package was made

Claude Code compiled these documents on December 8, 2026 from the repository, GitHub and a check of the live site, on
Andrew's instruction. It added the "Unit economics" tab and the ledger-fed "Actuals" tab to the model and corrected the
subscription input from three people to two. It did not invent any customer, quote, count or result. Items it could not
verify are marked as not verified.
