# Tieout development roadmap

This is the current task sequence, not a record of completed features. Verify
current main and open work before starting. There are no invented delivery
dates, customers, test results, or revenue targets. See `PRODUCT_VISION.md` for
the target and `AGENTS.md` for engineering and approval rules.

## Initial operating policy
Separate branches -> PR -> automated tests -> independent AI review -> human
approval -> merge. No agent may merge or deploy on its own. Authentication,
data access, migrations, financial calculations, secrets and infrastructure
changes need explicit scope approval. Existing contributor work is preserved.

## First: establish a working GitHub agent loop
- [ ] Account owner completes student eligibility/benefit verification or an
  authorized Copilot subscription. Confirm actual cloud/partner entitlements
  in the account; do not buy a higher plan from conflicting marketing text.
- [ ] Verify both partners' repository access. Do not grant unknown accounts.
- [x] Merge the shared-instructions PR after human approval and CI checks.
- [ ] Run issue #1, `Audit Tieout's Business Marketplace Functionality`, with an
  enabled cloud agent. It produces a report-only PR with code references and
  honest execution results; no application functionality changes.
- [ ] Confirm an independent AI code review actually appears on a PR and that
  new pushes receive the configured follow-up review.
- [ ] Human checks and approves the resulting report. Do not treat a prepared
  issue, an unassigned issue, or a local report as a successful cloud session.
- [ ] Manually test the review-only daily cloud automation, then enable the
  weekday schedule. Its canonical prompt is
  `.github/prompts/tieout-daily-development-review.md`.

The browser subscription, agent settings, review setting and schedule are
external account configuration. Checking these boxes requires observed state,
not merely committing documentation. Keep usage bounded to the authorized plan
and configured allowance; no extra paid usage by default.

## Preserve and verify the foundation already in code
Do not reimplement these components or create duplicate issues without a
verified defect. Their existence in code is not a claim of passed tests or
production deployment:
- Browser dependencies and required browser checks in
  `.github/workflows/python-package.yml` and `requirements-test.txt`.
- Supporting-evidence and overlap controls in `tools/intake/adjust.py` and
  `tools/tests/test_addbacks.py`.
- An isolated public synthetic sample in `tools/intake/sample.py`.
- A factual team section in the existing landing template.
- Separate real-client configuration, startup safeguards and backup/restore
  tooling: `render-real-client.yaml`, `tools/intake/backup.py`,
  `tools/tests/test_deployment.py`, and `docs/runbook-real-client.md`.
- Staff inquiry follow-up, canonical onboarding handoff, draft responses and
  operating counts in `tools/intake/prospects.py` and related tests/guides.

Check the latest CI and synthetic behavior before marking any of this
verified. Do not provision infrastructure or onboard real records.

## Built: do not recreate
These are in `main`. Don't open implementation issues for them without a verified defect. Being in code isn't the same as
being verified on a real server; `docs/client-ready-handoff.md` says which is which.
- Mail queue, retries, truthful states, sealed links and SMTP adapter: `tools/intake/notify.py`, `tools/tests/test_mail.py`.
- Registration, pending access, verification, invitations for new and existing accounts, password reset and change, settings,
  session expiry and revocation, MFA with recovery codes, staff approval: `tools/intake/accounts.py`, `tools/intake/account_web.py`,
  `tools/intake/auth.py`, `tools/tests/test_accounts.py`.
- Staff hub: `tools/intake/staff_ops.py`. Onboarding from records: `tools/intake/onboarding.py`.
- Upload progress, processing states, replacement reasons, unread questions: `tools/intake/portal.py`.
- The whole journey, upgrades and recovery: `tools/tests/test_journey.py`, `tools/upgrade_check.py`.
- Client help and data-handling pages: `templates/help.html`, `templates/privacy.html`.

## Next: finish client readiness
Follow the launch checklist in `docs/client-ready-handoff.md`. Most of it needs a person: a mail provider and sender domain,
paid hosting and a disk, an off-site backup location, a support address, approved agreements and privacy wording, and a
retention schedule. Code work that remains:
- Older Templates defects listed in the handoff.
- Delivery reports from a chosen provider, once there is one.
- Resolve stale README pricing and records-architecture retention/example conflicts without changing approved prices or
  destroying records.

Definition of done for each issue: documented behavior, appropriate regression
coverage, actual test results, meaningful browser checks for UI, and a human-
reviewable PR. A configured staging service is not proof of client readiness.

## Marketplace implementation gate
After issue #1 succeeds, prepare `Implement Dynamic Business Listings` as the
next marketplace task. Do not start it automatically. It depends on a human-
approved specification for canonical listing records, permitted blind fields,
owner consent, staff publication approval, withdrawal, and search/filter rules.
Creating a private business or uploading records must never publish it.

Acceptance criteria for the implementation task should cover multiple approved
SYNTHETIC listings, visibility only after approval, update/unpublish behavior,
appropriate search/filter behavior, no confidential fields in responses or
logs, and regression coverage. Use the audit's actual findings to choose the
storage and retrieval design. Do not assume a marketplace already exists.

## Later: autonomous task intake and implementation
Only after the initial agent/test/review loop and review-only automation work:
- Define eligibility for auto-assigned issues, a task owner, and concurrency.
- Bound implementation/review repair attempts, run time and usage.
- Prevent duplicate tasks, competing branches and bot-trigger loops.
- Preserve human approval for merge, production release, and sensitive scope.
- Replace or deliberately retire overlapping desktop review schedules once a
  real GitHub-hosted schedule is verified. Do not call them the same system.

## Launch gate
Client launch needs verified live account flows and email, durable storage,
restore evidence, permissions, document handling, support details, and explicit
human release approval. Passing a code test suite alone is insufficient.
