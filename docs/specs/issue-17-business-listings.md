# Issue #17 design: database-backed business listings

Status: **PROPOSAL. Phase 1 design gate. Nothing here is implemented.**
Related to issue #17. This document does not implement or close it.

No application code, tests, settings, workflows, databases or
`SCHEMA_VERSION` change in this PR. Implementation needs explicit human
approval of the schema in this document (`docs/PRODUCT_VISION.md` lines 69-80;
`docs/DEVELOPMENT_ROADMAP.md` lines 80-91). Approval to merge this document is
not approval to implement it.

All example data below is **SYNTHETIC**. No customer, seller, evidence or legal
consent is invented. Where a decision is needed from a human it is listed in
section 12.

**Revision 2 (design-only).** This revises the PR #18 design after the human
review of 2026-11-09 (comment on PR #18, issue #19). It is submitted as a new
design-only PR because the PR #18 branch could not be updated from this
session. It references PR #18 and issue #17. The five requested decisions are
incorporated as follows; section 15 summarizes the changes and the remaining
blockers.

| # | Decision | Where |
|---|---|---|
| 1 | Synthetic listings may be self-approved; real listings need independent staff | 3 (`listings`, staff approvals), 4, 5, 11 |
| 2 | Revenue and SDE disclosed as exact, range or hidden; seller approves the exact public representation | 3 (`listing_revisions`, seller approvals), 6, 8, 11 |
| 3 | Explicitly synthetic consent wording; not legally sufficient for real sellers | 3 (`listing_consent_statements`), 5, 12 |
| 4 | Material change to underlying financial evidence triggers review and removes unsupported claims | 3 (`listing_source_flags`), 4, 6, 11 |
| 5 | Approval immutability vs. revocation metadata; no unbounded writes from rejected public requests | 3, 8, 11 |

Where Revision 2 conflicts with the original PR #18 text, Revision 2 governs.

**Revision 3 (design-only; issue #23).** This resolves the findings of the
independent Codex review of Revision 2 (issue #21, PR #22): one high, three
medium and one low. It edits this existing document; it does not restart the
design. Revision 3 governs where it conflicts with Revision 2.

| Codex finding | Severity | Resolution | Where |
|---|---|---|---|
| Synthetic self-approval trusted a room-name marker | High | Name-based classification is no authorization input. Explicit, append-only staff certification with fresh auth and audit log | 3 (`synthetic_certifications`), 4, 5, 11, 12.12 |
| Evidence drift windows (no hook, no periodic recheck) | Medium | Mandatory source-change detection, periodic recheck with a maximum age, automatic removal when claims are unsupported or the deadline expires | 4, 11, 12.5 |
| Public abuse control left open | Medium | Mandatory non-persistent rate limiting with burst protection | 8, 11, 12.13 |
| Real-listing readiness implied | Medium | Synthetic-only implementation gate; real listings prohibited until a separate human approval | 0, 11, 12.10 |
| One open flag per metric collapsed reasons | Low | One open flag row per distinct reason; structured diagnostic fields | 3 (`listing_source_flags`), 11 |

## 0. Implementation gate: SYNTHETIC ONLY

"Ready for implementation" in this document means **synthetic-only pilot**
readiness after human approval. It never means readiness for Issue #17 as a
whole.

1. The implementation may create only SYNTHETIC listings. The data layer, the
   routes and `listings` creation must reject a real (`is_synthetic = 0`)
   listing. The implementation PR must not contain a code path, flag, config
   switch or environment variable that enables real listings.
2. No real business, seller, customer or financial record may be linked,
   copied, imported or published by the implementation, including in tests,
   fixtures and demos.
3. Real listings require a **separate, later** scoped issue and PR, approved
   by a human, that must first close: real seller consent wording and who may
   give it (12.1), real-listing policy (12.10), the NDA relationship (12.2),
   the operational requirements for real data (backups, retention 12.8,
   staffing for independent review, incident handling) and a security review
   of that work. Approval of this design, or of the synthetic pilot, is not
   that approval.
4. Until then no `real` row exists in `listing_consent_statements`, so a real
   seller approval cannot be stored (section 3).

## 1. Verified starting point (main `a8255f0`)

There is no listing, consent or publication storage today.

| Fact | Where |
|---|---|
| Schema version is 6; `connect()` refuses a newer database, runs `executescript(SCHEMA)`, then `portal_db.migrate`, then writes `meta('schema_version')` | `tools/intake/store.py:30`, `store.py:179-198` |
| Migrations are additive: `CREATE TABLE IF NOT EXISTS` plus an `ADDED_COLUMNS` `ALTER TABLE ADD COLUMN` map | `tools/intake/portal_db.py:217-229`, `portal_db.py:305-318` |
| `users.role` is `staff`, `owner` or `pending`; an owner is bound to exactly one `client_id` | `portal_db.py:20-46` |
| Routes are default-deny through `@access(...)`; `enforce()` rejects undeclared routes; every POST needs CSRF | `tools/intake/auth.py:63-76`, `221-257`, `279-286` |
| `fresh_required` exists for sensitive changes | `auth.py:197-211` |
| A test walks every route to prove declaration and default-deny | `tools/tests/test_portal.py:122-209` |
| `clients.is_synthetic` is inferred from the room name; `profiles` holds industry, founded, description, reason, included, region | `store.py:80-90`, `store.py:298` |
| `engagements` records NDA and engagement-letter dates typed by staff. It is not seller publication consent | `store.py:123-131`, `store.py:415-429` |
| `releases` send a staff-reviewed report to the owner only. They are not publication | `portal_db.py:119-130`, `tools/intake/staff_portal.py:227-285` |
| The public exhibit picks the first room whose name equals `demo.ROOM_NAME` and has documents, newest first. It does not check `is_synthetic` | `tools/intake/exhibit.py:44-51`, `store.py:221-226`, `tools/intake/demo.py:18` |
| Revenue, SDE and tie-outs are derived, never stored | `tools/intake/analysis.py:13-60`, `docs/records-architecture.md` |
| An add-back counts only if accepted, has an amount, a supporting document in the room, and a basis | `tools/intake/adjust.py:140-177` |
| `sde_by_year` sums `a["amount"] or 0`, so it coerces unknown to zero internally | `adjust.py:217-218` |
| The buyer summary shows SDE for a year only after add-backs are reviewed, else "Not final" | `tools/intake/briefing.py:66-76` |
| `blind_check` is a name-leak heuristic, not approval | `briefing.py:141-163` |
| Each extracted number keeps a receipt (document id, name, source line) | `tools/intake/figures.py:15-27` |
| `access_log` writer | `store.py:201-205` |

### Dependencies that are NOT merged

These are open PRs. They are dependencies and not shipped behavior. This
design neither duplicates nor assumes them.

- PR #7: `docs/marketplace-functionality-audit.md`. Source of the P0/P1/P2
  requirements used here. Warns not to repurpose `clients`, `profiles` or
  `releases` as listings.
- PR #10: exhibit built only from the checked-in sample. Resolves the
  exact-name exhibit risk. A listing must never be sourced the way the
  exhibit is today.
- PR #11: `pct=None` for zero revenue and bank multi-month exclusion.
  Supports "unknown is not zero".
- PR #9 and PR #14: encrypted off-site backups and a test fixture fix.
  Whole-database backups would cover the new tables. Real-provider restore
  is unverified.
- PR #12: docs edits to `records-architecture.md` and the roadmap gate.
  This PR avoids editing those files to prevent conflicts. The
  `records-architecture.md` row for the new tables is deferred to the
  implementation PR.
- PR #13, #15: template ingestion and client UI. Unrelated except for
  later UI work.

## 2. Principles

1. A listing is a **separate record**. A private room, owner file, profile,
   release, report or buyer summary never becomes a listing by creation,
   upload, edit or release.
2. A listing stores its **own approved snapshot**. Public reads never join
   into `clients`, `documents`, `owner_files`, `profiles`, `messages` or
   `adjustments`.
3. **Two approvals** (seller and staff) on the **exact revision**. Either can
   be missing; both are required to publish. For a **real** listing the staff
   approver must be a different person from the revision author. For a
   **SYNTHETIC** listing the same staff member may author and approve
   (section 5). The seller approval is never waived or made by staff.
4. **Append, don't overwrite**: revisions, approvals and events are
   immutable rows. Changes add rows. The single exception is the write-once
   revocation annotation on an approval row, defined in section 3.
5. **Unknown is not zero.** NULL means unknown. No `COALESCE(x,0)`.
6. **Default private.** The only way to a public response is the projection
   in section 8.
7. **Fail closed on evidence.** A published claim that is no longer
   supportable by its underlying financial evidence leaves public visibility
   until it is re-reviewed and re-approved (section 4).
8. **Public reads are read-only.** A rejected or unknown public request writes
   nothing to the database (section 8).

## 3. Proposed tables (schema v7, additive)

Added by `portal_db.PORTAL_SCHEMA` style `CREATE TABLE IF NOT EXISTS`.
No existing table is altered, so no rebuild is needed. Names are proposals.

### `listings` (one row per listing; owner of identity and state)

| Column | Type / constraint |
|---|---|
| `id` | INTEGER PRIMARY KEY |
| `public_id` | TEXT NOT NULL UNIQUE. Random token (not derived from `client_id`, `uid` or any sequential id). The only identifier a public URL uses |
| `client_id` | INTEGER NOT NULL REFERENCES clients(id). **Private link**, never serialized publicly. A client may have several listings over time |
| `status` | TEXT NOT NULL DEFAULT 'draft' CHECK in (`draft`,`awaiting_seller`,`awaiting_staff`,`approved`,`published`,`review_required`,`withdrawn`) |
| `current_revision` | INTEGER NULL (revision number being worked on) |
| `published_revision` | INTEGER NULL (revision visible publicly; NULL unless `published`) |
| `is_synthetic` | INTEGER NOT NULL DEFAULT 0 CHECK in (0,1). Set at creation, **immutable** (a trigger rejects any UPDATE of this column), and copied to every revision. It selects the approval rules in section 5 (self-approval, consent statement kind). **Revision 3:** the value `1` is accepted only together with a valid `synthetic_certification_id` (below). Neither the room name nor `clients.is_synthetic` is read, trusted or used as an input to this decision (`clients.is_synthetic` is inferred from the room name, `store.py:208-214`, and is spoofable). Value `0` (real) is rejected entirely while the section 0 gate is in force |
| `synthetic_certification_id` | INTEGER NULL REFERENCES synthetic_certifications(id). NOT NULL if and only if `is_synthetic = 1` (`CHECK ((is_synthetic = 1) = (synthetic_certification_id IS NOT NULL))`). Immutable |
| `last_rechecked_at` | TEXT NULL. Time of the last successful evidence recheck of the published revision (section 4). Written only by the staff-side recheck, in the same transaction that writes the recheck event |
| `recheck_due_at` | TEXT NULL. Set at publish to `published_at + max recheck age` and advanced by each successful recheck. NOT NULL while `status = 'published'` (`CHECK (status <> 'published' OR recheck_due_at IS NOT NULL)`). The read predicate refuses to serve a listing past it (section 4) |
| `created_by` | INTEGER NOT NULL REFERENCES users(id) (staff) |
| `created_at`, `updated_at` | TEXT NOT NULL |
| `withdrawn_at`, `withdrawn_by`, `withdrawn_reason` | nullable |

Constraints: `CHECK ((status='published') = (published_revision IS NOT NULL))`.
Index on `(status)` and `(client_id)`. A listing in `review_required` has
`published_revision` NULL, so it is not publicly visible (section 4).

### `synthetic_certifications` (append-only; owner of "this room is synthetic")

Replaces name-based classification as the authorization input for the
synthetic path (Codex finding, high). A listing is synthetic only because an
authorized human explicitly certified the linked room, and that act is
recorded, authenticated and auditable.

| Column | Type / constraint |
|---|---|
| `id` | INTEGER PRIMARY KEY |
| `client_id` | INTEGER NOT NULL REFERENCES clients(id) |
| `basis` | TEXT NOT NULL CHECK in (`checked_in_fixture`,`staff_attested`). `checked_in_fixture`: the room was built from a synthetic fixture checked into the repository, and `basis_ref` names it. `staff_attested`: a staff member states the room holds only invented data |
| `basis_ref` | TEXT NOT NULL. Fixture path and its digest, or the attestation text. Non-empty (`length(trim(x)) > 0`). Contains no customer data |
| `certified_by` | INTEGER NOT NULL REFERENCES users(id). Must be an active `staff` user |
| `fresh_auth_at` | TEXT NOT NULL. The time of the fresh authentication the route enforced (`@fresh_required`, `auth.py:197-211`). Recorded so the audit shows it |
| `created_at` | TEXT NOT NULL |
| `revoked_at`, `revoked_by`, `revoke_reason` | Write-once annotation with the same one-way trigger as approval revocation. Reasons: `no_longer_synthetic`, `certified_in_error`, `certifier_deactivated`, `policy_change` |

Rules:

- **Who and how.** Only `@access("staff")` routes with `@fresh_required` may
  certify or revoke; MFA rules that already apply to staff continue to apply
  (no authentication change is proposed). An owner, a `pending` user, an
  anonymous request, admin-only access and a staff "View as client" session
  can never certify. Staff only; no seller action creates or implies a
  certification.
- **Audit.** Certify and revoke each write a `listing_events` row in the same
  transaction (actions `synthetic_certify`, `synthetic_revoke`; ids only), and
  an `access_log` row through the existing writer (`store.py:201-205`).
- **Immutable and not inferable.** Rows are never UPDATEd (except the
  write-once `revoked_*`) or DELETEd. Renaming a room, creating a room with
  "synthetic" in its name, or editing a profile never creates, extends or
  removes a certification. A new room has none.
- **Binding.** A certification names one `client_id`. A listing may reference
  it only when `listings.client_id` equals that `client_id`, and the
  certifier must still be an active staff user at the time of use (the read
  predicate re-checks). Revoking a certification takes every listing that
  depends on it out of public view and blocks self-approval on its
  unpublished revisions (section 4).
- **What it unlocks, and what it does not.** It permits the same staff member
  to author and approve a revision of a synthetic listing (`self_approval`),
  and nothing else. It never waives the seller approval, provenance, the
  consent statement kind, the evidence-drift rules or the section 0 gate. It
  does **not** relax real-listing approval: independent staff approval for
  real listings is unchanged (and real listings are currently prohibited).
- **Independence of the certifier.** Whether the certifier must differ from
  the first listing author (to stop one account from certifying then
  self-approving) is open decision 12.12. Default for the synthetic pilot: a
  certification records its certifier, a `listing_events` row, and fresh auth;
  nothing more is claimed.
- `staff_attested` provides accountability, not proof that data is invented.
  This design does not claim it can detect real data placed in a certified
  room. That residual risk is why a synthetic listing still goes through the
  seller approval, the blind check and the section 0 prohibition on linking
  any real record.

### `listing_revisions` (immutable content; owner of the public text)

| Column | Type / constraint |
|---|---|
| `id` | INTEGER PRIMARY KEY |
| `listing_id` | INTEGER NOT NULL REFERENCES listings(id) |
| `revision` | INTEGER NOT NULL; `UNIQUE (listing_id, revision)` |
| `title` | TEXT NOT NULL (blind; no company name) |
| `industry` | TEXT NOT NULL (value from `valuation.BENCHMARKS` keys) |
| `region` | TEXT NULL (state or broad region only; see 12) |
| `summary` | TEXT NOT NULL (staff/seller-written, blind) |
| `year_founded` | INTEGER NULL |
| `employee_band` | TEXT NULL |
| `revenue_disclosure` | TEXT NOT NULL DEFAULT 'hidden' CHECK in (`exact`,`range`,`hidden`). How revenue appears publicly. Chosen by staff, approved by the seller (below). Default is `hidden` |
| `revenue_amount` | REAL NULL (NULL = unknown). The supported figure copied from the derivation. **Internal unless `revenue_disclosure = 'exact'`**; in `range` or `hidden` mode it is never output |
| `revenue_range_low`, `revenue_range_high` | REAL NULL. Public bounds, used only when `revenue_disclosure = 'range'` |
| `revenue_year` | INTEGER NULL |
| `revenue_basis` | TEXT NULL CHECK in (`actual`,`ESTIMATE`) |
| `revenue_display` | TEXT NOT NULL. The exact public wording of the metric line, produced once by one shared function at draft time (for example `Revenue FY2025: $900,000 to $1,100,000 (actual)` or `Revenue: Not disclosed`). Stored so the seller approves, and the public serves, the same text |
| `sde_disclosure`, `sde_amount`, `sde_range_low`, `sde_range_high`, `sde_year`, `sde_basis`, `sde_display` | Same as revenue, for SDE |
| `revenue_source_doc_id`, `sde_source_doc_id` | INTEGER NULL REFERENCES documents(id). Internal only (never public). Supporting document for that metric |
| `revenue_source_ref`, `sde_source_ref` | TEXT NULL. Internal only. Receipt (document name and source line from `figures.Figure`, `figures.py:15-27`) and retrieval date |
| `revenue_verbatim`, `sde_verbatim` | TEXT NULL. Internal only. Verbatim supporting excerpt |
| `revenue_derivation`, `sde_derivation` | TEXT NULL. Internal only. Required written derivation for an `ESTIMATE` |
| `revenue_source_fingerprint`, `sde_source_fingerprint` | TEXT NULL. Internal only. Digest, taken at snapshot time, of the underlying evidence for that metric (see `listing_source_flags` and section 4). NOT NULL whenever the amount is NOT NULL |
| `is_synthetic` | INTEGER NOT NULL CHECK in (0,1) |
| `content_hash` | TEXT NOT NULL. SHA-256 over the canonical serialization of every public field, the disclosure mode, range bounds and `*_display` text of both metrics, and the hash algorithm version. Because the display text is covered, a seller approval of the hash is an approval of the exact public representation |
| `created_by` | INTEGER NOT NULL REFERENCES users(id) |
| `created_at` | TEXT NOT NULL |

Constraints: each amount and its basis are paired:
`CHECK ((revenue_amount IS NULL) = (revenue_basis IS NULL))`, same for SDE.
A revenue amount of `0` is a real zero and is only valid with an explicit
basis; it can never be produced by a missing value.

Disclosure predicates (revenue shown; SDE identical). Each is a table `CHECK`:
- `exact` requires `revenue_amount` NOT NULL and both range bounds NULL.
- `range` requires `revenue_amount`, `revenue_range_low` and
  `revenue_range_high` NOT NULL, `low < high` and
  `low <= revenue_amount <= high`. The range must contain the supported
  figure, so a range cannot be used to state a value the evidence does not
  support. Maximum width and rounding are an open decision (12.3).
- `hidden` requires both range bounds NULL. `revenue_amount` may be set (kept
  internally for drift checks) or NULL. Publicly both cases render the same
  words, "Not disclosed", so the public output does not reveal whether the
  figure is known.
- `revenue_amount IS NULL` forces `hidden` (nothing to disclose).
- Disclosure never relaxes provenance. Support, basis and derivation rules
  below apply whenever `revenue_amount` is NOT NULL, whatever the mode.
  Ranges inherit the basis of the underlying figure and render it
  (`actual` or `ESTIMATE`).
- Changing the mode, a bound or the display text is a new revision, which
  voids both approvals (section 4).

Per-metric provenance predicates (revenue shown; SDE is identical with its
own columns). Every one is a table `CHECK`, so it holds regardless of
application code:
- `revenue_amount IS NULL` implies `revenue_basis`, `revenue_year`,
  `revenue_source_doc_id`, `revenue_source_ref`, `revenue_verbatim` and
  `revenue_derivation` are all NULL (unknown carries no claimed support).
- `revenue_basis = 'actual'` requires `revenue_year`, `revenue_source_doc_id`,
  `revenue_source_ref` and `revenue_verbatim` NOT NULL and non-empty
  (`length(trim(x)) > 0`).
- `revenue_basis = 'ESTIMATE'` requires `revenue_derivation` NOT NULL and
  non-empty; it may not claim `actual` support.
- `is_synthetic = 1` is a label; it does not waive provenance.

Application and trigger checks (a CHECK cannot read other tables): on insert,
a `BEFORE INSERT` trigger verifies the `*_source_doc_id` document belongs to
the listing's own `client_id`, and the data layer verifies the verbatim
excerpt appears in that document's extracted text and that the amount equals
the derived figure. Provenance is per metric: revenue support never
satisfies SDE. Provenance columns are immutable with the rest of the row.
Revisions are never
UPDATEd or DELETEd; an implementation adds `BEFORE UPDATE`/`BEFORE DELETE`
triggers raising an error.

### `listing_consent_statements` (consent wording; owner of wording)

| Column | Type / constraint |
|---|---|
| `version` | TEXT PRIMARY KEY (for example `synthetic-test-v1`) |
| `kind` | TEXT NOT NULL CHECK in (`synthetic_test`,`real`) |
| `body` | TEXT NOT NULL. The exact text shown to the approver |
| `created_at` | TEXT NOT NULL |

Rows are immutable (no UPDATE or DELETE). Exactly one row is proposed for
Phase 1, of kind `synthetic_test`. **No `real` row exists, and none is
written here.** Real consent text needs a human decision and probably counsel
review (12.1). Until a `real` row exists, a real listing cannot receive a
seller approval, so it cannot be published.

Proposed text for `synthetic-test-v1` (a test fixture, not a legal document):

> SYNTHETIC TEST CONSENT. NOT LEGALLY SUFFICIENT. This approves a SYNTHETIC
> listing in a development test of the approval workflow. The business,
> people and figures are invented. I understand this text does not authorize
> publication of any real business or real data, and it is not an agreement.

The approval screen must display the statement `kind`, the statement text,
and the exact `*_display` lines for revenue and SDE (the "disclosure
snapshot" below), before the approve control is enabled.

### `listing_seller_approvals` (seller consent; owner of consent)

| Column | Type / constraint |
|---|---|
| `id` | INTEGER PRIMARY KEY |
| `listing_id`, `revision` | NOT NULL; FK to `listing_revisions(listing_id, revision)` |
| `content_hash` | TEXT NOT NULL. Must equal the revision's hash at insert time |
| `user_id` | INTEGER NOT NULL REFERENCES users(id). Must be an `owner` whose `client_id` equals the listing's `client_id` (enforced in the data layer, tested) |
| `statement_version` | TEXT NOT NULL REFERENCES listing_consent_statements(version). Its `kind` must be `synthetic_test` when `listings.is_synthetic = 1` and `real` otherwise. A `synthetic_test` statement can never satisfy a real listing |
| `disclosure_snapshot` | TEXT NOT NULL. Verbatim copy of the revision's `revenue_display` and `sde_display` (and mode names) shown to the seller. The data layer rejects an insert where it differs from the revision's stored text |
| `decision` | TEXT NOT NULL CHECK in (`approve`,`decline`) |
| `created_at` | TEXT NOT NULL |
| `revoked_at`, `revoked_by`, `revoke_reason` | Revocation annotation (see "Approval immutability and revocation"). NULL until revoked |

### `listing_staff_approvals` (staff review; owner of staff approval)

Same shape as seller approvals (without `statement_version` or
`disclosure_snapshot`), with `user_id` a `staff` user,
`checklist_json` (what was checked: blind check clean, figures match
provenance, disclosure mode matches the seller's request, SYNTHETIC mark, no
confidential field), and a `self_approval` column, INTEGER NOT NULL CHECK in
(0,1), that records whether the approver authored the exact approved revision
(`listing_revisions.created_by` for `(listing_id, revision)`; the listing
creator is not the test). Rules, enforced by a `BEFORE INSERT` trigger (see
"Integrity hardening"):

- `listings.is_synthetic = 0` (real): `user_id` must differ from the revision
  author, and `self_approval` must be 0. Independent staff review is required.
  Example: A creates the listing, B authors revision 2; B must not approve
  revision 2 (A may, as long as A did not author that revision).
- `listings.is_synthetic = 1` (SYNTHETIC): the author may approve their own
  revision. The trigger then requires `self_approval = 1`, so the row says so,
  and a `listing_events` row notes `self_approval`. Self-approval is
  permitted only here; it does not change the seller approval requirement.
- `self_approval` must equal (`user_id = revision author`); the trigger
  rejects any other value.

The self-approval allowance is bounded by the immutable `is_synthetic` flag,
by the listing's `synthetic_certification_id` and by the consent statement
kind above. **Revision 3:** self-approval is allowed only when the listing
references a `synthetic_certifications` row that is not revoked, belongs to
the listing's `client_id` and whose certifier is still an active staff user.
The room name and `clients.is_synthetic` play no part. A real listing cannot
be relabeled synthetic (the flag is immutable and a certification cannot be
added later), and real-listing approval is not weakened: the independent
staff rule for `is_synthetic = 0` is unchanged. While the section 0 gate is
in force, real listings cannot be created at all.

### Approval immutability and revocation

The decision record on an approval row is immutable. The revocation
annotation is the only mutable part, and it is constrained:

- Immutable after insert: `id`, `listing_id`, `revision`, `content_hash`,
  `user_id`, `statement_version`, `disclosure_snapshot`, `decision`,
  `checklist_json`, `self_approval`, `created_at`. A `BEFORE UPDATE` trigger
  aborts if any of these differ.
- Write-once: `revoked_at`, `revoked_by`, `revoke_reason`. The trigger allows
  an UPDATE only when the old `revoked_at` is NULL, the new `revoked_at` is NOT
  NULL, `revoked_by` is a user id and `revoke_reason` is one of a fixed code
  list (`seller_withdrew`, `seller_declined_later`, `source_changed`,
  `listing_withdrawn`, `approver_deactivated`, `staff_unpublished`). A revoked
  row can never be un-revoked or re-revoked. Revocation never rewrites the
  decision, the hash or the time of approval.
- No DELETE on approval rows.
- Re-approval after revocation is a **new row** (on a new revision). The
  history therefore shows the original approval, when and why it was
  revoked, and the new approval.
- **Superseded is not revoked.** When a new revision is written, earlier
  approvals are not rewritten: they name a different revision and hash, so
  they are inert by construction and no UPDATE is needed. This keeps writes
  proportional to real decisions.

Revocation metadata is explicitly not part of any `content_hash`: the
hash covers the revision, not the approval row.

### `listing_source_flags` (append-only; owner of "evidence changed")

| Column | Type / constraint |
|---|---|
| `id` | INTEGER PRIMARY KEY |
| `listing_id`, `revision` | NOT NULL; FK to `listing_revisions(listing_id, revision)` |
| `metric` | TEXT NOT NULL CHECK in (`revenue`,`sde`,`listing`). `listing` is for listing-level reasons that belong to no metric (`recheck_overdue`, `certification_revoked`) |
| `reason` | TEXT NOT NULL CHECK in (`doc_removed`,`doc_replaced`,`doc_hash_changed`,`figure_changed`,`outside_range`,`sde_predicate_failed`,`adjustment_changed`,`recheck_overdue`,`certification_revoked`,`manual`) |
| `detected_by` | TEXT NOT NULL CHECK in (`source_change_hook`,`staff_recheck`,`scheduled_recheck`) |
| `source_doc_id` | INTEGER NULL. The document concerned, when there is one. Ids only |
| `expected_digest`, `observed_digest` | TEXT NULL. The stored fingerprint or `documents.sha256` and the value seen now. Digests only, never amounts or text |
| `detail` | TEXT NULL. Optional free-text note: ids and the word "changed" only; never amounts or document text. **Not** the only home of diagnostic information: reason, document id and digests are first-class columns |
| `created_at` | TEXT NOT NULL |
| `resolved_at`, `resolved_by`, `resolution` | Write-once, with the same one-way trigger as approval revocation. `resolution` in (`new_revision`,`dismissed_not_material`,`withdrawn`) |

A listing has an **open flag** when any row for its published revision has
`resolved_at IS NULL`. Flags are written only by staff-side code paths
(section 4), never by public requests. **Revision 3 (low finding):** several
independent reasons can be open at once and none is lost. The partial unique
index is on `(listing_id, revision, metric, reason)` where `resolved_at IS
NULL`, so repeating detection of the *same* condition is idempotent and
bounded, while a different reason for the same metric (for example
`doc_removed` and `outside_range`) is its own open row with its own columns.
A single detection pass writes one row per distinct failing reason, in one
transaction with one `listing_events` row. Resolving is per row; the listing
stays out of public view until **every** open row is resolved and a new
revision is approved. The number of open rows is bounded by metrics times
reasons, so writes stay bounded.

### Integrity hardening (proposed defense in depth)

This is a proposed improvement. It is **not** a claim that an exploit exists
today: no listing code exists on main, so there is nothing to exploit yet.
It responds to the independent Codex review's consent-integrity
recommendation by not relying on application code alone.

Triggers (SQLite `BEFORE INSERT`/`BEFORE UPDATE`, `RAISE(ABORT)`):
- Seller approval insert: `users.active = 1`, `users.role = 'owner'` and
  `users.client_id = listings.client_id`; the revision belongs to the
  listing, is its `current_revision`, and `content_hash` equals that
  revision's hash.
- Staff approval insert: `users.active = 1`, `users.role = 'staff'`, the same
  revision/hash match, and the author rule above: for a real listing
  `user_id` differs from `listing_revisions.created_by` for the exact
  revision; for a SYNTHETIC listing the same user is allowed and
  `self_approval` must be 1.
- Seller approval insert additionally requires `listing_consent_statements.kind`
  to match `listings.is_synthetic` and `disclosure_snapshot` to be non-empty.
- `listings.is_synthetic` and `listing_revisions.is_synthetic` cannot be
  changed by UPDATE, and a revision's flag must equal its listing's.
- `listings` update to `status = 'published'` / `published_revision = N`:
  abort unless N equals `current_revision`, a seller approval (decision
  `approve`) and a staff approval both exist for `(listing_id, N)` with
  `revoked_at IS NULL` and hash equal to the revision's hash, the seller
  approver is still an owner of `listings.client_id`, the staff approver is
  still a staff user and (for a real listing) not the revision author, both
  approvers have `users.active = 1`, the listing is not `withdrawn`, and the
  consent statement kind matches `is_synthetic`.
- Approval rows: no DELETE; UPDATE only to set the write-once `revoked_*`
  annotation (see "Approval immutability and revocation").
- Publish also aborts when the listing has an open `listing_source_flags` row.
- `listings` insert: abort when `is_synthetic = 0` (section 0 gate); when
  `is_synthetic = 1` abort unless `synthetic_certification_id` references a
  non-revoked certification for the same `client_id` whose certifier is an
  active staff user. No trigger or CHECK reads the room name or
  `clients.is_synthetic`.
- `synthetic_certifications`: no DELETE; UPDATE only to set the write-once
  `revoked_*` annotation. Insert aborts unless `certified_by` is an active
  staff user and `fresh_auth_at` and `basis_ref` are set.
- Staff approval insert with `self_approval = 1`: abort unless the listing's
  certification is non-revoked and its certifier is still an active staff
  user.
- `listings` update to `published`: `recheck_due_at` must be in the future
  and `last_rechecked_at` must be set by a recheck on the exact revision
  within the maximum recheck age (section 4).

Limits: SQLite triggers enforce at write time and cannot re-run on read, so
a user removed or deactivated after publishing is caught by the read-time
predicate below, not by a trigger. The existing `users.active` column is
defined at `portal_db.py:20-46`; both approvers must have `active = 1`.
No account-column or authentication-policy change is required. Trigger
behavior remains unverified until implementation and tests.

Publication/read predicate. One shared function is used by `publish` (inside
a `BEGIN IMMEDIATE` write transaction) and by every public read. It returns
the listing only if, in a single query: status is `published`;
`published_revision = current_revision`; both approvals exist for that exact
revision and hash, not revoked; approver roles and room ownership are valid
as above; both approvers have `users.active = 1`; for a real listing the
staff approver is not that revision's author; there is no open
`listing_source_flags` row; the revision satisfies the provenance
predicates; **`recheck_due_at` is in the future** (an expired recheck
deadline withholds the listing by itself, with no write and no scheduler
needed); for a synthetic listing its certification is not revoked and the
certifier is still an active staff user; and the current `documents.sha256`
of each `*_source_doc_id` still equals the digest in the revision's
`*_source_fingerprint` and the document is neither withdrawn nor replaced
(read-only comparison; section 4). If any term fails the listing is not served (404). The public
read path **writes nothing** (see section 8). The failure is recorded by the
next staff-side action (a staff recheck, section 4), not by the public
request.

### `listing_events` (append-only audit trail)

`id`, `listing_id`, `revision` NULL, `actor_user_id` NULL, `actor_role`,
`action` (e.g. `create`, `revise`, `submit`, `seller_approve`,
`seller_decline`, `staff_approve`, `publish`, `unpublish`, `withdraw`,
`invalidate`, `source_flag`, `source_resolve`, `self_approval`, `revoke`,
`synthetic_certify`, `synthetic_revoke`, `recheck`, `recheck_overdue`),
`detail` TEXT (ids and hashes only,
**never** field text or financial amounts), `created_at`.
Events are written only by authenticated staff or owner transitions, one per
state change. **No event is written for a public request**, whether it
succeeds, 404s or is malformed; the earlier `public_view_denied` action is
removed because it would let an anonymous client grow the table without bound
(section 8). Events complement `access_log` (`store.py:201-205`); they do not replace it.

### Record ownership (additions for `records-architecture.md`, deferred)

| Record | Home |
|---|---|
| Listing identity and state | `listings` |
| Public listing text and figures | `listing_revisions` |
| Seller consent | `listing_seller_approvals` |
| Staff approval | `listing_staff_approvals` |
| Listing history | `listing_events` |
| Consent wording | `listing_consent_statements` |
| Evidence-changed flags | `listing_source_flags` |

Revenue and SDE for a listing are **copied once** into a revision from the
canonical derivation (`analysis.run`) at draft time. That copy is the
published claim, labeled with its provenance; it is deliberately a snapshot
so later room edits cannot change what the seller approved. It is not a
second source of truth for the room.

## 4. States and transitions

```
draft ──submit──▶ awaiting_seller ──seller_approve──▶ awaiting_staff ──staff_approve──▶ approved ──publish──▶ published
  ▲                    │ decline                         │ reject                              │                │
  └────────────────────┴────────────── revise (new revision, all approvals voided) ◀───────────┴────────────────┤
any state except draft ──withdraw──▶ withdrawn                                            unpublish ──▶ approved
published ──material source change / failed or overdue recheck──▶ review_required ──revise (new revision + both approvals)──▶ draft ... ──▶ published
```

Order of seller and staff approvals is not fixed by the data model; the
diagram shows the default workflow. The publish gate (below) is what
matters.

| Transition | Who | Preconditions |
|---|---|---|
| create (`draft`) | staff | room exists; not automatic; revision 1 written; `is_synthetic` copied |
| revise | staff (or seller edits proposed by request) | writes revision N+1; **makes approvals on earlier revisions inert (new hash)**; status to `draft` (or `awaiting_seller` if resubmitted); if previously `published`, public view is removed immediately |
| submit | staff | revision passes `blind_check` with no leaks; required fields set |
| seller_approve | owner of that room | approval row names the **current revision and hash**; wording `statement_version` shown |
| staff_approve | staff; real listing: different person from the revision author; SYNTHETIC listing: the author may approve (`self_approval = 1`, event recorded) | seller approval for the same revision and hash exists and is not revoked |
| publish | staff | gate: current revision has a non-revoked seller approval AND non-revoked staff approval, both with hash equal to the revision hash, `is_synthetic` consistent, consent statement kind matches, no open source flag, listing not withdrawn |
| source_flag (`published` to `review_required`) | system action from a staff-side path, the staff "recheck", or the scheduled recheck | a material evidence change was detected, a metric claim is no longer supported, or the recheck deadline expired (below). Sets `published_revision` NULL in the same transaction, writes one `listing_source_flags` row and one event |
| resolve flag | staff (real listing: a different person from the one who authored the replacing revision) | resolution `new_revision`: a new revision is written, then both approvals are obtained on its hash and the listing is published again. `dismissed_not_material`: see open decision 12.5 |
| unpublish | staff | `published_revision` set to NULL; approvals kept |
| withdraw | staff, or owner of that room | status `withdrawn`; approvals revoked (write-once `revoked_*`, reason `listing_withdrawn` or `seller_withdrew`); `published_revision` NULL; terminal. Withdrawal removes visibility in the same transaction |

Every transition runs in one transaction that also inserts a
`listing_events` row. Illegal transitions raise and write nothing.

### Invalidation rules

- Any new revision makes all approvals for older revisions inert: they name
  a different revision and hash, so they cannot satisfy the gate. They are
  not rewritten and carry no `revoked_*` mark (see "Approval immutability and
  revocation"). Public projection reads only `published_revision`, and the
  read predicate re-checks the gate as defense in depth: if either approval
  row is revoked or its hash differs, the listing is not served.
- Seller withdrawal or decline revokes the seller approval, which also
  unpublishes. Public removal applies to future server responses only
  (see section 8); copies a visitor already received cannot be recalled.
- **Source evidence changes (decision 4).** The listing is a snapshot (end
  of section 3), and a change to the room never edits the snapshot or its
  public text. But a published claim must stay supportable. Each revision
  stores a per-metric `*_source_fingerprint` of its underlying evidence. A
  change is **material** to a metric when any of the following is true:
  - the supporting document is removed, replaced, or no longer belongs to the
    room (`doc_removed`, `doc_replaced`);
  - the derived figure for that metric and year, recomputed read-only by the
    existing `analysis.run`, no longer equals the stored `*_amount`
    (`figure_changed`), or falls outside the approved range in `range` mode
    (`outside_range`);
  - for SDE, the finalization predicate in section 6 no longer holds, or any
    adjustment that was counted is changed, held, rejected or removed
    (`sde_predicate_failed`, `adjustment_changed`).
  Edits that leave the fingerprint and the derived figure unchanged are not
  material. In `hidden` mode the metric makes no public claim, so a material
  change to it is flagged for staff but does not remove the listing from
  public view. Until a tolerance rule is decided (12.5), any change to the
  derived figure counts as material (in `range` mode, only a move outside the
  approved range or a failed predicate does).
- **Detection (mandatory; Revision 3).** Source-document change detection
  is a required control, not an option. It has three independent layers so
  that no single missing hook leaves a stale claim visible:
  1. *Hooks.* Read-only hooks run after every existing source-changing action
     (document upload, replacement, withdrawal and removal, add-back
     decisions, and any other path that changes `documents` or
     `adjustments` for the room). The implementation must enumerate every
     such path, and a test must prove each one triggers detection.
  2. *Fingerprint comparison at recheck.* The recheck recomputes, read-only
     and through the existing `analysis.run`, each metric's derived figure
     and compares it to the stored `*_amount`. It compares the current
     `documents.sha256` (`store.py:52`) of every source document, and the
     set of adjustments that were counted, to the revision's
     `*_source_fingerprint`. A removed, withdrawn, replaced or
     content-changed document, a changed figure, a failed SDE predicate, or a
     changed adjustment is a material change. Recheck never alters
     existing calculation, authentication or access code.
  3. *Read-time document check.* The public read predicate (section 3)
     compares the current `documents.sha256` and withdrawn state of the
     source documents with the stored digests, using SELECTs only. A change
     that no hook caught therefore stops the next public response even before
     any recheck runs. It writes nothing; the flag row is written by the
     next staff-side or scheduled recheck.
  Detection never runs a write on a public request.
- **Periodic recheck and expiry (mandatory; Revision 3).** Every published
  listing has `recheck_due_at`. A recheck is run for every published listing
  by (a) the staff "recheck listing" action and (b) a scheduled recheck, an
  authenticated-free internal command (for example a Flask CLI command)
  invoked by the host scheduler, which is itself outside the public routes
  and exposes no HTTP endpoint. Adding the host scheduler is an
  infrastructure change that needs explicit scope approval; until it is
  approved, staff must run the recheck by hand, and the deadline below still
  protects the public. A successful recheck sets `last_rechecked_at` and
  advances `recheck_due_at` by the maximum recheck age. The maximum age is a
  required setting with a **proposed default of 7 days** and a hard
  ceiling of 7 days that configuration can only lower; the value is a human
  decision (12.5c) but the existence of a deadline is not. **When the
  deadline passes** the listing is not served (read predicate) and the next
  staff-side or scheduled recheck moves it to `review_required` with a
  `recheck_overdue` flag, so an expired or failed recheck can never leave a
  claim public. A recheck that errors counts as failed and does not advance
  the deadline. Staff see the time of the last successful recheck.
- **Unsupported claims leave public view automatically.** A claim is
  unsupported when its source document is gone or changed, its derived figure
  no longer matches (or leaves the approved range), its SDE predicate (section
  6) fails, its provenance predicates fail, or its recheck deadline expired.
  Removal needs no human action: it occurs through the read predicate on the
  next response and is persisted as `review_required` on the next
  staff-side or scheduled recheck. Re-publishing needs a new revision and
  both approvals.
- **Effect.** On a material change, one transaction sets the listing to
  `review_required` (so `published_revision` is NULL and the public URL
  returns 404 on the next response), writes one `listing_source_flags` row
  and one event, and notifies staff internally. Existing approvals are not
  rewritten. To publish again, staff creates a new revision reflecting the
  current evidence (or withdraws), and both approvals are obtained again on
  its new hash, with the same real/synthetic rules. Public removal applies to
  future server responses only (see section 8).

## 5. Authorization (existing roles only)

No change to authentication or `auth.py` rules is proposed. All routes use
the existing `@access(...)` decorator and are covered by the route walk.

| Action | Declaration | Notes |
|---|---|---|
| Create/revise/submit/publish/unpublish | `@access("staff")` | Staff MFA rules already apply. Publish and staff approve use `@fresh_required` |
| Staff approve | `@access("staff")` + `@fresh_required` | Real listing (prohibited by section 0 for now): reviewer must not be the revision author. SYNTHETIC listing: the author may approve and the row is marked `self_approval` (data layer and trigger) **only** under a valid certification |
| Synthetic certify/revoke | `@access("staff")` + `@fresh_required` | Staff only (fresh authentication, section 3 `synthetic_certifications`); never owner, public, admin-only or staff "View as client". Audited |
| Source-flag recheck/resolve | `@access("staff")` | Staff only; never public or owner. The scheduled recheck is an internal command, not a route |
| Seller approve/decline/withdraw | `@access("owner")` | Looks up the listing by `public_id`, then checks `listing.client_id == user.client_id`; otherwise 404 (not 403, to avoid confirming existence). Blocked while staff "View as client" (read-only GET only, `auth.py` CSRF/view-as rules) |
| Public read | `@access("public")` | Only the projection in section 8, behind the non-persistent rate limiter |

`staff_or_admin` (`tools/intake/prospects.py:98-182`) is not used; admin
access to listings is out of scope.

A staff member can never record a seller approval on a seller's behalf.
Verbal or emailed consent is **not** modeled. If the business wants staff
to attach off-platform consent, that is an open decision (12.9), and it would
be a distinct, clearly labeled record, not a `listing_seller_approvals` row.

## 6. Financial fields

- Revenue and SDE enter a revision only through a staff "pull from
  analysis" action that reads the existing derived results (no change to
  existing calculation code) and records per-metric provenance (section 3).
- **Listing SDE finalization predicate.** `briefing.py:71` treats a year as
  reviewed when *any* adjustment for it is not `proposed`; that is weaker
  than "every relevant adjustment is settled" and is not used as the gate.
  A listing may store a non-NULL `sde_amount` for year Y only if, over all
  adjustments of that year (`adjust.annotate`, `adjust.py:140-177`):
  1. none has `status = 'proposed'` (no pending);
  2. none is `accepted` with `counts = False` (no held or unsupported:
     missing amount, document or basis, or an unresolved overlap/duplicate);
  3. none has `amount IS NULL` and a non-rejected status (no unpriced);
  4. the year's `adjust.sde_by_year` row exists, i.e. a full-year net income
     figure with receipt exists (`adjust.py:212`).
  Otherwise `sde_amount`, `sde_basis` and its provenance are NULL and SDE
  is `hidden` (publicly "Not disclosed"). Rejected adjustments do not block. Staff may still
  publish revenue with SDE unknown. The stored SDE is the derived
  `sde` value from the same run, never recomputed by listing code.
- The code must not use `adjust.sde_by_year`'s `or 0` result
  (`adjust.py:217-218`) as a figure without that predicate. A test pins this.
- `revenue_basis`/`sde_basis` is `actual` only for figures that tie to
  source documents and carry validated provenance; anything modeled or
  valuation-derived is `ESTIMATE` with a written derivation and is displayed
  with that word. Synthetic listings also display SYNTHETIC.
- **Configurable disclosure (decision 2).** Each metric has a mode:
  `exact` (the supported amount), `range` (low and high bounds that contain
  the supported amount) or `hidden` ("Not disclosed"). Staff proposes the
  mode and bounds, optionally at the seller's request (12.6). The one shared
  display function renders `*_display` from mode, bounds, year and basis, and
  that rendered text is what the seller approves (`disclosure_snapshot`) and
  what the public sees. The seller never approves "a figure" in the abstract:
  approval is bound to the hash that covers the displayed words. Changing
  the mode or a bound is a new revision and needs new approvals. Mode and
  range do not change how the figure is derived or supported; the amount in
  every mode still needs the provenance and the SDE finalization predicate.
  `hidden` is the default.
- No price, valuation range or multiple is public in v1. This refers to a
  valuation or asking price; it is distinct from a seller-approved `range`
  disclosure of revenue or SDE, which is allowed. The internal
  flat-fee figure is never shown. Public pricing text stays as in
  `docs/PRODUCT_VISION.md`.
- Search/filter (P2 in PR #7) is out of scope; when added, listings with
  NULL, `hidden` or range-only amounts are handled explicitly and never
  treated as 0 (a range is not an exact value for filtering).

## 7. Never listings, automatically

None of these create or modify a listing: creating a client
(`web.py` `new_client`), uploading owner files, editing a profile,
accepting add-backs, releasing a report (`staff_portal.py:227-285`),
generating a buyer summary (`web.py` summary routes), accepting an NDA
date (`engagements`), or running `exhibit`. Creating a listing is an
explicit staff POST that names the room. There is no background job, no
default status other than `draft`, and no trigger from other tables.

## 8. Public projection allowlist

The public serializer builds a dict from an explicit tuple. Anything not in
the tuple is not output. Source is the listing's `published_revision` only.

Allowed (from `listing_revisions`, plus `listings.public_id`):

`public_id`, `title`, `industry`, `region`, `summary`, `year_founded`,
`employee_band`, `is_synthetic` (rendered as the word SYNTHETIC), and the
fixed disclosures (no assurance, not advice, estimates labeled), plus the
financial fields chosen **per metric by its disclosure mode**:

| Mode | Output for that metric |
|---|---|
| `exact` | `*_display`, `*_amount`, `*_year`, `*_basis` |
| `range` | `*_display`, `*_range_low`, `*_range_high`, `*_year`, `*_basis`. **Not** `*_amount` |
| `hidden` | `*_display` only ("Not disclosed"). No amount, bound, year or basis |

The public output never includes an exact amount unless the seller approved
`exact`, and never includes the amount behind a range.

Never output: `client_id`, `clients.name`, `uid`, document or owner file
names, ids or text, profile free text not copied into the revision,
internal notes and messages, owner/employee/customer names, exact
address, add-back lines, any `*_source_doc_id`, `*_source_ref`, `*_verbatim`
or `*_derivation` provenance column, approver identities,
`content_hash`, event details, `created_by`, `status` other than
"published" (non-published listings return 404, not a "withdrawn" page).

### Bounded writes from public requests (decision 5)

Public listing routes (`@access("public")`) are **read-only**. A request that
is unknown, malformed, for a non-published listing, for a listing that fails
the read predicate, or for a nonexistent `public_id` must cause **zero
database writes**: no `listing_events` row, no `access_log` row (the existing
`store.log` commits on every call, `store.py:201-205`, so it is not called
from public listing routes), no flag, no counter and no `rate_events` row.
Consequences:

- An anonymous caller cannot grow any table by repeating requests. Write
  volume is bounded by authenticated staff and owner actions.
- The public path must use only SELECTs. The implementation must not run the
  schema/meta write that `store.connect()` performs on every call
  (`store.py:196-198`) per request; it reuses the application's existing
  connection as the rest of `web.py` does, and a test asserts the database
  change counter (`PRAGMA data_version` or `total_changes`) does not move.
- A request for a `public_id` is validated for shape (length and character
  set) before any query, so junk input is rejected cheaply.
- **Rate limiting is mandatory (Revision 3).** Public listing routes (list and
  detail) must be protected by a **non-persistent** limiter: an in-process
  token bucket keyed by a hash of the client address, held in memory only,
  writing nothing to SQLite, a file, `access_log` or `listing_events`. The
  limiter must be separate from `auth.RateLimiter`, which stores its counters
  in the database (`auth.py:308-313`) and so would break the zero-write rule.
  The client address comes from the existing trusted-proxy-aware
  `auth.client_ip` (`account_web.py:119`), never from a raw
  client-supplied header.
  Minimum control: (a) a sustained rate cap per address, (b) a burst cap
  (bucket size) so a short spike is bounded, (c) a separate, tighter budget
  for requests that fail the `public_id` shape check or 404, so enumeration
  is throttled harder than ordinary reading, (d) a hard cap on tracked
  addresses with eviction of the oldest entries, so the limiter cannot be
  turned into a memory-exhaustion path, and (e) a `429` response with
  `Retry-After` and `Cache-Control: no-store`, containing no listing data
  and no information on whether the id exists. Starting numbers are
  proposals to be tuned (12.13), for example 60 requests per minute per
  address, burst 20, and 10 per minute for failed or 404 lookups. State
  is lost on restart and is per process; with several worker processes the
  effective limit is per process. This is accepted: it limits abuse and does
  not claim to be a distributed guarantee. A hosting-layer or edge limit in
  front is encouraged in addition but is not a substitute, and is an
  infrastructure change needing separate approval. The staff and owner routes keep their existing
  protections.
- A listing that fails the read predicate is simply not served. It is not
  rewritten to another status by a public request; staff sees it through the
  recheck (section 4) or the staff dashboard, which runs the same predicate.

Also: no confidential fields in logs. `listing_events.detail` and the
application logger record ids and hashes only. Query strings are not
logged for listing routes. Staff and owner routes send
`Cache-Control: no-store`. **All public listing responses initially also send
`Cache-Control: no-store`** (list and detail), and no server-side cache holds
listing content. The exhibit's 5 minute cache (`web.py:787-806`) is not
reused for listings. Reason: edit, withdraw and unpublish must remove
visibility for the next server response, which a TTL cache would contradict.
A cache may be introduced only by a later approved design with immediate
invalidation in the same transaction as the state change. This governs
responses the server sends after the change; it cannot erase copies a
visitor, browser or third party already received, and the document makes no
such claim.

## 9. SYNTHETIC examples (illustrative only)

All names, figures and text below are invented for this document.

1. **SYNTHETIC lawn care, state of Georgia.** revenue 1,000,000 FY2025
   `actual`, mode `exact`; SDE NULL (add-backs not reviewed), mode `hidden`.
   Public output shows "SYNTHETIC", "Revenue FY2025: $1,000,000 (actual)" and
   "SDE: Not disclosed". Not zero.
2. **SYNTHETIC HVAC, region Southeast.** revenue 2,000,000 FY2025 `actual`,
   mode `range` 1,800,000 to 2,200,000; SDE 180,000 `ESTIMATE`, mode `exact`,
   derivation recorded in the internal `sde_derivation`. Public output shows
   revenue as the range and no exact revenue, and SDE with the word ESTIMATE.
3. **SYNTHETIC listing edited after approval.** revision 2 (for example a
   changed range bound) voids both approvals by hash; listing leaves
   `published`; public URL returns 404 until re-approved on revision 2's hash.
4. **SYNTHETIC single-person test.** One synthetic staff user authors and
   approves revision 1 of a SYNTHETIC listing (`self_approval = 1`); a
   synthetic owner approves with `synthetic-test-v1`. It can publish. The same
   steps on a real listing are rejected at the staff approval.
5. **SYNTHETIC evidence change.** A published SYNTHETIC listing has revenue
   1,000,000 `exact`. A synthetic add-back or document change makes the
   derived figure 1,250,000. The listing moves to `review_required` and the
   public URL returns 404 until a new revision is approved.

## 10. Migration and rollback plan

Forward (implementation PR only, after approval):

1. Bump `SCHEMA_VERSION` 6 to 7 and add the new tables to the schema with
   `CREATE TABLE IF NOT EXISTS`. No existing column or table changes; no
   backfill; no data is migrated into listings (so no room can become
   public by migration).
2. Existing `connect()` behavior already refuses a newer database for older
   code, so v6 code cannot run against a v7 file.
3. Add tests to `tools/tests/test_journey.py`-style upgrade checks:
   v6 database opens, tables appear empty, `PRAGMA foreign_key_check` is
   clean, version recorded.

Rollback: restore the pre-upgrade backup into a **new folder**
(`runbook-real-client.md` procedure). Do not downgrade in place; v6 code
will refuse the v7 file by design. Listings created after the upgrade are
lost in a restore, so staff must unpublish and export what is needed
first. Backups must be taken before the upgrade (PR #9 offsite backups are
a dependency for off-site copies and are not verified).

Approval needed: schema, any data migration, and anything touching
access. None is granted by this PR.

## 11. Regression-test plan (to be written with the implementation)

Locations: `tools/tests/test_listings.py` (new) plus additions to
`test_portal.py` and `test_journey.py`. Each test uses synthetic fixtures.

Access and isolation
- Route walk: every new route declares `@access`; undeclared route fails
  (extends `test_portal.py:122-209`).
- Owner A cannot view, approve, decline or withdraw owner B's listing by
  `public_id`; response is 404 and nothing is written.
- Anonymous and `pending` users cannot reach staff or owner routes.
- Staff "View as client" cannot approve (read-only).
- CSRF required on every listing POST.
- Staff cannot record a seller approval.
- Real listing: staff reviewer cannot approve their own revision; a different
  staff user can.
- SYNTHETIC listing: the author can approve their own revision, the row has
  `self_approval = 1` and an event is written; a seller approval is still
  required and cannot be made by staff.
- Self-approval cannot be enabled on a real listing: direct SQL attempts to
  set `self_approval = 1` or to flip `is_synthetic` from 1 to 0 (or 0 to 1)
  are rejected.

Publication gates
- Publish fails with: no seller approval; no staff approval; either
  revoked; hash mismatch; `is_synthetic` mismatch; withdrawn.
- Publish succeeds only with both approvals on the exact current hash.
- Editing a published listing makes it vanish from the public response in
  the same request flow, and old approvals cannot be reused.
- Withdrawal removes visibility; withdrawn and draft public URLs return 404.
- Creating a client, uploading files, editing a profile, accepting
  add-backs, releasing a report and generating a summary produce zero
  rows in `listings` and nothing public.
- Public listing list does not reveal draft or withdrawn rows or counts.

Projection and confidentiality
- The public response keys equal the allowlist exactly (equality, not
  subset).
- Canary strings planted in `clients.name`, `documents`, `owner_files`,
  `messages` (internal), profile fields not copied, customer names and
  payroll names never appear in any public response, event detail, log
  output or error page.
- `public_id` is not derivable from `client_id` or `uid`; sequential ids
  are not accepted on public routes.

Financial
- NULL revenue/SDE renders as "Not disclosed", never 0 and never "$0".
- Disclosure modes: `exact` outputs the amount; `range` outputs the bounds
  and never the exact amount (canary amount absent from the response and
  page); `hidden` outputs no amount, bound, year or basis. NULL amount with
  `exact` or `range` is rejected; `range` with `low >= high` or an amount
  outside the bounds is rejected; range bounds with `hidden` are rejected
  (direct SQL).
- Changing mode or a bound creates a new revision with a different hash and
  voids both approvals. A seller approval whose `disclosure_snapshot` differs
  from the revision's `*_display` text is rejected. The public text equals
  the approved snapshot.
- NULL amount with a basis, or amount without a basis, is rejected.
- SDE for a year with any pending, unpriced, or held/unsupported
  adjustment is stored as NULL, not as `net_income + 0`
  (guards `adjust.py:217-218`). Case: one accepted supported adjustment
  plus one proposed adjustment with unknown amount must give NULL SDE even
  though `briefing.py:71` would call the year reviewed. A held accepted
  adjustment (e.g. missing document) alone also gives NULL. All adjustments
  settled and supported gives a stored SDE equal to the derived value.
- Per-metric provenance: an `actual` revenue or SDE without source doc,
  ref and verbatim is rejected by the table CHECK (direct SQL insert, not
  only the app); `ESTIMATE` without derivation is rejected; amount NULL
  with any provenance column set is rejected; a source document from
  another client's room is rejected; revenue provenance cannot satisfy SDE.
- `ESTIMATE` figures render with the word ESTIMATE; SYNTHETIC listings
  render SYNTHETIC.

Consent integrity (direct SQL and app level)
- Seller approval by an owner of a different room, by a staff user, or on a
  stale revision/hash is rejected.
- After approval and publication, disable either approver using the existing
  `users.active` field while leaving role and room ownership unchanged: the
  next public read returns 404. Approval/publication with an already inactive
  seller or staff reviewer is rejected.
- A creates listing, B authors revision 2: B's staff approval of revision 2
  is rejected; A's is accepted if A did not author it.
- A `synthetic_test` consent statement cannot be used on a real listing, and
  a real listing cannot be approved while no `real` statement exists. The
  statement text begins with "SYNTHETIC TEST CONSENT. NOT LEGALLY
  SUFFICIENT." and the approval screen shows it.
- Publish rejected when the seller approver no longer owns the room or the
  approver role changed after approval; a published listing then stops
  being served at read time.

Evidence changes (decision 4)
- Fixtures: a published SYNTHETIC listing with `exact` revenue. Each of the
  following moves it to `review_required`, makes the public URL 404 on the
  next request, writes exactly one flag and one event, and blocks publish
  until a new revision has both approvals: removing the supporting document;
  replacing it; a changed derived revenue; an adjustment change that makes the
  SDE predicate fail; a `range` listing whose derived figure leaves the
  range.
- A change that leaves the fingerprint and derived figure unchanged does not
  flag. A `range` listing whose figure moves but stays inside the range is
  not unpublished. A `hidden` metric change flags staff but stays visible.
- Repeating detection does not create a second open flag (partial unique
  index).
- Flags and unpublish happen only on staff-side or scheduled paths: a public
  request never writes a flag (it may only decline to serve).
- Existing derived outputs (`analysis.run`, `sde_by_year`) are unchanged by
  the hooks (existing financial tests stay green and unmodified).
- Each source-changing path enumerated in section 4 has a test that it
  triggers detection.

Caching
- Warm-cache scenario: request the public detail and list (response has
  `Cache-Control: no-store`), then edit, withdraw and unpublish in turn;
  the next public request returns 404 or the new content each time, with
  no stale body.

Data and migration
- v6 to v7 upgrade creates empty tables, passes `foreign_key_check`, and
  v6 code refuses a v7 file.
- Revision rows cannot be updated or deleted (trigger test).
- Approval rows are never deleted. Direct SQL UPDATE of any immutable column
  (`content_hash`, `user_id`, `decision`, `disclosure_snapshot`,
  `statement_version`, `self_approval`, `created_at`) is rejected. Revocation
  sets `revoked_*` once; a second revocation, clearing `revoked_at`, or an
  invalid `revoke_reason` is rejected. Superseded approvals are not
  rewritten when a new revision is created.
- Source-flag `resolved_*` is write-once with the same trigger test.

Bounded public writes (decision 5)
- Issue many requests for nonexistent, malformed, draft, withdrawn,
  `review_required` and predicate-failing `public_id`s; assert the response
  is 404, `total_changes` is unchanged, and row counts in `listing_events`,
  `access_log`, `listing_source_flags` and `rate_events` are unchanged.
- A successful public read also writes nothing.
- Over-long or invalid-charset ids are rejected before any query.

Synthetic certification (Revision 3; high finding)
- Spoofing: a room named "Synthetic Test Co", or renamed to contain
  "synthetic" (any case), with no certification cannot create a listing with
  `is_synthetic = 1` and cannot self-approve. The same holds when
  `clients.is_synthetic = 1` is set directly in SQL. Name and
  `clients.is_synthetic` are never read by the authorization path (a test
  flips both and sees no change).
- A room with a valid certification but a non-synthetic-looking name works;
  the name is irrelevant in both directions.
- Certify and revoke: only a staff user with fresh authentication succeeds;
  owner, `pending`, anonymous, admin-only and staff "View as client" get a
  refusal with no row written; stale authentication is sent to
  re-authenticate; CSRF is required.
- Each certify and revoke writes exactly one `listing_events` row and one
  `access_log` row with ids only; `fresh_auth_at` is recorded.
- Certification rows reject DELETE and UPDATE of any column except the
  write-once `revoked_*`; a second revocation and an invalid reason fail.
- A listing whose certification is for a different `client_id`, revoked, or
  whose certifier is deactivated is rejected at creation and is not served
  at read time; self-approval under a revoked certification is rejected at
  insert and by the publish trigger.
- `is_synthetic` cannot be flipped by UPDATE; a real listing cannot gain a
  `synthetic_certification_id`; creating a listing with `is_synthetic = 0`
  is rejected (section 0).
- Real-listing approval is not weakened: with the gate test-only disabled in
  a fixture, the independent-staff rule still rejects a revision author's
  approval. (This test is a design check; the shipped build has no way to
  enable real listings.)

Synthetic-only gate (Revision 3; medium finding)
- Any route, CLI command, import, fixture loader or SQL insert that would
  create a real listing, or link a listing to a room without a valid
  certification, is rejected.
- A test searches the implementation for a configuration switch, environment
  variable or code path that enables real listings and fails if one exists.
- No fixture, seed or demo reads a real database, upload or seller file.
  Only SYNTHETIC fixtures are used.
- No `real` row is present in `listing_consent_statements`.

Recheck deadline and drift (Revision 3; medium finding)
- With the clock advanced past `recheck_due_at`, the public detail and list
  return 404, with zero database writes. The next staff or scheduled recheck
  moves the listing to `review_required`, writes a `recheck_overdue` flag and
  one event. A failed or erroring recheck does not advance the deadline.
- A successful recheck sets `last_rechecked_at`, advances `recheck_due_at` by
  the maximum age, and cannot set it beyond the 7 day ceiling; a
  configuration above the ceiling is rejected.
- Publish is refused without a recheck on the exact revision inside the max
  age.
- Unhooked change: change `documents.sha256`, withdraw a document, or replace
  it by a route that has no hook, with no recheck run. The next public
  request returns 404 (read-time check) with zero writes; the next recheck
  records `doc_hash_changed`, `doc_removed` or `doc_replaced`.
- Every enumerated source-changing path triggers hook detection (one test per
  path); a test lists the paths that write `documents` or `adjustments` and
  fails when a new path is added without a hook or test.
- The scheduled recheck covers all published listings, is idempotent, writes
  bounded rows, and exposes no HTTP route.

Flag integrity (Revision 3; low finding)
- Two independent reasons for the same metric (for example `doc_removed` and
  `outside_range`) produce two open rows, each with its own `reason`,
  `source_doc_id` and digests; neither overwrites the other.
- Repeating detection of the same reason does not add a row.
- Resolving one row leaves the listing out of public view while another is
  open; publish stays blocked until all are resolved and a new revision has
  both approvals. The reasons stay queryable without parsing `detail`.

Rate limiting (Revision 3; medium finding)
- A burst above the bucket size on the list and detail routes receives `429`
  with `Retry-After` and `no-store`, no listing data and no id-existence
  signal; traffic under the sustained rate is served.
- Repeated 404 or malformed `public_id` lookups hit the tighter budget before
  the ordinary budget.
- The limiter is non-persistent: `total_changes` and row counts in
  `listing_events`, `access_log` and every table are unchanged under a
  burst; no file is written; limiter state is in memory only.
- The limiter keys on `auth.client_ip` and a client-supplied
  forwarded-for header from an untrusted source cannot evade or poison it.
- The tracked-address table is capped; flooding with many addresses does not
  grow memory past the cap.
- `auth.RateLimiter` (database-backed) is not used on public listing routes.
- Non-functional load test with a synthetic client: sustained abuse does not
  degrade an authenticated staff request beyond an agreed bound.

Browser/UI (when UI exists): desktop and phone screenshots, keyboard
operation of the approval controls; report if the browser test skips.

## 12. Open decisions (human, not invented here)

Numbers are stable; other sections cite them. "Decided" means decided by the
2026-11-09 human review and now reflected in this design. "Open" needs a human.

1. **Open.** Exact **real** seller consent wording, who may give it for an
   entity (owner vs authorized signer), and whether it needs counsel review.
   No legal text for real sellers is written here. Only the explicitly
   synthetic test statement in section 3 is proposed. Blocks any real listing,
   and must be closed, with 12.10, before any real-listing code is written
   (section 0).
2. **Open.** Relationship to NDA: is an `engagements` NDA date a prerequisite
   for publish, or independent?
3. **Open.** Location granularity (state, metro, or region), and for `range`
   disclosure: maximum range width, rounding, and who may choose the bounds.
   (The three modes themselves are decided.)
4. **Open.** Whether price or valuation ranges may ever be public. Default: no.
   (A seller-approved range of revenue or SDE is a different, decided thing.)
5. **Partly decided.** Decided: a material change to underlying evidence
   moves the listing out of public view until a new revision is approved.
   Open: (a) the tolerance for "material" (default here: any change to the
   derived figure for `exact`; leaving the range for `range`); (b) whether
   `dismissed_not_material` is allowed, or a new revision is always required,
   and whether a dismissal needs seller re-approval; (c) **Revision 3:** the
   periodic recheck and expiry are now *required* (section 4); open is only
   the maximum recheck age (proposed 7 days, which may be lowered, not raised)
   and approval of the host scheduler (infrastructure); (d) who is notified
   (staff only, or also the seller).
6. **Open.** Whether an owner can propose edits or disclosure choices, or
   only staff edit text and the owner approves or declines.
7. **Decided, with open parts.** Decided: a single staff member may author
   and approve a SYNTHETIC listing; real listings require independent staff.
   Open: whether MFA or `fresh_required` is required for publish, and whether
   a small team needs a documented exception process for real listings (none
   is provided here).
8. **Open.** Retention of approvals, events, flags and withdrawn revisions.
9. **Open.** Whether to attach off-platform consent (see 5) and how to label it.
10. **Open, with a binding default.** Whether any real (non-SYNTHETIC) listing
    is ever permitted, and the consent, security and operational requirements
    for it. **Revision 3 default (section 0): real listings are prohibited.**
    The implementation must create only SYNTHETIC listings and contain no way
    to enable real ones. Lifting this needs a separate human-approved issue
    and PR that also closes 12.1, 12.2 and 12.8 and reviews PR #7's audit
    findings and PR #10.
11. **Open.** Whether a later immediate-invalidation public cache is ever
    wanted (default: `no-store` only).
12. **Mechanism decided; details open.** `clients.is_synthetic` is inferred
    from the room name (`store.py:208-214`) and is spoofable, so it is **not**
    an authorization input. Decided (Revision 3): an explicit, append-only,
    fresh-auth, audited staff certification (`synthetic_certifications`,
    section 3). Open: (a) whether the certifier must be a different staff
    member from the person who later self-approves (recommended if the team
    has two or more staff; not possible for a one-person team); (b) which
    `basis` values are acceptable and whether `staff_attested` is enough for
    the pilot; (c) whether certification expires.
13. **Decided in principle; numbers open.** Non-persistent in-memory rate
    limiting with burst protection on public listing routes is **required**
    (section 8). Open: the numeric limits (proposals given) and whether a
    hosting-layer limit is added in front. Persisting a row per rejected
    request stays excluded.

## 13. Out of scope

Buyer accounts, inquiries, search and filters, payments, broker
integrations, email, data migration of existing rooms, any real business
listing (section 0), any change to pricing, authentication or financial calculations, and any production
publication. The source-change hooks in section 4 only read existing
results; modifying authentication, access policy or financial calculation
code is not part of this design.

## 14. Stop point

After human review of this document: approve, change or reject the schema
and the decisions in section 12. Implementation is a separate scoped PR
linked to issue #17, and the authorization comment on PR #18 applies only
once this revised design is approved by a human. Any approval is for the
**synthetic-only** scope in section 0.

## 15. Change summaries and approval readiness

### Revision 3 (issue #23): resolution of the Codex findings

1. **High: spoofable synthetic marker.** Name-based classification removed as
   an authorization input. New `synthetic_certifications` table, fresh-auth
   staff route, audit events, triggers, tests (3, 5, 11, 12.12).
2. **Medium: evidence drift.** Mandatory hooks, fingerprint comparison with
   `documents.sha256`, a read-time document check, a required recheck
   deadline (proposed 7 days) with automatic removal from public view when a
   claim is unsupported or the deadline lapses (3, 4, 11).
3. **Medium: public abuse.** Mandatory non-persistent token-bucket limiter,
   burst cap, tighter budget for failed lookups, bounded memory, `429`
   without data; explicitly separate from the database-backed
   `auth.RateLimiter` (8, 11).
4. **Medium: real-listing drift.** New section 0 synthetic-only gate; real
   listings prohibited until separate human approval of consent, security
   and operations (0, 11, 12.10).
5. **Low: flag integrity.** One open flag per `(listing, revision, metric,
   reason)` with structured columns; concurrent reasons are all kept (3, 11).

Nothing in the application, tests, workflows, settings, databases,
authentication, infrastructure or financial calculation changes. All
examples remain SYNTHETIC.

Remaining human decisions after Revision 3: 12.1 and 12.10 (real consent and
policy; block real listings only), 12.3, 12.5 (materiality tolerance,
dismissal, maximum recheck age, scheduler approval), 12.12 (a to c) and 12.13
(numbers). Approving this design is not approving real listings.

### Revision 2 change summary

Changes from the PR #18 text (documentation only):

1. **Staff approval.** Added `self_approval`, an immutable `is_synthetic`
   flag, trigger rules and tests. Same person may approve a SYNTHETIC listing;
   real listings require a different staff member (sections 3, 5, 11).
2. **Disclosure.** Added per-metric `exact`/`range`/`hidden` modes, range
   bounds, stored `*_display` text covered by the hash, a seller
   `disclosure_snapshot`, per-mode projection rules and tests (3, 6, 8, 11).
3. **Consent.** Added `listing_consent_statements` with a clearly synthetic
   test statement, no real-consent text, and a rule that a synthetic
   statement cannot satisfy a real listing (3, 11).
4. **Evidence changes.** Replaced "may set an internal flag" with a
   `review_required` state, `listing_source_flags`, materiality rules,
   detection limits, and removal from public view until a new revision is
   approved (3, 4, 11).
5. **Technical safeguards.** Approval decision columns are immutable;
   revocation is a write-once annotation; superseded approvals are not
   rewritten. Public routes are read-only: `public_view_denied` events were
   removed and rejected requests write nothing (3, 8, 11).

Also updated for consistency: `listing_events` actions, the publish gate and
read predicate, the state diagram, SYNTHETIC examples and the test plan.
Nothing in the application, tests, workflows, settings, databases,
authentication, infrastructure or financial calculation changes.

(Revision 2 text, superseded by the Revision 3 summary above.) Remaining
blockers before implementation (human): 12.1 (real consent, blocks
real listings only), 12.3 (range width and location), 12.5 (materiality
tolerance and dismissal), 12.12 (synthetic marker), and 12.10 (are real
listings in scope at all). Items 12.2, 12.4, 12.6, 12.8, 12.9, 12.11 and
12.13 may be deferred or defaulted by the human reviewer. Phase 1
implementation with SYNTHETIC records only could start once the schema in
section 3 and the defaults noted in section 12 are approved; this document is
**ready for human review, not approved**. No AI review is human approval.
