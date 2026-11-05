# Document workspace redesign (2026-11-05)

Replaces the cream, navy, brass and serif identity across the public site, account screens, client portal and staff workspace. System and references: [docs/design/reference-board.md](../design/reference-board.md). Screenshots: `docs/design/screens/`.

## What changed
- **One design system** in `assets/tieout.css`. The surface files hold layout, not their own palettes. Inter and Instrument Sans are self-hosted; the Google Fonts request is gone. The hardware-store photo is removed.
- **Home:** the approved headline, then the real synthetic difference shown as source records, difference and resolution over the full schedule; deliverables as a contents list beside a report page; five process stops; fees as a schedule; team; inquiry form.
- **Client home:** the one next action first, then progress and onboarding, then activity. The same order on a phone.
- **Staff:** light header and rail, one cobalt current item, consistent panels, plain status dots and quieter file-type badges.
- **Account screens:** the same identity; signed-in people no longer get sales navigation around them.

## What didn't change
No routes, schemas, calculations, access rules or authentication. Form fields, autosave, uploads, downloads and releases are the same code. Pricing, disclosures and SYNTHETIC and ESTIMATE labels are intact.

## Limits
- The staff pages are restyled through the shared components, so several keep their previous page structure with 400+ inline spacing rules still in templates. They use the design tokens.
- The Word report and buyer summary downloads weren't redesigned: they're generated documents, not pages.
- Sign-in pages at 200% zoom and the phone layouts were checked by the browser suite and by eye on a sample of pages, not every page by eye at every width.
- A real screen reader hasn't been used.
