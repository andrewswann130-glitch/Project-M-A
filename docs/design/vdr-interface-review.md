# VDR interface proposal — November 13, 2026

This proposal replaces the released editorial design across the public site, staff data room and owner portal. It is on `codex/vdr-marketplace-interface`, based on main `6014c42`; it is not a deployment. Human approval of this new result is required before merge or release. The separate real-client settings PR is untouched.

## What changed

The public homepage starts with the approved, moderately sized headline and then the actual computed SYNTHETIC tie-out, rather than a decorative folio. The marketplace uses compact approved-summary cards, comparable disclosed metrics, visible browse controls and expandable financial filters. An empty catalog and filters with no matches have distinct explanations.

The staff document workspace groups the existing classification folders, index toolbar, source files and activity/checklist links in one working surface. A document opens as clearly labeled redacted text with metadata, filing details and activity beside it. Filename/status filters and index location survive preview, adjacent navigation and return. Text-size controls report their actual size and stop at their supported bounds.

The owner portal has a persistent workspace frame, one next-action queue, current document statuses and actually released reports. Received files have a compact register with processing, year, version, sent date and existing actions. Upload guidance is separate from the form. Staff requests retain explicit internal references and owner-visible wording; on phones each request becomes a readable entry with its controls in reach. Financial tables keep their existing source links, exceptions and unknowns.

Shared tokens use Inter, white surfaces, slate text, blue actions and four-pixel corners. Superseded public/marketplace composition rules were removed rather than stacked as a second theme. The existing brand mark remains.

## Official references

See the [reference board](reference-board.md) for the actual official Firmex document-index/viewer images and Acquire browse/filter image, exact links, observations and capability boundaries. Those third-party pictures are not application assets. The captures below are actual rendered Tieout pages using disposable SYNTHETIC data. The [interactive gallery](review-gallery.html) compares them with desktop/phone selectors when opened locally with its screenshot folders.

## Before and after

Each link opens the full screenshot. Desktop is 1440px; phone is 390px. Baseline images come from main before any UI writes. After images show this proposal. The additional after views show real empty, report/release and document states, not generated mockups.

| Screen | Before desktop | After desktop | Before phone | After phone |
| --- | --- | --- | --- | --- |
| Public home | [Before](screens/vdr-before/before-home-1440.png) | [After](screens/vdr-after/after-home-1440.png) | [Before](screens/vdr-before/before-home-390.png) | [After](screens/vdr-after/after-home-390.png) |
| Marketplace results | [Before](screens/vdr-before/before-marketplace-search-1440.png) | [After](screens/vdr-after/after-marketplace-search-1440.png) | [Before](screens/vdr-before/before-marketplace-search-390.png) | [After](screens/vdr-after/after-marketplace-search-390.png) |
| Listing detail | [Before](screens/vdr-before/before-marketplace-detail-1440.png) | [After](screens/vdr-after/after-marketplace-detail-1440.png) | [Before](screens/vdr-before/before-marketplace-detail-390.png) | [After](screens/vdr-after/after-marketplace-detail-390.png) |
| Staff document index | [Before](screens/vdr-before/before-staff-documents-1440.png) | [After](screens/vdr-after/after-staff-documents-1440.png) | [Before](screens/vdr-before/before-staff-documents-390.png) | [After](screens/vdr-after/after-staff-documents-390.png) |
| Redacted-text viewer | [Before](screens/vdr-before/before-staff-viewer-1440.png) | [After](screens/vdr-after/after-staff-viewer-1440.png) | [Before](screens/vdr-before/before-staff-viewer-390.png) | [After](screens/vdr-after/after-staff-viewer-390.png) |
| Financial tie-out | [Before](screens/vdr-before/before-staff-numbers-1440.png) | [After](screens/vdr-after/after-staff-numbers-1440.png) | [Before](screens/vdr-before/before-staff-numbers-390.png) | [After](screens/vdr-after/after-staff-numbers-390.png) |
| Staff requests | [Before](screens/vdr-before/before-staff-requests-1440.png) | [After](screens/vdr-after/after-staff-requests-1440.png) | [Before](screens/vdr-before/before-staff-requests-390.png) | [After](screens/vdr-after/after-staff-requests-390.png) |
| Owner home | [Before](screens/vdr-before/before-owner-home-1440.png) | [After](screens/vdr-after/after-owner-home-1440.png) | [Before](screens/vdr-before/before-owner-home-390.png) | [After](screens/vdr-after/after-owner-home-390.png) |
| Owner upload | [Before](screens/vdr-before/before-owner-upload-1440.png) | [After](screens/vdr-after/after-owner-upload-1440.png) | [Before](screens/vdr-before/before-owner-upload-390.png) | [After](screens/vdr-after/after-owner-upload-390.png) |
| Unpublished marketplace | Not captured | [After](screens/vdr-after/after-marketplace-unpublished-1440.png) | Not captured | [After](screens/vdr-after/after-marketplace-unpublished-390.png) |
| Staff releases | Not captured | [After](screens/vdr-after/after-staff-releases-1440.png) | Not captured | [After](screens/vdr-after/after-staff-releases-390.png) |
| Owner documents | Not captured | [After](screens/vdr-after/after-owner-documents-1440.png) | Not captured | [After](screens/vdr-after/after-owner-documents-390.png) |
| Owner questions | Not captured | [After](screens/vdr-after/after-owner-questions-1440.png) | Not captured | [After](screens/vdr-after/after-owner-questions-390.png) |
| Owner reports | Not captured | [After](screens/vdr-after/after-owner-reports-1440.png) | Not captured | [After](screens/vdr-after/after-owner-reports-390.png) |

