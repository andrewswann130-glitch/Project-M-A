# VDR and marketplace reference board

## Current proposal: November 13, 2026

The previous release used an editorial folio, oversized headings, paper colors and red annotations. This proposal replaces that composition across the actual public, staff and owner interfaces. It is a development proposal requiring human approval before release.

The working product leads: a document index and reading area for staff, a compact catalog for approved public listings, and the next actionable task for owners. Inter, white surfaces, slate text, a blue action color, four-pixel corners and quiet rules connect the three surfaces. Status words and semantic colors retain their meaning. There are no new libraries or services.

## Official product references inspected

These are observations from actual official UI images and guides, not claims that Tieout implements every feature in another product. No vendor branding, example businesses, assets, wording or complete layout was copied into the application.

| Reference and actual UI | Specific observation | Application to Tieout | Capability boundary |
| --- | --- | --- | --- |
| [Firmex document index guide](https://support.firmex.com/hc/en-us/articles/204467578-Reviewing-documents-efficiently), [official index image](https://support.firmex.com/hc/article_attachments/28523252179099) | Persistent directory at left; a working document table in the main area; search and actions close to that table | Preserve the existing classification folders; give the document index its own toolbar, table and activity/checklist navigation | Folders remain classifications, not a new file-storage system. Local filtering is explicitly by filename; the separate room search covers names and extracted redacted text |
| [Firmex Viewer guide](https://support.firmex.com/hc/en-us/articles/6952961410331-Firmex-Viewer-View-Documents-Online), [official viewer image](https://support.firmex.com/hc/article_attachments/35027193332379) | The readable document dominates; metadata sits beside it; viewing controls have a clear place | Dedicated redacted-text reading area, compact text-size and previous/next controls, adjacent metadata and filing history | Tieout renders extracted redacted text, not an in-browser PDF or spreadsheet. Retained originals use the existing protected download route. No imitation page thumbnails or invented PDF controls |
| [Acquire search guide](https://help.acquire.com/how-do-i-use-the-search-filters), [official filter image](https://help.acquire.com/hs-fs/hubfs/search-filters.png?height=350&name=search-filters.png&width=670) | Browse results use compact listings and disclosed metrics; detailed filters are progressively revealed | Public cards from the safe projection, obvious search/industry/region/sort and a native financial-filter disclosure | Only the existing revenue and SDE filters. No asking prices, saved searches, offers, buyer verification or request-access workflows |

Vendor screenshots are reference material, not committed application assets. Local review copies came from the official images linked above. Before/after captures of Tieout use isolated SYNTHETIC fixtures; no production listings were created for presentation.

## Actual route map

| Surface | Existing routes | Structure |
| --- | --- | --- |
| Public | `/`, `/marketplace`, `/marketplace/<public-id>`, `/sample-report` | Compact service introduction, source-derived synthetic example, listing catalog and disclosure details |
| Staff | `/demo`, `/demo/c/<room-uid>`, `/demo/c/<room-uid>/doc/<id>` | Room selection, persistent room navigation, grouped index, readable redacted text and inspector |
| Staff analysis and communication | Room `/numbers`, `/requests`, `/releases` | Source-linked financial schedules; internal references distinct from explicitly sent owner wording; explicit release controls |
| Owner | `/portal`, `/portal/documents`, `/portal/upload`, `/portal/questions`, `/portal/reports` | Current room and next action, received records, upload/replacement, replies and actually released reports |

## Behavior and boundaries

The approved headline and readiness-check action, quoted engagement fee, model-derived sale percentage, evidence-derived figures, SYNTHETIC/ESTIMATE labels, truthful unknowns and legal disclosures remain. Existing account, MFA, CSRF, room isolation, NDA, upload, replacement, autosave/import, read-only View as client, original-download, redaction, watermark, certification, publication and release rules are unchanged.

Two small presentation behaviors support the new structure:

- Filename/status filters and the chosen index carry through a document and back, including adjacent-document navigation. Return destinations are built from allowlisted fields and the authorized current room; arbitrary return URLs are not accepted.
- Marketplace detail links retain supported search filters. An unpublished catalog is distinguished from a populated catalog whose filters return no results. Both use the same safe visibility and drift checks as the existing public projection.

There is no new database, schema, authentication policy, publication flow or financial calculation. A polished interface does not establish real-client readiness or live email, backup, restore or delivery verification. The separate real-client settings work remains outside this PR.

## Evidence

See [the implementation review](vdr-interface-review.md) for actual validation results, screen captures, limitations and release status. Screenshots are rendered software, not generated mockups. The earlier editorial design remains available in repository history.
