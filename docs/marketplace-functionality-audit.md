# Business marketplace functionality audit

**Scope:** Issue #1, source inspection only. No application, schema, infrastructure, or production data was changed or accessed. The SYNTHETIC Hollins Creek practice company is not seller inventory.

## Finding

There is **no public business marketplace** in the inspected application. There is no listing/publication schema, buyer-facing listing route or template, or buyer search service. The public website describes Tieout's services and serves a public Exhibit A plus a SYNTHETIC practice report. Private data rooms and their buyer-summary documents are not marketplace listings.

Creating a normally named room does not publish it. The room-creation route is staff-only, inserts a `clients` row, logs creation, and seeds its checklist (`tools/intake/web.py:240-257`, `tools/intake/store.py:208-218`). The public demo additionally rejects names without `SYNTHETIC` (`tools/intake/web.py:245-255`). However, a name-collision exception exists for Exhibit A, described below; this is not a general listing mechanism.

## What exists

| Area | Verified implementation |
|---|---|
| Public pages | `/` renders the service landing page; `/sample-report` and `/sample-report.docx` serve the separate public report (`tools/intake/web.py:808-831`). That sample is built in a temporary database from the practice company, not the application database, and accepts no room identifier (`tools/intake/sample.py:1-5,32-38,78-84`). The landing page's Exhibit A is different: it reads the app database and selects a room by the exact demo name (`tools/intake/web.py:787-806`; `tools/intake/exhibit.py:44-51`). Its normal seeded source and displayed name are SYNTHETIC (`tools/intake/demo.py:16-18,29-44`; `tools/intake/templates/landing.html:31-35`). |
| Business rooms | SQLite `clients` holds room identity and `profiles` holds owner-stated industry, founding year, description, sale reason, included items, and region (`tools/intake/store.py:40-46,80-90`). `store.clients()` supplies the staff room index (`tools/intake/store.py:221-226`); `/demo` is staff-only (`tools/intake/web.py:235-238`). Its “Filter rooms” control filters room names in that staff page only (`tools/intake/templates/home.html:20-47`). |
| Documents and derived figures | `documents` is keyed to `client_id` and stores metadata plus redacted text (`tools/intake/store.py:48-68,247-251`). Analysis recalculates financial figures from source documents and adjustments rather than storing them (`tools/intake/store.py:14-15`; `docs/records-architecture.md:9-18`). Owner-uploaded original bytes and metadata are kept separately behind portal access, as described in the records architecture (`docs/records-architecture.md:38-42,61-66`). |
| Staff search | `/demo/c/<room>/search?q=...` searches document names and redacted text for one room; the route requires staff access and logs the query (`tools/intake/web.py:382-403`). It is not a cross-room or buyer search. |
| Buyer summary | `/demo/c/<room>/summary` and its DOCX export are staff-only (`tools/intake/web.py:593-625`). The generated summary is a confidential, derived document that can include revenue/SDE, customer concentration, operations, sale reason, and optional price guidance (`tools/intake/briefing.py:35-40,65-76,91-124`). Its blind-name check is a name-matching heuristic (`tools/intake/briefing.py:141-163`), not approval to publish. |
| Release | Staff explicitly creates and can withdraw a report release. Buyer summaries are generated and saved in the room's release flow; the notification and message say they are released **to the owner** (`tools/intake/staff_portal.py:227-271`). The release records contain a room, type, file path, staff identity, and release/withdrawal timestamps (`tools/intake/portal_db.py:119-130`). Owners can download only active releases for their own room (`tools/tests/test_portal.py:264-285`). This is not owner authorization to publish to buyers. |
| Inquiries | The public readiness form collects a prospect's role and a revenue band, stored in the separate inquiries store, not as marketplace inventory (`tools/intake/inquiries.py:21-45,78-101`). `/pipeline` and its detail routes are staff/admin-only and provide inquiry qualification/follow-up, not buyer-facing search (`tools/intake/prospects.py:97-132`). |

### Automatic public appearance: exact-name exception