Fixture note: the after captures include a report released through the existing staff HTTP route to demonstrate the populated owner view. The different report count is test setup, not a new release feature. The four marketplace examples were certified/approved through the existing isolated demo fixture. No live seed, publish or seller-data access occurred.

## Validation

- Blocking application lint passed with the local `.venv` dependency folder excluded. CI runs the unchanged blocking check on the repository checkout.
- All 29 shared-token/font checks passed, including text/action contrast and visible form borders.
- The authoritative capture checked 14 real screens at 1440, 1280, 1024, 768 and 390px: 70 views, 28 after screenshots, no page overflow, unreachable/unlabeled controls or JavaScript errors. Home alone was refreshed at the same five widths after restoring the approved licensed-partner qualifier. Its strengthened browser check passed.
- Print-mode viewer text remained visible, with 829 characters and a dark computed text color. This is browser print-mode inspection, not a physical printer test.
- Thirteen new checks passed across focused required-Chrome and HTTP runs. They cover allowlisted return contexts, long filename queries, keyboard/text controls, no-JavaScript filtering/back navigation, empty/single/multiple records, distinct catalog empty states and an accepted 166-character owner-upload filename.
- The full synthetic client account journey passed after checking replacement reason and version within the matching file's new table row. Upload, replacement/history, questions, explicit release and withdrawal, password/email/MFA recovery and read-only owner previews retain their existing regression coverage.

The final combined current-source verification passed **16 tests in 74.12 seconds**: all 13 new interface checks, the full client journey, the strengthened public-home check and the marketplace browser journey. Browser verification was required and used local Chrome. The earlier Windows full sweep completed **571 passed, 3 failed, 4 skipped in 675.24 seconds**; its failures were the two former-layout test assumptions and the over-limit filename fixture already collected before correction. All three corrected cases are included in the final passing combined run. The four skips are one optional Streamlit check (not installed) and three absent Pruitt practice-file checks, not skipped browser verification. Final GitHub/Linux status is reported in the PR checks, rather than inferred from the Windows run.

## Corrections and evidence retained

The initial public targeted run caught a missing literal Exhibit A label; the label was restored and all 13 targeted checks passed. Owner layout QA reproduced a long-name flash overflow and onboarding-label overlap; both were corrected. The accepted-upload regression initially used a 185-character filename beyond the existing 180-character name limit; it was corrected to 166 characters without changing upload validation. The previous account-journey assertion expected the inline phrase “version 2”; the redesigned register puts the version in a labeled column, so the assertion now checks version 2 and the replacement reason on the same file row. The marketplace browser test now targets the named Search button because the native advanced-filter panel has its own submit action. Behavioral assertions, CSRF and access checks were preserved. Failure screenshots/logs remain in local test artifacts; they were not discarded to manufacture a pass.

## Preserved behavior and limitations

No authentication/access policy, schema, financial calculation, fee amount, live setting, subscription or secret was changed. Default-deny access, owner boundaries, NDA/CSRF/MFA/fresh-auth gates, read-only View as client, original protection, redaction, watermarking, exact/range/hidden disclosure, certification and explicit release/publication/withdrawal controls remain. Canonical records and contributor history are preserved.

The approved headline, readiness-check action, quoted engagement fee and model-derived 2% sale fee remain; the approved licensed-partner qualifier is explicit. Unknown figures remain unknown. SYNTHETIC/ESTIMATE labels, source/extraction notes and no-assurance/advice disclosures remain.

The viewer supports extracted redacted text and protected original downloads, not native in-browser PDF/spreadsheet pages or annotations. Folders are existing document classifications. Marketplace publication remains SYNTHETIC-only; there are no new prices, saved searches, offers, verified buyers or access-request flows. The wide public financial schedule intentionally scrolls inside its labeled region on phones. No screen-reader audit or real email/backup/restore/delivery verification is claimed. Real-client configuration and rollout are separate work.

Approval of the previous November 13 release does not authorize this proposal. Nothing from this branch is merged or deployed by this task.
