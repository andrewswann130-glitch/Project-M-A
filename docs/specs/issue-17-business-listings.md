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
3. **Two independent approvals** (seller and staff) on the **exact
   revision**. Either can be missing; both are required to publish.
4. **Append, don't overwrite**: revisions, approvals and events are
   immutable rows. Changes add rows.
5. **Unknown is not zero.** NULL means unknown. No `COALESCE(x,0)`.
6. **Default private.** The only way to a public response is the projection
   in section 8.

## 3. Proposed tables (schema v7, additive)

Added by `portal_db.PORTAL_SCHEMA` style `CREATE TABLE IF NOT EXISTS`.
No existing table is altered, so no rebuild is needed. Names are proposals.

### `listings` (one row per listing; owner of identity and state)

| Column | Type / constraint |
|---|---|
| `id` | INTEGER PRIMARY KEY |
| `public_id` | TEXT NOT NULL UNIQUE. Random token (not derived from `client_id`, `uid` or any sequential id). The only identifier a public URL uses |
| `client_id` | INTEGER NOT NULL REFERENCES clients(id). **Private link**, never serialized publicly. A client may have several listings over time |
| `status` | TEXT NOT NULL DEFAULT 'draft' CHECK in (`draft`,`awaiting_seller`,`awaiting_staff`,`approved`,`published`,`withdrawn`) |
| `current_revision` | INTEGER NULL (revision number being worked on) |
| `published_revision` | INTEGER NULL (revision visible publicly; NULL unless `published`) |
| `is_synthetic` | INTEGER NOT NULL DEFAULT 0 CHECK in (0,1). Set from the room at creation by staff and copied to every revision |
| `created_by` | INTEGER NOT NULL REFERENCES users(id) (staff) |
| `created_at`, `updated_at` | TEXT NOT NULL |
| `withdrawn_at`, `withdrawn_by`, `withdrawn_reason` | nullable |

Constraints: `CHECK ((status='published') = (published_revision IS NOT NULL))`.
Index on `(status)` and `(client_id)`.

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
| `revenue_amount` | REAL NULL (NULL = unknown) |
| `revenue_year` | INTEGER NULL |
| `revenue_basis` | TEXT NULL CHECK in (`actual`,`ESTIMATE`) |
| `sde_amount` | REAL NULL |
| `sde_year` | INTEGER NULL |
| `sde_basis` | TEXT NULL CHECK in (`actual`,`ESTIMATE`) |
| `revenue_source_doc_id`, `sde_source_doc_id` | INTEGER NULL REFERENCES documents(id). Internal only (never public). Supporting document for that metric |
| `revenue_source_ref`, `sde_source_ref` | TEXT NULL. Internal only. Receipt (document name and source line from `figures.Figure`, `figures.py:15-27`) and retrieval date |
| `revenue_verbatim`, `sde_verbatim` | TEXT NULL. Internal only. Verbatim supporting excerpt |
| `revenue_derivation`, `sde_derivation` | TEXT NULL. Internal only. Required written derivation for an `ESTIMATE` |
| `is_synthetic` | INTEGER NOT NULL CHECK in (0,1) |
| `content_hash` | TEXT NOT NULL. SHA-256 over the canonical serialization of every field above that is public, plus the hash algorithm version |
| `created_by` | INTEGER NOT NULL REFERENCES users(id) |
| `created_at` | TEXT NOT NULL |

Constraints: each amount and its basis are paired:
`CHECK ((revenue_amount IS NULL) = (revenue_basis IS NULL))`, same for SDE.
A revenue amount of `0` is a real zero and is only valid with an explicit
basis; it can never be produced by a missing value.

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

### `listing_seller_approvals` (seller consent; owner of consent)

| Column | Type / constraint |
|---|---|
| `id` | INTEGER PRIMARY KEY |
| `listing_id`, `revision` | NOT NULL; FK to `listing_revisions(listing_id, revision)` |
| `content_hash` | TEXT NOT NULL. Must equal the revision's hash at insert time |
| `user_id` | INTEGER NOT NULL REFERENCES users(id). Must be an `owner` whose `client_id` equals the listing's `client_id` (enforced in the data layer, tested) |
| `statement_version` | TEXT NOT NULL. Id of the consent wording shown (wording is an open decision, 12) |
| `decision` | TEXT NOT NULL CHECK in (`approve`,`decline`) |
| `created_at` | TEXT NOT NULL |
| `revoked_at`, `revoked_by`, `revoke_reason` | nullable. Set on withdrawal or invalidation; row is never deleted |

### `listing_staff_approvals` (staff review; owner of staff approval)

