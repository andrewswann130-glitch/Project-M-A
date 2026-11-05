# Tieout product vision

## Purpose
Tieout helps owners prepare business records before a buyer and lender ask
questions. The deliverables are a financial tie-out, supported earnings recast,
diligence issues and outstanding records, business description, and blind buyer
summary. It organizes and cross-checks records without providing financial
statement assurance or legal, tax, or investment advice.

This is a target specification, not a claim of current customer results or
production readiness. Use `DEVELOPMENT_ROADMAP.md` for the current sequence and
verify features in code. Canonical data homes remain in
`records-architecture.md`; this vision stores no new business records.

## People and access
- Visitors understand the service, inspect clearly SYNTHETIC examples, request
  a readiness check, and find client sign-in.
- Staff qualify inquiries, onboard owners, organize evidence, resolve financial
  differences and adjustments, send questions, and explicitly release reports.
- Owners use only their authorized workspace to provide records, answer
  questions, propose personal expenses, and read released reports.
- Buyer-facing public listings are a proposed expansion subject to the
  marketplace audit and an approved specification. A private workspace is
  never implicitly buyer-accessible.

## Public service site
Preserve the headline `Get your business records ready for a buyer.` and the
primary `Request a readiness check` action. Explain deliverables, process,
quoted engagement pricing, the model-derived sale percentage, and actual
disclosures. Keep examples synthetic and demo sign-in requirements explicit.
Use no invented logos, testimonials, certifications, counts, or outcomes.

## Client account and onboarding target
Complete the account lifecycle, reusing the existing users and invitations:
registration/pending access where approved, email verification, invitation
acceptance, account recovery/settings, appropriate MFA, revocable sessions,
staff approval, and agreement prerequisites. An email address or account does
not establish entitlement to a client's room. Account and authorization
changes require explicit scope approval and staged verification.

The owner should always know the next action. Onboarding progress comes from
canonical agreements, invitations, questionnaire, checklist and file state,
not a parallel manually maintained tracker. Do not invent agreement text or
mark an NDA signed from a generic checkbox.

## Financial preparation and delivery
Each financial figure traces to the existing pipeline and its source records.
Differences remain visible; unknown amounts are not zero. Supported adjustments
count only once. Staff resolve overlaps and unsupported proposals explicitly.
Valuation ranges and readiness remain labeled estimates with explanations.
Reports and buyer summaries derive from the same resolved records. Owners
see only explicitly released artifacts; internal notes remain private.

## Documents and communication
Reuse request lists, validation, redaction, document versions, replacements,
questions/threads, and release controls. Explain upload versus processing
state, accepted types, errors, and replacement reasons. Real transactional
email must distinguish queued, accepted, and delivery/failure evidence. Email
should link back to the portal without exposing confidential record contents.

## Production target
A real-client service requires durable accounts/database/documents, separate
demo and real configurations, protected backups and a demonstrated restore,
secure deployment settings, truthful support/data-handling information, and
tested access controls. Preparing configuration does not prove it is deployed.
Current checked-in Render configuration is a demo; do not accept real seller
records there. Do not buy infrastructure or change secrets without approval.

## Marketplace expansion: investigate before implementation
Issue #1 asks a cloud agent to establish actual listing storage, routes,
publication rules, and buyer search/filter behavior. If absent, report that
finding rather than pretending the demo landscaping room is a marketplace.

After a successful audit and human scope approval, specify multiple listings,
owner consent, staff approval, publish/unpublish lifecycle, permitted blind
fields, safe search/filter behavior, and canonical record ownership. Publish
only an approved projection of seller information; never a whole room or raw
source financials. Listings, consent, and publication must have an approved
schema before code is written. Native mobile apps, social login, payment
processing, and unrelated marketplace features are outside the initial scope.

## Development operating model
GitHub issues define tasks; agents work on branches and propose PRs. Automated
tests and independent AI checks inform a human decision. Humans approve merge
and production deployment. The first recurring cloud review only creates
evidence-backed issues; automatic issue-to-implementation routing comes later,
after demonstrated reliability and a configured usage allowance.

## Existing components to preserve
Current code includes supporting-evidence and overlap checks in
`tools/intake/adjust.py`, the isolated public synthetic report in
`tools/intake/sample.py`, a staff inquiry queue/onboarding handoff in
`tools/intake/prospects.py`, and accounts, email, MFA, a staff hub and guided
onboarding (`docs/DEVELOPMENT_ROADMAP.md` lists the files). CI installs the
browser and requires it for the suite. A separate real-client configuration and
backup/restore tooling are prepared; `docs/runbook-real-client.md` explicitly
says they are not deployed.
Verify their actual test results and behavior before claiming completion or
opening duplicate implementation tasks.

## Known documentation conflicts
The historical README introduction describes a flat-fee-only offer, whereas
the current model and landing page include a sale percentage. Current retention
rules explain owner-original storage, but historical README wording still says
originals are never stored. The synthetic-artifact rule still needs alignment
with the deliberately labeled public exhibit. Resolve stale wording
deliberately; do not silently change fees, delete originals, or remove the
public SYNTHETIC exhibit.

## Repository sources (retrieved 2026-11-04)
| source_file | retrieved_at | verbatim excerpt | use |
|---|---|---|---|
| `finance/build_model.py` | 2026-11-04 | `2% of the sale price, through a licensed partner` | preserve the existing pricing decision |
| `tools/intake/web.py` | 2026-11-04 | `@app.route("/invite/<token>", methods=["GET", "POST"])` | invitation flow exists |
| `tools/intake/notify.py` | 2026-11-05 | `Web requests only ever enqueue.` | email queue exists; no real provider is configured |
| `render.yaml` | 2026-11-04 | `value: /tmp/tieout` | configured demo storage is temporary |
| `tools/intake/adjust.py` | 2026-11-04 | `Typed words never count.` | supporting-evidence checks exist in code |
| `tools/intake/sample.py` | 2026-11-04 | `It never reads the application's database` | public sample is isolated |
| `tools/intake/prospects.py` | 2026-11-04 | `Onboarding progress is never stored here` | milestones are derived |
| `.github/workflows/python-package.yml` | 2026-11-04 | `TIEOUT_REQUIRE_BROWSER: "1"` | CI requires browser verification |
| `docs/runbook-real-client.md` | 2026-11-05 | `Status: prepared, not deployed.` | real-client launch remains unverified |
| `docs/client-ready-handoff.md` | 2026-11-05 | `Status: not client-ready.` | what is verified and what remains |

These are implementation observations, not customer or market evidence.
