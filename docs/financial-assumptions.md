# Financial assumptions — v0 (2026-09-10)

**Every line here is an ASSUMPTION until an actual replaces it.** Actuals live in `finance/actuals.csv`
and never in this file. Each assumption carries a basis and what would falsify it.

Status legend: `GUESS` (no evidence yet) · `SOURCED` (evidence in the store) · `MEASURED` (we observed it)

## Cross-cutting: cost to produce one report

| Item | v0 value | Status | Basis | How we will replace it |
|---|---|---|---|---|
| API cost per report | $2–8 | GUESS | Rough token estimate for a 30–80 page document corpus | Instrument the pipeline; log actual token spend per run |
| Human review minutes | 45–90 min | GUESS | No runs yet | Time every run starting with the first |
| Tooling / subscriptions | $0 beyond course-required Claude + ChatGPT | SOURCED | Evidence rows `price` / $100 USD-mo and $20 USD-mo, source `reference/BUS3221_Managing AI 2026.docx`, class `stated` | Track in `finance/costs.csv` |
| Rework rate | unknown | GUESS | — | Count reports needing a second pass |

Gross margin is meaningless until human review minutes are measured. That measurement is the single
most important number in September.

## Opportunity A — AI Operations Audit

| Assumption | v0 value | Status | Falsified by |
|---|---|---|---|
| Price | $1,200 fixed fee | GUESS | <2 of 8 conversations willing to pay >$500 |
| Conversion, warm intro → sale | 15% | GUESS | 20 warm intros producing 0 sales |
| Sales cycle | 2–4 weeks | GUESS | First real pipeline |
| Reports deliverable per week (team of 3) | 2 | GUESS | First two real runs |
| Client will supply real operational data | yes, under NDA | GUESS | First three asks all refused |

## Opportunity B — Done-for-you process

| Assumption | v0 value | Status | Falsified by |
|---|---|---|---|
| Price | $600/mo | GUESS | Conversations |
| Setup/integration effort, first customer | 20–40 hrs | GUESS | Actual first integration |
| Setup effort, second customer same vertical | <10 hrs | GUESS | If not, the vertical thesis is wrong |
| Monthly operating effort per customer | 2–4 hrs | GUESS | First month of operation |
| Churn | low; process is load-bearing | GUESS | — |

## Opportunity C — Screening briefs

| Assumption | v0 value | Status | Falsified by |
|---|---|---|---|
| Price | $900/target | GUESS | Conversations |
| Targets screened per buyer per month | 3–8 | GUESS | Ask directly in conversations |
| Warm intros available via alumni network | 15+ | GUESS | Actual outreach |
| Turnaround expected | 48–72 hrs | GUESS | Ask directly |

## Break-even framing

The course economics are small enough that break-even is a real target, not a formality:

- Fixed monthly cost floor: ~$120/member in required subscriptions, plus API usage.
- At Opportunity A pricing, one sale covers the team's tooling for the semester.
- At Opportunity B pricing, two customers cover it recurring.

**Do not put these in a deck yet.** They are placeholders whose purpose is to make explicit what we
have to go learn between now and Sept 29.