Same shape as seller approvals, with `user_id` a `staff` user,
`checklist_json` (what was checked: blind check clean, figures match
provenance, SYNTHETIC mark, no confidential field), and
a non-author rule: the reviewer must differ from `created_by` of **the
exact approved revision** (`listing_revisions.created_by` for
`(listing_id, revision)`), not from the listing creator. Example: A creates
the listing, B authors revision 2; B must not approve revision 2 (A may,
as long as A did not author that revision). Enforced by a `BEFORE INSERT`
trigger on this table (see "Integrity hardening").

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
- Staff approval insert: `users.active = 1`, `users.role = 'staff'` and `user_id` differs from
  `listing_revisions.created_by` for the exact revision, with the same
  revision/hash match.
- `listings` update to `status = 'published'` / `published_revision = N`:
  abort unless N equals `current_revision`, a seller approval (decision
  `approve`) and a staff approval both exist for `(listing_id, N)` with
  `revoked_at IS NULL` and hash equal to the revision's hash, the seller
  approver is still an owner of `listings.client_id`, the staff approver is
  still a staff user and not the revision author, both approvers have
  `users.active = 1`, and the listing is not
  `withdrawn`.
- Approval rows: no DELETE; UPDATE only to set `revoked_*`.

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
as above; both approvers have `users.active = 1`; the staff approver is not
that revision's author; and the revision
satisfies the provenance predicates. If any term fails the listing is not
served (404) and a `listing_events` row records `invalidate`.

### `listing_events` (append-only audit trail)

`id`, `listing_id`, `revision` NULL, `actor_user_id` NULL, `actor_role`,
`action` (e.g. `create`, `revise`, `submit`, `seller_approve`,
`seller_decline`, `staff_approve`, `publish`, `unpublish`, `withdraw`,
`invalidate`, `public_view_denied`), `detail` TEXT (ids and hashes only,
**never** field text or financial amounts), `created_at`.
Events complement `access_log` (`store.py:201-205`); they do not replace it.

### Record ownership (additions for `records-architecture.md`, deferred)

