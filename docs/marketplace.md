# Marketplace (SYNTHETIC practice listings)

A public marketplace for **invented** businesses, built on the existing data room and owner portal. Nothing here
publishes a real seller: every listing needs a staff certification that its room is SYNTHETIC, and the public pages
say so. Real listings need a consent path that does not exist yet (see Limitations).

Code: `tools/intake/listings.py` (rules and queries), `listings_web.py` (routes), `listings_demo.py` (practice data),
templates `marketplace*.html`, `staff_marketplace.html`, `staff_listing.html`, `portal/marketplace.html`.
Tests: `tools/tests/test_listings.py`. Schema v7 is additive; no existing table changes.

## Who does what

1. **Staff** certify a room as SYNTHETIC (recorded with their name; a room name containing "SYNTHETIC" is required but
   is not enough), then write blind text and choose how each figure is shown.
2. **Staff** send the draft to the seller. The **owner** sees exactly what the public would see and approves that
   exact text (their approval is bound to a content hash, so a changed draft needs a new approval).
3. **Staff** approve the same revision. A staff member who wrote it may self-approve only because the room is
   certified SYNTHETIC; the approval records `self_approval`.
4. **Staff** publish. Visibility needs both approvals for the current revision, a live certification and an unchanged
   document set. A listing leaves the marketplace 7 days after its last source recheck.
5. Either side can withdraw; withdrawal is final and takes effect at once. Staff can flag a figure, which takes the
   listing down until it is fixed. Editing saves a new revision and drops the listing back to draft.

## Disclosure

Revenue and SDE are each **exact**, **range** or **hidden**. A figure comes from the room's tie-out (derived, so it is
never re-keyed) or is a SYNTHETIC example typed by staff. A range stores only its two public bounds, never the amount
behind it. Hidden figures never match a filter and sort last. Public pages show only what `listings.public_view`
returns: no client name, contact details, documents, notes, hashes or source amounts.

## Public behaviour

`/marketplace` (search by text, industry, region; minimum/maximum revenue and SDE; sort) and `/marketplace/<id>`.
Unknown, draft, unpublished, withdrawn and malformed ids all return the same 404. Public reads write nothing, are
rate limited, and send `Cache-Control: no-store`, `X-Robots-Tag: noindex` and `Referrer-Policy: no-referrer`.

## Operating it

- `flask seed-listings` creates four invented businesses (demo mode only; idempotent).
- `flask recheck-listings` rechecks every published listing. Run it at least daily or listings lapse after 7 days.

## Limitations and open items

- No scheduler is included; the recheck is a CLI command or a staff action.
- Real (non-synthetic) listings are not supported: that needs a separate seller consent and legal review.
- Results are capped at 100, and the document-drift check runs in Python after the SQL filter.
- The public rate limiter is in memory and per process, so it is not shared between workers.
- The design in PR #24 is not merged; this implements it as scoped in issue #25.
- The hosted demo uses one shared staff login, so "self-approval" there is not independent review.
- No browser screenshots were taken for this change; only server-rendered HTML was exercised by tests.
