# Visual refinement: "a precise, editorial financial workbench" (Nov 4, 2026)

**Branch:** `website-polish` (from `main` at 64a06ff). Committed locally. Not pushed, merged or deployed.

The contrast, label, add-backs and buyer-summary work the brief describes as uncommitted had already
shipped in 64a06ff, so this work starts from there. Presentation, usability and wording only: no
changes to calculations, the database, deployment or authentication.

## What was wrong (seen in the running app, synthetic data)
1. No identity: outside the public site, a generic admin template of identical bordered boxes.
2. The public page repeated evenly spaced sections, and Exhibit A, its strongest material, came third.
3. Sources looked different on the tie-out, add-backs and issues pages.
4. Overview: eight identical boxed buttons, and "oldest sent 0 days ago".
5. Time & economics: three empty tables, and a $3,382 contribution shown like a result.
6. **Functional bug:** on phones, Purge, the request and checklist status controls and activity links
   were cut off inside `overflow:hidden` panels, with no way to reach them.

## The system
- **Ruled sheets:** white panels with a 2px ink top rule and serif titles, replacing uniform boxes.
- **Ledger tables:** an ink rule under the header, hairlines between rows, right-aligned tabular figures.
- **Document numbering:** serif page titles carry their index number; public schedules are numbered 01–05.
- **One evidence treatment:** `.evidence` (monospace, left hairline) wherever text was read from a document.
- **Color discipline:** brass is now only the brand mark and SYNTHETIC labels. Kickers, internal notes
  and owner "please send" dots moved to neutral or the amber state color.
- **Serif figures** in fact strips and the Exhibit's focal number.

## By surface
- **Public:** larger balanced headline; "What we check" beside the action; Exhibit A directly under the
  hero, with its pipeline-derived difference as the focal figure; deliverables, process and pricing as
  numbered schedules beside their titles; the readiness form in the one dark section. On phones each
  Exhibit line stacks, so every figure is visible. The "Who it's for" section is now a line under Pricing.
- **Staff:** overview groups "High-priority issues a buyer will raise" and "Waiting on the team", with
  quiet text actions. Time & economics has labeled fields, an ESTIMATE tag on the modeled economics, a
  "before any logged time" qualifier, "Not yet available" for per-hour, and one useful empty state.
  The empty-room message links to the Client portal invitation.
- **Owner:** same family, larger type; every control at least 44px on phones.
- **Wording:** upload refusal now lists HEIC, which is accepted. Unknown periods read "Not identified".

## Functional bug
The reproduction came first: `tools/tests/test_browser.py` failed against the old CSS at 390 and 768px.
`.flush` panels now scroll instead of clipping. The test runs where Playwright and Chrome are installed
and skips elsewhere, including CI, because neither is a project dependency.

## Checks (actual results)
- `pytest tools/tests -q` in the project environment: **86 passed, 4 skipped**. Skips: 3 need the Pruitt
  practice files, which aren't in the repo; 1 is the browser test (no Playwright there).
- `test_browser.py` in a scratch environment with Playwright and Chrome: **1 passed**.
- flake8 blocking check: 0.
- Scripted Chrome audit of 4 public, 19 staff and 8 owner pages at 1440, 1024, 768, 720 and 390px: no
  page overflow, no unreachable controls, no console errors except the intended 404 on the not-found page.
- 44 scripted behavior checks passed: focus rings, phone menu and drawer (Escape, focus return), register
  filter/sort, long filenames, viewer keys and text size, form and sign-in errors with input kept, time
  logging, an empty room, View as client (including a refused write), autosave (including a simulated
  failed save), upload refusal/acceptance/duplicate, owner touch targets.

## Limitations
- 200% zoom was emulated with a 720px viewport (1440 at 200%), not the browser's zoom control.
- Contrast was calculated from token values for the main combinations in the previous pass; the only
  colors added here are existing tokens. No full-page contrast scanner was run.
- No screen reader was used, and keyboard checks covered the first 12–15 tab stops on three pages.
- Scripted checks ran headless in Chrome only. The harness lives outside the repo.
- Not done, per the brief: duplicate add-back detection.

## Open decisions
- $3,500 is unchanged and still appears when signed in: `templates/time.html` (Fee (standard), read from
  the model) and `templates/about.html` (Fee field placeholder).
- `docs/records-architecture.md` rule 2 says synthetic data never appears in a customer-facing artifact,
  but Exhibit A does so, clearly labeled. Rule 5 says originals are never saved, but the portal stores
  them. Either the document or the behavior should change.
