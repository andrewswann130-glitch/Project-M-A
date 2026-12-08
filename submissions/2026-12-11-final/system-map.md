# Tieout: system map

Every function of the business, the tool behind it, what AI does, where a person decides, and where each record lives.
Read from `origin/main` at commit `734cb4c` on December 8, 2026. Paths are relative to the repository root;
`ti/` means `tools/intake/`. "Built" means the code and its tests exist in the repository. It does not mean the function
has served a real client: none has.

The authoritative list of record homes is `docs/records-architecture.md`. This map is a derived view of it and of the code.

## 1. The customer's path

| Function | Tool behind it | What AI does | Where a person decides | Where the record lives | Status |
|---|---|---|---|---|---|
| Public site | Flask and Jinja: `ti/web.py`, `ti/sample.py`, `ti/exhibit.py` | Nothing | Public copy rules in `AGENTS.md` | None stored. The 2% figure is read from the model | Built; live |
| Lead capture | Readiness-check form: `ti/inquiries.py` | Nothing | None | `inquiries` table: Neon Postgres when hosted, `DATA_DIR/inquiries.db` locally | Built; live |
| Lead follow-up | Staff queue at `/pipeline`: `ti/prospects.py` | Nothing. Reply drafts are fixed templates | A person records each contact and the next action | The same `inquiries` row | Built |
| Outreach and campaigns | Draft documents only: `docs/broker-referral-email.md`, `docs/broker-discovery-guide.md` | Nothing in code | A person sends each message | Not defined ("TBD" in `docs/records-architecture.md`) | **Not built. Nothing sent** |
| Conversation log | `tools/evidence_importer conversation` | Nothing | A person logs each conversation the same day | `evidence/evidence.db`, table `conversations` | Built; **empty** |
| Onboarding and NDA | `ti/nda.py`, `ti/onboarding.py`, `ti/portal.py` | Nothing | The owner e-signs a versioned text, or staff record a signature | `engagements`, `access_log` | Built. NDA wording not reviewed by a lawyer |
| Document upload | `ti/pipeline.py`, `ti/uploads.py`, `ti/portal.py` | See "Sorting" | Real uploads are refused until the server is opened and an NDA is recorded (`ti/config.py`) | `documents`; original files in `DATA_DIR/uploads/` | Built; real uploads closed |
| Sorting documents | Rules first: `ti/classify.py` | Only when the rules are unsure: a routine open-weight model, then Claude (`claude-sonnet-5-5`, `ti/ai_assist.py`). The model's quote must appear in the text | Unsure files are flagged `needs_human`; staff can relabel | `documents.doc_type`, `sorted_by` | Built; tested with stubbed models |
| Redaction | `ti/redact.py` | Nothing. Runs before any model sees text | Text is not saved if a sensitive number is left | `documents.redacted_text` | Built |
| Reading figures | `ti/extract.py`, `ti/figures.py` | Nothing | None | Not stored; recalculated | Built |
| Tie-out (rules) | `ti/tieout.py`, `ti/analysis.py` | Nothing | Staff review the result | Not stored; recalculated from `documents` and `adjustments` | Built |
| Tie-out (AI) | `ti/ai_reconcile.py` | Claude (`claude-sonnet-5-5`) reads redacted text and reconciles P&L, return and deposits. A figure is "verified" only if it is found in the cited document | Staff start each run. Runs only with an API key set | Not stored (held in memory for the page) | Built; one live run on synthetic data |
| Hybrid AI analysis | `ti/agent_router.py`, `ti/agent_tools.py` | A routine model calls the rule-based tools; Claude writes the summary. The tools do the arithmetic | Practice rooms only; real rooms are refused | Not stored; each run is logged | Built; not run live in CI |
| Add-backs and earnings | `ti/adjust.py` | Nothing | A person accepts or rejects every add-back | `adjustments`, `adjustment_resolutions` | Built |
| Diligence issues | `ti/issues.py` | Nothing | Staff set each issue's status | `issue_status` | Built |
| Value range | `ti/valuation.py` | Nothing | Shown as an ESTIMATE | Recalculated; benchmarks are constants in code | Built |
| Report and buyer summary | `ti/report.py`, `ti/briefing.py` | Optional Claude draft of one overview paragraph | Staff edit before sending | Draft in `profiles.description`; the rest recalculated | Built |
| Release to the owner | `ti/staff_portal.py`, `ti/portal.py` | Nothing | Staff release, and can withdraw, each report | `releases` | Built |
| Questions to the owner | `ti/requests_owner.py`, `ti/staff_portal.py` | Nothing | Staff send each question | `requests`, `messages` | Built |
| Marketplace listings | `ti/listings.py`, `ti/listings_web.py` | Nothing | Staff certification plus seller and staff approval of the same content | Seven listing tables in `intake.db` | Built; **synthetic listings only** |

## 2. Running the company

