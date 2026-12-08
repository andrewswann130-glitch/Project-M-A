# Tieout: investor memo

BUS 3221, final package, December 11, 2026. Andrew Swann and Luke Noack.
**DRAFT for the team to edit.** Every figure points to a record in this repository; see `README.md` in this folder for the index.

## The company

Tieout prepares a small-business owner's records for a sale. It checks that revenue on the profit-and-loss statements agrees with the filed tax returns and the bank deposits, documents the earnings add-backs that have support, lists the questions a buyer's lender will raise, and produces a report and a blind buyer summary (`docs/PRODUCT_VISION.md`). The offer is a quoted engagement fee plus 2% of the sale price through a licensed partner (`docs/pricing.md`). No licensed-partner arrangement exists yet.

## What is built

A working system is live at https://tieoutbusiness.com (checked December 8, 2026: commit `734cb4c`, the head of `main`). It has a public site, a staff data room, an owner portal, and a synthetic marketplace: 15,664 lines of application Python, 546 test functions in 41 files, 224 commits and 56 merged pull requests since September 30. AI reads redacted documents and reconciles them with a citation for every figure; people accept or reject each add-back and release every report (`system-map.md`).

The service is **not cleared for real clients**. Real email delivery, a verified off-site backup and restore, and reviewed NDA wording are still open (`docs/client-ready-handoff.md`).

## Traction

| Stage | Count | Record |
|---|---|---|
| Outreach messages sent | 0 | `docs/broker-referral-email.md` is marked "DRAFT… Not sent" |
| Customer conversations logged | 0 | `docs/interviews/` holds only templates |
| Paying clients | 0 | `finance/actuals.csv` has no rows |
| Revenue | $0 | `finance/actuals.csv` |

The team spoke with business owners in Lexington, Virginia, who declined to share their business information (reported by Andrew Swann, December 8, 2026). These conversations are not yet logged with dates and counts, so they are not counted above. Details are in `traction-records.md`.

## Economics

All figures are the expected case of `finance/Tieout_Financial_Model.xlsx`, tab "Unit economics". Each rests on inputs labelled Guess, because no customer has tested them.

| Measure | Value | Status |
|---|---|---|
| Cost to acquire a customer, cash | $142 | ESTIMATE from guessed reach and conversion |
| Cost to acquire a customer, with our time at $25 an hour | $447 | ESTIMATE |
| Cash margin per sale on a $3,500 fee | $3,382 (97%) | ESTIMATE |
| Margin per sale after paying ourselves | $3,007 | ESTIMATE |
| AI cost per job, as modelled | $16 | Guess |
| AI cost per reconciliation run, ceiling from the code's limits | $0.28 | ESTIMATE; no live run has logged tokens |
| Break-even | 0.14 paying clients a month | ESTIMATE |

Cost is not the constraint. One client in seven months would cover $410 of monthly costs. The model needs 48 owners reached per paying client, and the team has reached none through a logged channel.

## Who built what

| Contributor | Commits on `main` | Work |
|---|---|---|
| Andrew Swann | 111, plus 51 merges | Data room, tie-out pipeline, owner portal, accounts and MFA, email queue, backups, finance model and ledgers, AI reconciliation, public site, deployment. 74 of the 111 carry an AI co-author line |
| Luke Noack | 4, plus 7 merges | Owner-portal Templates tab (`2709631`), site photographs. Opened 12 pull requests; the 8 merged ones (the AI agent layer and hybrid document sort) contain commits authored by Claude. Reviewed and merged the marketplace (#26). Opened 9 of 17 issues |
| AI agents (Claude, Codex, Copilot) | 38 | Agent tool layer, hybrid sort, synthetic marketplace, interface redesigns, audits. A person merged every pull request |

Counts are from `git log origin/main` at `734cb4c`.

## What reality challenged

The model assumed owners would hand over tax returns and bank statements once asked. The owners the team approached would not share information at all. The September 29 go/no-go set three tests before continuing: 30 brokers contacted, review hours timed, and the pipeline compared with a one-prompt baseline. None was run (`experiments-failures-fixes.md`).

## The call: pivot

**Recommendation (draft): pivot the channel, from selling to owners directly to working through brokers and CPAs.**

- The owners the team approached would not share records with a company they did not know. Brokers and CPAs already hold those records and that trust.
- The broker path is built and unused: a "For brokers" page, a referral email, and a discovery guide.
- The product works on synthetic data. Closing now would discard it without one real demand test.
- Continuing unchanged is not supported: zero revenue and zero logged conversations after ten weeks.

**The test that decides it** is the one set on September 29 and never run: offer a free draft package to 30 brokers. Three or more agreeing to send a listing's documents under NDA means continue. None means close.