Ordinary new rooms do not appear in public listings because no such listing route exists. There is, however, a conditional path into the public landing page: `exhibit.build()` selects the first room with `name == demo.ROOM_NAME` and documents (`tools/intake/exhibit.py:44-51`), while `store.clients()` orders rooms newest-first (`tools/intake/store.py:221-226`). The selection does not verify `is_synthetic`; the schema permits duplicate names (`tools/intake/store.py:40-46`), and the staff-only creation route does not reject duplicates (`tools/intake/web.py:240-257`). Standard room creation infers the synthetic flag from the name text (`tools/intake/store.py:208-216`), so an exact-name duplicate would be marked synthetic even though the selection does not validate its source. If that duplicate acquires documents, it could replace the public Exhibit A figures. The public demo upload flag is off by default, which limits the ordinary hosted path (`tools/intake/config.py:6-11`), but does not make the name-based source selection a reliable boundary. This is a source-level conditional risk, **not evidence that it has happened in production**. The report/sample route remains isolated separately.

The existing exhibit tests exercise its cache and seeded synthetic output (`tools/tests/test_intake.py:958-994`); no test was found for duplicate-name or non-synthetic room selection. The public demo's `DEMO_ALLOW_UPLOADS` is off by default, but can be enabled for synthetic rooms (`tools/intake/config.py:6-11`); this does not remove the need for a server-side synthetic-source check.

### Search and filters

- **Industry:** captured as a room profile field and used by valuation/summary generation, but there is no buyer-facing industry filter (`tools/intake/store.py:80-90,299-315`; `tools/intake/briefing.py:35-40`).
- **Location:** `region` is captured in a profile and can appear in the generated summary; there is no buyer-facing location filter (`tools/intake/templates/about.html:13-22`).
- **Revenue:** there is no marketplace revenue search or filter. Inquiry revenue bands qualify incoming prospects (`tools/intake/inquiries.py:21-23`); financial values for a room are calculated from its source records.
- **Other criteria:** the staff room index filters names only, and the per-room document search searches only that room. No buyer directory, cross-business search, listing detail page, or listing filters were found.

## Privacy and consent boundary

A private source record is not a blind listing. The room contains owner-provided documents, derived financial analysis, adjustments, diligence issues, and private operational context; access is controlled through staff and owner routes. A buyer summary is a curated derivative, but it can still disclose commercially sensitive financial and operational facts even after names are removed. A public listing would need its own explicitly approved field projection, consent record, publication decision, and withdrawal lifecycle. None is represented in the current room/profile/release schema.

The public landing page says an owner approves the buyer summary and decides who sees it (`tools/intake/templates/landing.html:91-99,127-132`), but inspected implementation only records staff release to the owner; it has no buyer distribution or owner publication-consent step. The isolated public sample is the exception to public content and is deliberately synthetic; tests assert it cannot read room contents (`tools/tests/test_sample_report.py:64-81`).

## Limitations and risks

1. **No listing lifecycle or source of truth:** no listing entity, status, consent, publication approval, or public withdrawal record exists. Do not repurpose `clients`, `profiles`, or `releases` as listings.
2. **No buyer discovery:** search is scoped to staff room operations. Existing profile fields and inquiry revenue bands do not constitute listing filters.
3. **Blindness is not confidentiality approval:** the summary check detects certain names but does not prove that the entire summary is safe to disclose. Summary contents include potentially identifying or sensitive details; it is currently a confidential staff artifact.
4. **No buyer delivery boundary:** owner releases expose exact files to the authorized owner only. There is no buyer identity, NDA/access grant, or public/unlisted delivery workflow.
5. **Architecture boundary:** room financial figures must remain derived from canonical source records and supported adjustments. A listing should be a separately governed projection, not copied/re-keyed financial data.
6. **Public exhibit source selection:** the exact-name lookup above is weaker than an immutable synthetic-only source invariant and lacks a collision/non-synthetic regression test.
7. **Deployment limitation:** current handoff describes the public deployment as demo-only and not client-ready (`docs/client-ready-handoff.md:1-17`). This audit makes no claim about a new live marketplace or access to live seller records.

## Dependencies for follow-up work

No marketplace-specific service or package was identified in the inspected source. Any implementation depends first on human approval of the listing field policy, owner-consent and staff-publication lifecycle, and a buyer-access model; current access is for staff and each room's owner, not buyers. Search/filter work also depends on approved definitions for industry, revenue derivation/bands, and location precision. The roadmap explicitly gates implementation on an approved specification (`docs/DEVELOPMENT_ROADMAP.md:80-91`).

