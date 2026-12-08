# Tieout: shared agent instructions

## Start here
Read this file, `CLAUDE.md` if using Claude, `docs/records-architecture.md`,
`docs/PRODUCT_VISION.md`, and `docs/DEVELOPMENT_ROADMAP.md`. Inspect the actual
branch, working tree, open issues, pending pull requests, and current tests.
The vision describes the target; the roadmap controls current scope. Neither
is evidence that a feature has shipped. Verify code and deployed behavior.
`docs/client-ready-handoff.md` records what is built and verified. Don't recreate
accounts, email, MFA or the staff hub; extend them only for a verified defect.

## Product and architecture
Tieout prepares owner-run businesses for sale: financial tie-outs, supported
earnings adjustments, diligence issues, business descriptions, and blind buyer
summaries. It has a public service site, private staff data rooms, and an owner
portal. Private rooms are not public business listings. Marketplace work starts
with the analysis task in issue #1; do not publish a room as a listing.

Use Python, Flask/Jinja, plain CSS and JavaScript. Application code is in
`tools/intake/`, templates in its `templates/` directory, assets in its `assets/`
directory, tests in `tools/tests/`, and the financial model in
`finance/build_model.py`. The data room uses SQLite; hosted inquiries use Neon
Postgres. Consult the records architecture for authoritative homes.

## Evidence, data, and authorship
- Never fabricate customers, conversations, quotes, credentials, results,
  revenue, or test outcomes. Preserve actual source provenance.
- Modeled data must be labeled `SYNTHETIC` or `ESTIMATE` in the record itself.
  Keep assumptions separate from actuals. Evidence rows carry `source_url` or
  `source_file`, `retrieved_at`, and a supporting `verbatim` excerpt.
- Each record type has one home. Repeated financial figures must be derived,
  not re-keyed. Extend `tools/evidence_importer/` rather than inventing a
  competing evidence pipeline. Evidence-schema changes need its migration and
  `SCHEMA_VERSION` update, after explicit approval.
- Use only synthetic development fixtures. Do not open real seller documents
  or send them to a model unless specifically authorized for the task. Never
  commit secrets, databases, `.env`, uploaded originals, or real owner data.
- Preserve Luke's and every other contributor's changes and authorship.
  Identify contributions from history; do not guess branch ownership.
  Never impersonate another team member. AI-authored work does not establish
  that a student personally made an explainable substantial contribution.

## Security and product invariants
Preserve default-deny route declarations, owner room isolation, CSRF, validated
uploads, NDA gates, read-only staff `View as client`, explicit report release,
hidden internal notes, redaction, watermarking, and activity logging.
Authenticate and authorize on the server for every record access. Do not
publicly expose raw seller financials or infer room access from a submitted ID.

Public pricing is a quoted engagement fee and no success fee (D-001 in
`docs/DECISIONS.md`); do not publish a $3,500 fee or a share of the sale price.
Do not change pricing, legal positioning, or financial assumptions to resolve
stale documentation. Keep CPA/no-assurance/advice disclosures and SYNTHETIC
marks. Public copy must avoid `audit`, `review`, and `compilation`.
Do not claim security certifications or citation precision that is absent.

## Development and validation
- Take one scoped issue at a time. Use a separate branch and a pull request.
  Preserve uncommitted work. No destructive resets, forced history rewrites,
  or direct changes to `main`.
- A confirmed bug needs a failing reproduction before the fix and a useful
  regression test. Do not remove assertions or silently skip checks to pass.
- Windows: use `.venv\Scripts\python.exe -m pytest tools/tests -q`.
  Linux/cloud: use `python -m pytest tools/tests -q` in the prepared environment.
  Install the checked-in requirements and use `.python-version` in CI.
- Run the existing blocking lint check:
  `python -m flake8 . --select=E9,F63,F7,F82 --show-source --statistics`.
  Install flake8 in the development environment if needed.
- Test the behavior changed. For UI changes, inspect representative desktop
  and phone layouts, keyboard access, and screenshots. Report when the browser
  test skips or browser verification is unavailable. A green skipped check is
  not proof that UI behavior was exercised.
- Report actual commands, results, skips, failures, and remaining limitations.
  Do not claim a deployment succeeded because CI passed.

## Review, human approval, and stopping
The initial pipeline is task -> agent branch/PR -> automated tests -> AI
review -> human approval -> merge. Agents must never merge, enable auto-merge,
push `main`, or deploy without explicit human approval. `main` changes can
trigger the live Render deployment, and that deploy has been seen not waiting for
CI, so a red check may not stop it. AI approval is not human approval.

Authentication, access-permission, data-migration, financial-calculation,
infrastructure, and secret changes require explicit approval before modifying
those behaviors. Older code must never run against a database at a newer schema:
it wouldn't enforce MFA. Rollback means restoring a compatible backup. Analysis/design may proceed meanwhile. Never delete
production data or buy services. Stay within the configured usage allowance;
do not enable paid overages, additional subscriptions, or unbounded retries.

For repeated failure, stop after two unsuccessful repair attempts on the same
problem and preserve a precise repro, useful logs, and the branch/PR. Never
trigger bot-to-bot feedback loops. The first daily review creates issues only;
it does not implement, auto-assign, merge, or deploy. Stay quiet on unchanged,
non-actionable runs; report meaningful actions and real blockers.

PRs explain the problem, resulting behavior, scope, tests, screenshots when
useful, migration/rollback risks, limitations, and any approval still needed.

## Code Review Rules
- Check cross-room access and owner-safe serialization; UUIDs and hidden UI
  controls do not replace server authorization.
- Check that SDE and released financial outputs remain derived from canonical,
  supported adjustments without counting the same expense twice.
- Check that a proposed public listing contains only explicitly approved blind
  content; creating a private client must never automatically publish it.
- Require truthful validation and preserve the human merge/deployment gate.

Pricing provenance: `docs/DECISIONS.md` D-001 (2026-12-08) replaced the earlier
`2% of the sale price, through a licensed partner`.
