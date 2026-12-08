# Project instructions — BUS 3221 company

## What this repo is
The operating system for our company in BUS 3221 (Managing AI, Prof. Schatten, Fall 2026).
Everything the company knows, decides, or sells lives here or is pointed to from here.
Course requirements live in `reference/` and in the project doc `claude/bus3221-syllabus.md`.

## Non-negotiables from the syllabus
- **No fabricated evidence.** Customer contacts, quotes, results, and revenue must be real and
  traceable to a source. Fabrication is an Honor System violation. Anything modeled, estimated, or
  synthetic must be labeled `SYNTHETIC` or `ESTIMATE` in the record itself, not just in prose.
- **Every team member writes code.** Substantial coded contributions across multiple business
  functions, individually explainable and modifiable. Commit under your own name.
- **Assumptions are separated from actuals.** Never mix them in the same column, sheet, or table.
- **Records are connected, not re-keyed.** If a number appears in two places, one of them is derived.
- **Failures are preserved.** When something breaks, write the repro before the fix, and leave a test
  behind that catches it.

## Working rules for Claude Code
1. Read `docs/records-architecture.md` before creating any new file that stores business data.
   Each record type has exactly one authoritative home. Do not invent a second one.
2. Never write an unsourced number into `evidence/` or any doc under `docs/`. Every evidence row
   carries `source_url` (or `source_file`), `retrieved_at`, and a `verbatim` excerpt.
3. Estimates are allowed and useful — tag them `ESTIMATE` and record the derivation in the same row.
4. Prefer extending `tools/evidence_importer/` over writing one-off scrapers.
5. Tests live in `tools/tests/` and must run with `python3 -m pytest tools/tests -q` (or
   `python3 tools/tests/test_importer.py` with no pytest installed).
6. When you change the evidence schema, migrate `evidence/evidence.db` and bump `SCHEMA_VERSION`.
7. **Every UI change must follow `design.md`** — its colors and their roles, the Inter type scale,
   the 8px spacing grid, radii, shadows, component specs, imagery rules and do's/don'ts. Do not
   introduce a color, font, radius or shadow that isn't in `design.md`; change `design.md` first.
   This applies to the Jinja templates/CSS in `tools/intake/` and to the React `frontend/` alike.

## Shared engineering and release policy

Read `AGENTS.md`, `docs/PRODUCT_VISION.md`, and
`docs/DEVELOPMENT_ROADMAP.md` before work. These files describe the current
product target and development sequence; do not treat planned features as
implemented.

Use a scoped issue, separate branch, tests, independent AI review, and PR.
Human approval is mandatory before any merge, main push, or production
deployment. Never enable auto-merge. Main changes can trigger Render.
Authentication/data-access changes, migrations, financial calculations,
secrets and infrastructure require explicit scope approval. Do not delete
production data, access real seller records without specific authorization,
or enable paid overages. Stop after two failed repairs of the same problem.

Preserve Luke's and all contributors' work and attribution. AI contributions
do not replace the syllabus requirement for each student to write substantial,
explainable code. Do not claim a cloud agent, review, or automation ran until
an actual session/check has been observed.

## Current architecture

- Flask/Jinja, plain CSS and JavaScript in `tools/intake/`; no frontend
  framework or Node runtime requirement for the application.
- Staff data-room/owner-portal SQLite and uploaded files are separate from
  hosted Neon Postgres inquiry storage. Consult `docs/records-architecture.md`.
- Financial outputs are derived through the existing pipeline and
  `finance/build_model.py`; preserve the current pricing decisions (`docs/DECISIONS.md`).
- Tests are in `tools/tests/`. On Windows use
  `.venv\Scripts\python.exe -m pytest tools/tests -q`; on Linux/cloud use
  `python -m pytest tools/tests -q` in the prepared environment.
- Preserve failing reproductions and meaningful regression coverage. Report
  actual commands, results, skips and unavailable browser checks. Do not
  weaken tests to pass.

## Current scope

The product has a public service site, private staff rooms, an owner portal,
and clearly synthetic practice material. The public site is
https://tieoutbusiness.com, served by the Render service `tieout-clients`
(`render-real-client.yaml`, `demo_mode: false`), which auto-deploys `main` on
commit. The old demo service `tieout-app` is suspended; point nothing at it.
Accounts, the mail queue, MFA and the staff hub are built, and closed until a
server meets `config.opening_problems`. Don't rebuild them.
`docs/client-ready-handoff.md` says what is verified.

The new marketplace assignment starts with issue #1's analysis-only report.
Do not assume private businesses are public listings or automatically publish
seller records. Implementation waits for the audit and human scope gate.

The first recurring development review reads code/roadmap/CI and creates
evidence-backed issues only. It may not implement, auto-assign, merge, or
deploy. The canonical prompt and setup checklist are in
`.github/prompts/tieout-daily-development-review.md` and
`docs/AGENT_WORKFLOW.md`.

Historical course materials remain in `reference/` and existing project docs;
the old pre-selection state is not the current product status.
