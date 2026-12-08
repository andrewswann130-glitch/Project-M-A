# Tieout: experiments, failures, and fixes

Compiled December 8, 2026 from `origin/main` at `734cb4c`, the build notes, the September submissions and GitHub.
Every result below is quoted from a record and names it. All test data is SYNTHETIC. No result here comes from a real customer.

## 1. The frontier experiment

**Question** (set September 29, `submissions/BUS3221_Sept29_GoNoGo_Tieout_Swann.docx` §5): can an AI pipeline turn an
unfamiliar small business's raw records into a package whose earnings and issues hold up against an answer key and an
experienced reviewer?

**Planned design.** Baseline: the same files given to one model with one generic prompt. Three runs per company per arm,
on held-out companies with sealed answer keys. Targets set before running: earnings within 5% of the key, 80% of must-find
issues caught, every number traced to a source page.

**What was run.** The planned comparison was not run. No held-out companies were built and no baseline result is recorded.
What exists is one live run of the AI reconciliation on the SYNTHETIC practice company, Hollins Creek Lawn, which the team wrote:

| Measure | Result | Record |
|---|---|---|
| Finds the planted conflict | Yes: "FY2024 v2 P&L at 1,145,100 vs the return's 1,157,750 (-12,650, does not agree)" | Commit `9155f56` message |
| Figures traced to a quoted line | "7/7 figures … (0 unverified)" | Commit `9155f56` message |
| Agrees with the rule-based pipeline | The rules found the same $12,650 gap on September 29 | `docs/build-notes/2026-09-29-intake.md` |
| Runs | 1 | No raw output was saved |
| Cost | Not measured. Ceiling of $0.09 for this company, ESTIMATE | `finance/Tieout_Financial_Model.xlsx`, tab "Unit economics" |
| Reliability | The first live calls failed twice, then timed out the site four times (section 3) | Commit `9155f56`; pull request #82 |
| Human intervention | Staff start each run and read the result; nothing is saved or sent automatically | `tools/intake/web.py` |

**What it showed.** The model can read 25 messy files and reach the same answer as the hand-written rules, with a citation
the code checks for every figure. It also raised issues the rules do not: conflicting P&Ls, expenses that do not foot, a
duplicate bank statement, customer concentration (commit `9155f56`).

**Limits.**
- One run on one company, and the team wrote that company and its answer key. The September 29 build note calls this "grading our own homework".
- No baseline arm, so there is no evidence the pipeline beats a single prompt.
- No unfamiliar case. The course definition of the experiment asks for one.
- Consistency across runs, cost and review time were not measured.

**What would finish it:** build two held-out companies, run both arms three times, log token usage from each response,
and time the human review.

## 2. Other experiments

| Date | What was tested | Result | Decision | Record |
|---|---|---|---|---|
| Sept 16–17 | Market prices for three early ideas, from published pages | An operations audit's price band "sits squarely in market"; screening briefs were the "most crowded" | Dropped all three for the seller-side package | `docs/market-comparison.md`; `evidence/research/` |
| Sept 24–29 | Buyer-scouting idea ("Owner Scout") | Dropped on Professor Schatten's advice | Renamed the company Tieout | Go/no-go §2 |
| Sept 29 | A planted defect in the financial model | The workbook's own checks stayed TRUE; the defect showed only in the downside case | Added a scan that every month uses the same formula | Go/no-go §3; `tools/tests/test_financial_model.py` |
| Sept 29 | Rule-based pipeline on Hollins Creek | "34 sensitive numbers should be hidden"; the v2 P&L is "$12,650 short" | Kept as the baseline every AI path is checked against | `docs/build-notes/2026-09-29-intake.md` |
| Nov 5–30 | Whether a marketplace existed, then a synthetic one | Audit: "There is no public business marketplace". A SYNTHETIC one was then built | Real listings stay unsupported | `docs/marketplace-functionality-audit.md`; pull request #26 |
| Dec 1–2 | Agent tool layer and a two-model router | Offline tests pass. "Verified live" once from a laptop, no output saved | Limited to practice rooms | Pull requests #54, #55, #67, #72 |
| Dec 2 | Hybrid document sort: rules, then a routine model, then Claude | Stubbed tests pass. No accuracy figure exists | Shipped behind configuration; issue #70 open | Pull request #68 |
| Dec 3 | Accessibility audit | "0 violations on 29 pages × 2 widths"; "Internal crawl of 21 URLs: no broken links" | Fixes merged | Pull request #74; `audit/axe.py` |

