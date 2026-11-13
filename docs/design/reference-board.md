# Reference board and current identity

## November 13 direction: a working record, not a software pitch

Andrew requested a further redesign after the document-workspace release. The current proposal
uses an editorial financial-services composition: paper, ink, a vermilion annotation, small
monospaced indexes and large, plainly set headings. The home page opens with an actual synthetic
record folio, then moves through the work, the package, the process and the fee schedule.
The marketplace is a ruled listing register rather than a grid of interchangeable cards.

The folio's figures come from the same `ex` object as Exhibit A; it contains no hand-entered
financial claims. The page index numbers identify sections, not business results. There are no
new image, font, library or API dependencies, invented clients, logos or testimonials.

Implementation: `templates/landing.html`, `site.html`, `marketplace.html`,
`marketplace_listing.html`; `assets/tieout.css`, `site.css`, `marketplace.css`.
This is a proposal on a development branch until human approval and release.

## Historical reference observations (November 5)

Screenshots of the three reference sites were studied on 2026-11-05 at 1440px. They aren't committed, because they're other companies' material. Principles only: no branding, wording, logos, assets or whole layouts were taken.

| Reference | What was observed | What Tieout does with the principle | What was deliberately not used |
|---|---|---|---|
| [Ramp](https://ramp.com/) | One very large left-aligned headline in a tight sans, with the action directly below and the product following at once | Home opens with the approved sentence set large, then goes straight to a working sheet | Dotted backgrounds, live counters, the yellow accent, email capture in the hero |
| [Ramp](https://ramp.com/) | The product shown as a real ruled interface with plain rows | Exhibit A is real synthetic data in a ruled table, not an illustration | Rounded tiles of partner logos, floating fragments |
| [Linear](https://linear.app/homepage) | Compact navigation; left rail with quiet section labels and a clear current item; low-contrast chrome so content leads | Staff header at 52px and a white rail with one cobalt current item; section labels in plain sentence case | The dark theme, marketing glows |
| [Linear](https://linear.app/homepage) | A property list beside the main content | The owner's home: the next action in the main column, where things stand in a side column | Their issue model or density |
| [Mercury](https://mercury.com/business-banking) | Financial figures in generous rows, one primary figure, aligned amounts, little decoration | Tabular numerals right-aligned in every schedule; the one difference is the only large figure on the sheet | Lavender gradients, centered hero, pill buttons |
| [Mercury](https://mercury.com/business-banking) | A short plain list beside a product panel, rather than three cards | "What you receive" is a numbered contents list beside a report page; fees are a schedule, not cards | Their arrows and illustrations |

## The current Tieout system

- **Motif:** two records, offset, tied by one vermilion line (`templates/_brand.html`). The existing mark is preserved. A file tab and ruled register extend that record motif on the home and marketplace pages.
- **Color:** white document surfaces, ink `#242722`, paper ground `#f4f2ec`, and vermilion `#b53625` for actions and current location. Existing status words and meaning colors remain. SYNTHETIC is a graphite label, so it can't be mistaken for decoration.
- **Type:** Instrument Sans for headlines, tightly set; Inter for text and tabular figures. Both self-hosted (`docs/image-sources.md`), with system fallbacks that a test checks.
- **Shape:** 3px corners, ruled sections, square document edges and a small flat paper offset behind the folio and report page. No floating tiles, gradients or decorative animation.
- **Tokens and components:** `tools/intake/assets/tieout.css`. Each surface adds layout only: `site.css`, `app.css`, `portal.css`.

## Behavior preserved

The approved headline and readiness-check action, dynamic pricing, source-derived figures,
SYNTHETIC labels and disclosures remain. The form keeps its labels, validation, saved responses,
error focus and no-JavaScript submission. Navigation retains keyboard focus and Escape handling;
the service page index and footer retain access to the sample, fee schedule and exhibit.
Marketplace templates consume only the existing safe public projection. No route, publication,
account, permission, database or calculation behavior changes for the redesign.

Shared tokens carry the identity into the staff workspace and owner portal. Their full page
layouts remain the existing working layouts; this first proposal changes the public service
site and marketplace composition. Browser checks and preview evidence must be reported with
the PR, not inferred from this specification.

## Synthetic browser previews (November 13)

These captures show the local candidate, not the deployed website. All figures and listings are SYNTHETIC.

- [Desktop homepage](screens/Tieout-redesign-home-1440-2026-11-13.png)
- [Phone homepage](screens/Tieout-redesign-home-390-2026-11-13.png)
- [Desktop marketplace](screens/Tieout-redesign-marketplace-1440-2026-11-13.png)

Home, search and listing pages were checked at 1440, 768 and 390 pixels, including labeling,
reachable controls and JavaScript errors. The mobile menu, Escape focus and print text were
also checked. These checks do not establish live account flows or real-client readiness.
