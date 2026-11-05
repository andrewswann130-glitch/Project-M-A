# Tieout instructions for Copilot coding and code review

Read `AGENTS.md`, `docs/records-architecture.md`, `docs/PRODUCT_VISION.md`, and
`docs/DEVELOPMENT_ROADMAP.md`. Follow the scoped issue and verify current code;
do not interpret the product vision as a list of implemented features.

Tieout is a Flask/Jinja service site, private staff data room, and owner portal.
Use Python plus plain CSS/JavaScript. App: `tools/intake/`; tests:
`tools/tests/`; financial model: `finance/build_model.py`. A private client room
is not an approved public listing. Marketplace work begins with issue #1's
analysis-only report; no production marketplace changes are approved yet.

Preserve canonical records and derived financial figures. Never invent
customers, evidence, results, credentials, or passing tests. Keep SYNTHETIC and
ESTIMATE labels in the records/artifacts. Evidence needs source, retrieval
date, and verbatim support. Preserve contributor identity and existing work.
Use synthetic fixtures only; never commit secrets, databases, uploads, or real
seller data, and never transmit real seller documents without specific
authorization.

Preserve server-side default-deny access, owner isolation, CSRF, upload
validation, NDA gates, read-only View as client, explicit report release,
private notes, redaction, watermarks and logging. Public copy must avoid
audit/review/compilation, preserve disclosures and existing model-derived
pricing, and never display the internal flat-fee figure as a public price.

Use a branch and PR. Reproduce a bug before fixing it; leave a regression test.
Run `python -m pytest tools/tests -q` in the Linux/cloud environment or
`.venv\Scripts\python.exe -m pytest tools/tests -q` on Windows. Run blocking
flake8 for E9,F63,F7,F82. UI changes need real browser checks and screenshots;
report unavailable checks and skips honestly.

Review for cross-client record access, unsupported or duplicate earnings
adjustments, confidential fields reaching public output, and behavior changes
without meaningful tests. Verify every observation against code.

Human approval is mandatory before merge or production deployment. Never
write main, enable auto-merge, or treat AI approval as a human approval.
Authentication/access changes, migrations, financial calculations, secrets,
and infrastructure changes need explicit scope approval. Stop after two failed
repair attempts on the same problem. No paid overages or bot-trigger loops.
The initial daily automation may inspect and create scoped issues only.