## Tests and execution

Tests were **not run**, as requested for this source-inspection capability test; no dependencies were installed. Existing test source provides relevant coverage, but its results were not verified in this task:

- `tools/tests/test_sample_report.py:27-61` checks synthetic labels and derived sample content; `tools/tests/test_sample_report.py:64-81` checks isolation from room data.
- `tools/tests/test_intake.py:444-468` checks buyer-summary name screening and content exclusions; `tools/tests/test_intake.py:471-502` checks staff summary export.
- `tools/tests/test_portal.py:264-285` checks explicit owner release/unrelease and room isolation.
- `tools/tests/test_portal.py:695-741` exercises derived customer concentration and summary generation.

The GitHub Actions run visible for PR #7 at inspection time was `action_required` and listed zero jobs; it supplies no test result. The latest client-readiness handoff records an earlier run 24 as 328 passed, 0 failed, 4 skipped, but that is not a result for this branch (`docs/client-ready-handoff.md:6-17`).

## Prioritized follow-up recommendations

Do not begin marketplace implementation until humans assess this audit and approve a scoped specification.

### P0 — Specify approved blind listing and governance

Define allowed fields and exclusions, owner consent wording/state, staff approval, changes/re-review, publication/unpublication, buyer access, retention, and audit events. Explicitly decide whether prices, revenue bands, location granularity, customer concentration, and sale reasons may appear. Keep source records and model-derived figures canonical.

**Difficulty: ESTIMATE — Medium.**

**Acceptance criteria**

- Approved spec distinguishes private rooms, owner-delivered reports, and public/unlisted buyer listings.
- Each permitted field has a documented source and disclosure rule; sensitive fields are excluded by default.
- Consent and staff approval are independent, auditable prerequisites; edits invalidate approval as specified; withdrawal removes public visibility.
- No production listing data or real seller documents are needed to define or test the spec.

### P0 — Bind the public exhibit to its synthetic source

Remove the name-only selection as the public content boundary. Require an explicit invariant that the landing exhibit source is the intended SYNTHETIC practice record, and fail closed (no exhibit) if that invariant is absent or ambiguous.

**Difficulty: ESTIMATE — Small to Medium.**

**Acceptance criteria**

- An arbitrary room never affects the public landing page, regardless of its name or document count.
- A non-synthetic room with the exact demo name is never used for Exhibit A.
- Duplicate demo-name rooms fail closed or resolve only to an explicit, stable synthetic source.
- Regression tests prove public Exhibit A remains SYNTHETIC and derived from the intended practice room.

### P1 — Implement a separate listing/publication projection (only after approval)

Use an approved listing record/projection rather than exposing room records or turning `clients` into public inventory. Derive repeated financial figures from canonical records; do not re-key them.

**Difficulty: ESTIMATE — Large.**

**Acceptance criteria**

- A new listing is private/unpublished by default and cannot become public through room creation, uploads, or profile edits.
- Only the exact approved projection is served; private source documents, original files, internal notes, unreleased reports, and unapproved fields never appear in responses or logs.
- Server-side authorization enforces owner consent, staff approval, and publication state on every read and update.
- Withdrawn/unapproved listings are not visible publicly; changes and approval history are auditable.
- Synthetic-only regression tests cover default denial, cross-room isolation, consent/approval, edits, withdrawal, and response-field allowlisting.

### P2 — Add buyer discovery and filtering (only after projection policy)

Implement buyer search against approved listing fields, not private room data. Specify exact industry taxonomy, revenue bands/derivation, location granularity, sorting, pagination, and treatment of unknown values first.

**Difficulty: ESTIMATE — Medium to Large.**

**Acceptance criteria**

- Search/filter works only on explicitly approved published synthetic listings in tests.
- Industry, revenue, and location criteria use the approved definitions and do not infer missing data as zero.
- Results and detail responses contain only approved fields; unpublished/withdrawn records never match.
- Tests cover combined filters, empty/unknown values, pagination, and access denial to room/source endpoints.
