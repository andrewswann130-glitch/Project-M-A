# Issue #21 Independent Review: PR #20 Marketplace Architecture

Date: 2026-11-09  
Reviewer: Codex (`@codex[agent]`)  
Scope reviewed:
- Issue #17 requirements
- PR #18 original design (`docs/specs/issue-17-business-listings.md`)
- PR #20 revised design (`docs/specs/issue-17-business-listings.md`, head `9ba7e649`)
- Current Flask/SQLite implementation assumptions in `tools/intake/`

## Summary Verdict

PR #20 is a materially stronger design than PR #18 and addresses the five requested revisions.  
The design is **not ready for implementation yet** because one high-severity control gap and multiple medium-severity readiness gaps remain.

## Findings

### High

1. Synthetic self-approval trust boundary relies on a spoofable room marker.  
Classification: `verified issue`  
Why it matters: PR #20 allows self-approval when `listings.is_synthetic = 1`, and that value can be set when `clients.is_synthetic = 1` ([docs/specs/issue-17-business-listings.md](/home/runner/work/Project-M-A/Project-M-A/docs/specs/issue-17-business-listings.md) reference from PR #20 lines 120, 258-273, 847-863). Current code derives `clients.is_synthetic` from a room-name substring match (`"synthetic" in name.lower()`), not from an authenticated certification process ([tools/intake/store.py](/home/runner/work/Project-M-A/Project-M-A/tools/intake/store.py#L208)). A mislabeled or intentionally named room could satisfy the weaker self-approval path intended only for synthetic test data.  
Recommended change:
- Add a separate immutable, staff-controlled synthetic certification flag that is independent of room naming.
- Require fresh-auth staff action and event logging to set that certification.
- Gate self-approval on that certification only, and keep real listings blocked unless explicitly enabled by policy.

### Medium

1. Evidence-drift detection is acknowledged as incomplete between hook coverage and manual recheck.  
Classification: `verified issue`  
Why it matters: PR #20 states that source-change paths without hooks are undetected until a staff recheck ([docs/specs/issue-17-business-listings.md](/home/runner/work/Project-M-A/Project-M-A/docs/specs/issue-17-business-listings.md) reference from PR #20 lines 468-476). That creates windows where stale or unsupported claims can remain visible.  
Recommended change:
- Define mandatory periodic recheck for all published listings (`last_rechecked_at` + max age).
- Auto-transition to `review_required` if the recheck SLA is exceeded.
- Require explicit test coverage that every source-changing write path triggers detection.

2. Public read endpoints intentionally avoid all persistent writes, leaving abuse control unresolved.  
Classification: `verified issue`  
Why it matters: PR #20 requires zero writes for public reads and rejected requests ([docs/specs/issue-17-business-listings.md](/home/runner/work/Project-M-A/Project-M-A/docs/specs/issue-17-business-listings.md) reference from PR #20 lines 595-615, 810-816), while also leaving public-route throttling as an open decision (lines 864-866). This protects write-amplification, but it leaves high-rate enumeration and read-load abuse under-specified.  
Recommended change:
- Make non-persistent edge or in-memory rate limiting mandatory in the design (not optional).
- Add a concrete minimum control (for example per-IP token bucket and burst cap).
- Add load-abuse tests as non-functional acceptance criteria.

3. Real-listing workflow is blocked by unresolved policy decisions but implementation readiness is still implied for Phase 1.  
Classification: `verified issue`  
Why it matters: PR #20 explicitly has no `real` consent statement (lines 215-219), and several governance controls remain open (lines 826-866), including whether real listings are in scope at all (lines 854-857). This can cause implementation drift if teams interpret “ready for implementation” as full Issue #17 readiness rather than synthetic-only pilot readiness.  
Recommended change:
- Add an explicit “implementation gate” section: `synthetic-only` scope with hard prohibition on real listing creation.
- Require a follow-up approval issue/PR that closes 12.1, 12.10, and 12.12 before any real listing path is coded.

### Low

1. Open-flag uniqueness by metric can collapse concurrent reasons into one active flag record.  
Classification: `hypothetical risk`  
Why it matters: PR #20 proposes at most one open flag per `(listing_id, revision, metric)` (lines 318-320). If multiple independent failures occur before resolution, some diagnostic context may be overwritten or deferred to event detail instead of first-class structured fields.  
Recommended change:
- Keep idempotency guard, but allow multiple open reasons per metric or add a normalized child table for reasons.
- Preserve all reason codes in queryable form without depending on free-text `detail`.

## Areas That Are Strong

- Separation of listing snapshots from private room records and explicit public allowlist are robust and align with confidentiality goals (PR #20 lines 82-87, 564-591).
- Approval immutability and write-once revocation metadata are significantly improved from PR #18 (PR #20 lines 275-301).
- Read-time predicate checks for role/activity drift after publish are strong defense-in-depth in SQLite constraints context (PR #20 lines 355-373).
- Migration approach remains additive and consistent with current SQLite upgrade style (`portal_db.migrate`) ([tools/intake/portal_db.py](/home/runner/work/Project-M-A/Project-M-A/tools/intake/portal_db.py#L305)).

## PR #18 to PR #20 Revision Check

Requested revision status against issue comment on #17:
1. Synthetic self-approval with real-listing independence requirement: addressed, but trust boundary still weak.
2. Exact/range/hidden financial disclosure tied to seller-approved representation: addressed.
3. Synthetic consent wording, not legally sufficient for real sellers: addressed.
4. Handling material financial evidence change and de-publication: addressed, but hook coverage gap remains.
5. Approval immutability vs revocation metadata and bounded writes: addressed.

## Implementation Readiness Decision

Decision: **Not ready for implementation as-is.**

Minimum changes before implementation:
1. Close synthetic-marker trust boundary (high severity).
2. Convert drift-detection and public-abuse controls from open choices to explicit required controls.
3. Add an unambiguous synthetic-only gate until real-consent and real-listing policy decisions are approved.
