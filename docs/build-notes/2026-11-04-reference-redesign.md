# Redesign from visual references (Nov 4, 2026)

**Branch:** `redesign-references` from `main` at 268b359. Presentation and wording only: no change to
routes, calculations, data, deployment or authentication.

## How the references were used
All four screenshots opened. Nothing was copied: no text, branding, photographs or assets.
- **Optas Capital:** large, light serif headline with one italic phrase; thin rules; quiet section labels.
- **Saltus:** warm ground and comfortable reading rhythm, applied to the owner portal.
- **Datasite:** persistent numbered tree and one-line rows with metadata in aligned columns, at a
  smaller scale with readable text and far fewer controls.
- **Pilot:** headline, one explanation, a clear contact action, and a quiet demo link beneath it.

## What changed
- **Public:** the opening sets the headline beside a compact, live FY2024 Exhibit A; the page is numbered
  1–6 on thin rules (what we check, Exhibit A, deliverables 3.1–3.5, process 4.1–4.5, pricing, inquiry),
  with disclosures in an ink footer. The demo link says "sign-in required" in its own label.
- **Staff:** warm off-white navigation with a tree guide under Documents. The register gains Type and
  Added by columns, so most rows are one line. "Added by" hides below 1280px. Time & economics' empty
  state links to the log form.
- **Owner:** warm background, 18px text, serif headings, a "Your next step" label on the first action,
  softer 6px sheets, and "Released by Tieout" on reports.

## Defects found while inspecting
- At 18px the hidden skip link stuck out past its offset as a blue sliver.
- Staff pages never loaded the regular serif weight, so the buyer summary's body rendered bold.
- The staff header search shrank to "Search thi" at 1024px.

## Checks (actual results)
- `pytest tools/tests -q`: 88 passed, 4 skipped (3 Pruitt files, 1 Playwright absent).
- `test_browser.py` with Playwright and Chrome: 1 passed. flake8 blocking check: 0.
- Scripted Chrome audit of 4 public, 19 staff and 8 owner pages at 1440, 1024, 768, 720 and 390px: no page
  overflow, no unreachable controls, no console errors beyond the intended 404.
- 44 scripted behavior checks passed.
- Contrast calculated for 12 main color pairs on the new backgrounds: all pass.

## Limitations
- 200% zoom was emulated with a 720px viewport, not the browser's zoom control.
- No screen reader was used, and no full-page contrast scanner was run.
- The buyer summary's internal footer says "Figures are unaudited"; unchanged, since it isn't public copy.

## Open decision
$3,500 still appears when signed in: `templates/time.html` (Fee (standard), read from the model) and
`templates/about.html` (Fee placeholder).