| Record | Home |
|---|---|
| Listing identity and state | `listings` |
| Public listing text and figures | `listing_revisions` |
| Seller consent | `listing_seller_approvals` |
| Staff approval | `listing_staff_approvals` |
| Listing history | `listing_events` |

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
```

Order of seller and staff approvals is not fixed by the data model; the
diagram shows the default workflow. The publish gate (below) is what
matters.

| Transition | Who | Preconditions |
|---|---|---|
| create (`draft`) | staff | room exists; not automatic; revision 1 written; `is_synthetic` copied |
| revise | staff (or seller edits proposed by request) | writes revision N+1; **voids all approvals on earlier revisions**; status to `draft` (or `awaiting_seller` if resubmitted); if previously `published`, public view is removed immediately |
| submit | staff | revision passes `blind_check` with no leaks; required fields set |
| seller_approve | owner of that room | approval row names the **current revision and hash**; wording `statement_version` shown |
| staff_approve | staff, different person from revision author | seller approval for the same revision and hash exists and is not revoked |
| publish | staff | gate: current revision has a non-revoked seller approval AND non-revoked staff approval, both with hash equal to the revision hash, `is_synthetic` consistent, listing not withdrawn |
| unpublish | staff | `published_revision` set to NULL; approvals kept |
| withdraw | staff, or owner of that room | status `withdrawn`; approvals revoked; `published_revision` NULL; terminal. Withdrawal removes visibility in the same transaction |

Every transition runs in one transaction that also inserts a
`listing_events` row. Illegal transitions raise and write nothing.

### Invalidation rules

- Any new revision revokes all approvals for older revisions (the hash no
  longer matches). Public projection reads only `published_revision`, and
  `publish` re-checks the gate at read time as defense in depth: if either
  approval row is revoked or its hash differs, the listing is not served.
- Seller withdrawal or decline revokes the seller approval, which also
  unpublishes. Public removal applies to future server responses only
  (see section 8); copies a visitor already received cannot be recalled.
- Changes to the source room (documents, profile, add-backs) never alter a
  listing. They may set an internal "source changed since snapshot" flag
  for staff, but do not unpublish or alter public text on their own. Whether
  staff must re-approve after a source change is an open decision (12).

## 5. Authorization (existing roles only)

No change to authentication or `auth.py` rules is proposed. All routes use
the existing `@access(...)` decorator and are covered by the route walk.

| Action | Declaration | Notes |
|---|---|---|
| Create/revise/submit/publish/unpublish | `@access("staff")` | Staff MFA rules already apply. Publish and staff approve use `@fresh_required` |
| Staff approve | `@access("staff")` | Reviewer must not be the revision author (data layer) |
| Seller approve/decline/withdraw | `@access("owner")` | Looks up the listing by `public_id`, then checks `listing.client_id == user.client_id`; otherwise 404 (not 403, to avoid confirming existence). Blocked while staff "View as client" (read-only GET only, `auth.py` CSRF/view-as rules) |
| Public read | `@access("public")` | Only the projection in section 8 |

`staff_or_admin` (`tools/intake/prospects.py:98-182`) is not used; admin
access to listings is out of scope.

A staff member can never record a seller approval on a seller's behalf.
Verbal or emailed consent is **not** modeled. If the business wants staff
to attach off-platform consent, that is an open decision (12), and it would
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
  Otherwise `sde_amount`, `sde_basis` and its provenance are NULL
  ("not available"). Rejected adjustments do not block. Staff may still
  publish revenue with SDE unknown. The stored SDE is the derived
  `sde` value from the same run, never recomputed by listing code.
- The code must not use `adjust.sde_by_year`'s `or 0` result
  (`adjust.py:217-218`) as a figure without that predicate. A test pins this.
- `revenue_basis`/`sde_basis` is `actual` only for figures that tie to
  source documents and carry validated provenance; anything modeled or
  valuation-derived is `ESTIMATE` with a written derivation and is displayed
  with that word. Synthetic listings also display SYNTHETIC.
- No price, valuation range or multiple is public in v1. The internal
  flat-fee figure is never shown. Public pricing text stays as in
  `docs/PRODUCT_VISION.md`.
- Search/filter (P2 in PR #7) is out of scope; when added, listings with
  NULL amounts are excluded from range filters and never treated as 0.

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
`employee_band`, `revenue_amount`, `revenue_year`, `revenue_basis`,
`sde_amount`, `sde_year`, `sde_basis`, `is_synthetic` (rendered as the
word SYNTHETIC), and the fixed disclosures (no assurance, not advice,
estimates labeled).

Never output: `client_id`, `clients.name`, `uid`, document or owner file
names, ids or text, profile free text not copied into the revision,
internal notes and messages, owner/employee/customer names, exact
address, add-back lines, any `*_source_doc_id`, `*_source_ref`, `*_verbatim`
or `*_derivation` provenance column, approver identities,
`content_hash`, event details, `created_by`, `status` other than
"published" (non-published listings return 404, not a "withdrawn" page).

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
   `actual`; SDE NULL (add-backs not reviewed). Public output shows
   revenue with "SYNTHETIC" and "SDE: not available". Not zero.
2. **SYNTHETIC HVAC, region Southeast.** revenue NULL, SDE 180,000
   `ESTIMATE`, with its derivation recorded in the internal
   `sde_derivation`. Public output shows revenue as unknown and SDE
   with the word ESTIMATE.
3. **SYNTHETIC listing edited after approval.** revision 2 voids both
   approvals; listing leaves `published`; public URL returns 404 until
   re-approved on revision 2's hash.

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
- Staff cannot record a seller approval; non-author reviewer rule holds.
- Staff reviewer cannot approve their own revision.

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
- NULL revenue/SDE renders as unknown ("not available"), never 0 and never
  "$0".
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
- Publish rejected when the seller approver no longer owns the room or the
  approver role changed after approval; a published listing then stops
  being served at read time.

Caching
- Warm-cache scenario: request the public detail and list (response has
  `Cache-Control: no-store`), then edit, withdraw and unpublish in turn;
  the next public request returns 404 or the new content each time, with
  no stale body.

Data and migration
- v6 to v7 upgrade creates empty tables, passes `foreign_key_check`, and
  v6 code refuses a v7 file.
- Revision rows cannot be updated or deleted (trigger test).
- Approval rows are never deleted; revocation sets `revoked_at`.

Browser/UI (when UI exists): desktop and phone screenshots, keyboard
operation of the approval controls; report if the browser test skips.

## 12. Open decisions (human, not invented here)

1. Exact seller consent wording, who may give it for an entity (owner vs
   authorized signer), and whether it needs counsel review. No legal text
   is written in this document.
2. Relationship to NDA: is an `engagements` NDA date a prerequisite for
   publish, or independent?
3. Location granularity (state, metro, or region) and revenue display
   (exact, band, or hidden).
4. Whether price or valuation ranges may ever be public. Default: no.
5. Whether a source-room change after approval forces re-approval.
6. Whether an owner can propose edits, or only staff edit text and the owner
   approves or declines.
7. Whether a single staff member may be both author and approver in a very
   small team (default here: no) and whether MFA or `fresh_required` is
   required for publish.
8. Retention of approvals, events and withdrawn revisions.
9. Whether to attach off-platform consent (see 5) and how to label it.
10. Whether any real (non-SYNTHETIC) listing is permitted before PR #7's
    audit findings and PR #10 are merged.
11. Whether a later immediate-invalidation public cache is ever wanted
    (default: `no-store` only).

## 13. Out of scope

Buyer accounts, inquiries, search and filters, payments, broker
integrations, email, data migration of existing rooms, any change to
pricing, authentication or financial calculations, and any production
publication.

## 14. Stop point

After human review of this document: approve, change or reject the schema
and the decisions in section 12. Implementation is a separate scoped PR.