## 3. What broke and how it was fixed

| Date | What broke | Cause | Fix | Test left behind |
|---|---|---|---|---|
| Sept 29 | A card number at the end of a sentence was not redacted | The pattern skipped numbers followed by a period | Before git history | `test_intake.py::test_7_regression_card_number_at_end_of_sentence` |
| Nov 5 | Pages failed under load: "240 requests gave 67 errors before the fix and none after" | A threaded server shared one database connection | `0802c7b` | In `test_deployment.py` |
| Nov 13 | The launch gate accepted bad proof: "42 failures and 22 passes before the fix, then passed all 64" | Malformed proof did not fail closed | `b3fb877` | `test_launch_readiness.py` |
| Dec 1 | An empty sign-in request to the demo signed anyone in as staff | The role defaulted to staff | `37418fa` | `test_demo_login.py::test_a_missing_or_unknown_role_signs_nobody_in` |
| Dec 1 | The first live AI call crashed, then returned cut-off JSON | The reply began with a thinking block; the output limit was 2,000 tokens | `9155f56` | `test_ai_reconcile.py::test_a_leading_thinking_block_is_skipped` |
| Dec 1–2 | An owner who had signed an older NDA could not sign the current one | The form was not tied to the current version | Pull request #62 | `test_accounts.py::test_an_owner_can_sign_the_current_agreement_after_signing_an_older_version` |
| Dec 1–3 | **Every sign-in on the live site returned an error: "database is locked"** | The mail worker wrote every 20 seconds against a read transaction a web request had left open | Pull requests #79, #80 and #81, merged in sequence on December 3 | `test_store_locks.py::test_rollback_journal_reproduces_the_outage` and two more |
| Dec 3 | The live site returned 502: "WORKER TIMEOUT at 12:24, 12:38, 12:48, 13:09" | The Claude call ran inside the web request on a single worker | Pull request #82: run it in the background | `test_ai_reconcile_ui.py::test_a_slow_claude_call_does_not_hold_the_request` |

The sign-in outage is the clearest case of the course rule "write the repro before the fix": the first test in
`tools/tests/test_store_locks.py` reproduces the outage, and the next two prove the fix.

**Still open**

| What | State | Record |
|---|---|---|
| A storage key was pasted into a chat on November 13 | Replacement not recorded | `docs/demo-2026-12-01-readiness.md` |
| Retrying AI reconciliation after a timeout does nothing | No fix, no test | Issue #83 |
| The agent self-test leaves temporary databases behind | No fix, no test | Issue #63 |
| `test_browser.py::test_owner_can_send_a_folder_with_subfolders_and_see_skipped_files` fails in the cloud development container | Passes in GitHub CI; cause in the container unknown | Pull request #72 |
| No record confirms sign-in works on the live site after #81 | Not checked | Pull request #79 checklist |
| One release reached the live demo before its tests had run, and they then failed | Process gap: a failed run does not block a deploy | `docs/client-ready-handoff.md` |

## 4. The assumption reality challenged most

**Assumption:** an owner who wants to sell will hand over tax returns, bank statements and P&Ls once asked. The whole
model depends on it: 6% of owners reached ask for a check-up and 35% of those become clients (`finance/build_model.py`,
both labelled Guess, sourced "No outreach yet").

**What happened:** the team spoke with business owners in Lexington, Virginia, and they declined to share their business
information (reported by Andrew Swann, December 8, 2026; not yet logged, see `traction-records.md`).

**Response:** the recommendation in the investor memo is to change the channel to brokers and CPAs, who already hold the
records and the owner's trust, and to run the 30-broker test set on September 29.

**Other assumptions the records contradict**

| Assumption | What the record shows |
|---|---|
| "API cost per report $2–8", later $16 a business | The code's own limits cap one reconciliation run near $0.28 (ESTIMATE). Never measured |
| Human review takes 45–90 minutes, later 6 hours, later 15 | Three different guesses. "Measure on the practice business by Oct 1" was not done |
| "Flat fees only. No success fees" (September 24) | The model and the site carry a 2% sale percentage |
| "The original file is thrown away" (September 29) | Reversed October 1: owner uploads keep the original (`docs/build-notes/2026-10-01-client-portal.md`) |
| The three go/no-go tests would run by October 15 | None ran |

Every demand, conversion and sales-cycle input is still an untested guess.