| Function | Tool behind it | What AI does | Where a person decides | Where the record lives | Status |
|---|---|---|---|---|---|
| Email | Queue with an SMTP adapter: `ti/notify.py` | Nothing | Staff retry failed mail | `outbox` | Built; real delivery not verified |
| Accounts, roles, MFA | `ti/accounts.py`, `ti/auth.py`, `ti/staff_ops.py` | Nothing | Staff approve each registration; staff MFA is forced on a server | `users`, `invites` and related tables | Built; closed until `config.opening_problems` is empty |
| Backups | `ti/backup.py`, `ti/offsite.py` | Nothing | A restore must be proven before opening | An S3-compatible bucket, encrypted | Built; no live provider proven |
| Financial model | `finance/build_model.py` writes `finance/Tieout_Financial_Model.xlsx` | Nothing | The team sets every input | Inputs in `finance/build_model.py` | Built; tested by `tools/tests/test_financial_model.py` |
| Money received | `ti/ledger.py` | Nothing | Whoever records the payment | `finance/actuals.csv` | Built; **no rows** |
| Costs | `ti/ledger.py` | Nothing | Each cost row names a payer and an approver | `finance/costs.csv` | Built; one row ($0, free hosting) |
| Hours and job economics | `ti/economics.py` | Nothing | Staff log hours | `time_entries` | Built; no hours in the repository |
| Operating results | `/pipeline/results`: `ti/prospects.py` | Nothing | None | Derived from the ledgers, inquiries and rooms | Built |
| Market evidence | `tools/evidence_importer/` | Optional Claude extraction (`claude-sonnet-4-5`); the default is a rule-based extractor | None | `evidence/evidence.db`; export `evidence/evidence.csv` (11 rows) | Built |
| Hosting | Render: `render-real-client.yaml` | Nothing | A person approves every deploy | Render dashboard | Live as service `tieout-clients` |
| Tests and CI | GitHub Actions: `.github/workflows/python-package.yml` | Nothing | None | Run history on GitHub | Runs on every push and pull request. A failed run does not block a deploy |
| Development | Claude Code, Codex, Copilot: `AGENTS.md`, `docs/AGENT_WORKFLOW.md` | Agents write code, tests and reviews on branches | A person approves every merge and deploy | GitHub issues and pull requests | In use |

Not yet defined anywhere: a record home for customers and orders, for campaigns, and for feedback
(`docs/records-architecture.md` marks each "TBD").

## 3. Outside services

| Service | Used for | Where configured |
|---|---|---|
| Render | Hosting and the persistent disk | `render.yaml`, `render-staging.yaml`, `render-real-client.yaml` |
| Neon Postgres | Website inquiries only | `DATABASE_URL` |
| Anthropic API | Every Claude call | `ANTHROPIC_API_KEY` |
| An OpenAI-compatible host for an open-weight model | The routine tier of sorting and analysis | `OPENWEIGHT_*` in `.env.example`; in no Render file |
| Gmail SMTP | Account and notice email | `render-real-client.yaml`; delivery not verified |
| S3-compatible storage | Encrypted backups | `BACKUP_S3_*`; provider not chosen |
| GitHub | Source, pull requests, CI, Dependabot | `.github/` |
| Domain `tieoutbusiness.com` | Public address | `docs/client-ready-handoff.md` |

There is no payment processor. Stripe appears only as a fee assumption in the model.

## 4. Every place a model is called

| Where | Model | Runs only when |
|---|---|---|
| `ti/ai_assist.py`, sorting | `claude-sonnet-5-5` | An API key is set and the rules were unsure |
| `ti/ai_assist.py`, routine sorting | The configured open-weight model | All three `OPENWEIGHT_*` settings are present |
| `ti/ai_assist.py`, overview draft | `claude-sonnet-5-5` | A key is set and staff ask for it |
| `ti/ai_reconcile.py` | `claude-sonnet-5-5` | A key is set and staff start the run |
| `ti/agent_router.py` | `claude-sonnet-5-5` plus the open-weight model | A practice room, the self-test, or the command line |
| `tools/evidence_importer/extract.py` | `claude-sonnet-4-5` | `--extractor llm` and a key |

## 5. Where the documents and the code disagree

These are open. They are listed so a new operator is not surprised.

1. **Fee.** The model uses a flat $3,500 fee. The public site and `docs/pricing.md` say the fee is quoted and that no flat fee is published.
2. **The 2% is typed twice:** in `finance/build_model.py` and as a constant in `ti/valuation.py`.
3. **AI model.** The model prices Claude Opus 5.5; the code runs `claude-sonnet-5-5`.
4. **Tie-out tolerance.** The rules allow $1,000 or 0.5%; the AI path allows $1.
5. **Consent.** `render-real-client.yaml` says documents reach Anthropic only with the owner's consent. The code checks staff role and key; consent rests on the NDA clause (issue #73 is open).
6. **Open-weight host.** AI analysis refuses real rooms because the terms do not cover that host, yet document sorting would send a real room's redacted text to it when configured. The privacy page names only Anthropic.
7. **Deployment.** `render-real-client.yaml` says auto-deploy is off; `docs/client-ready-handoff.md` says the live service deploys on every commit to `main`.
8. **Costs.** `finance/costs.csv` lists only the free demo service. The live service's plan is not recorded there.
9. **Roadmap.** `docs/DEVELOPMENT_ROADMAP.md` says marketplace work waits for an audit; a synthetic marketplace is built.
