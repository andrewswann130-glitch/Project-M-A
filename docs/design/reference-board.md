# Reference board: document workspace redesign

Screenshots of the three reference sites were studied on 2026-11-05 at 1440px. They aren't committed, because they're other companies' material. Principles only: no branding, wording, logos, assets or whole layouts were taken.

| Reference | What was observed | What Tieout does with the principle | What was deliberately not used |
|---|---|---|---|
| [Ramp](https://ramp.com/) | One very large left-aligned headline in a tight sans, with the action directly below and the product following at once | Home opens with the approved sentence set large, then goes straight to a working sheet | Dotted backgrounds, live counters, the yellow accent, email capture in the hero |
| [Ramp](https://ramp.com/) | The product shown as a real ruled interface with plain rows | Exhibit A is real synthetic data in a ruled table, not an illustration | Rounded tiles of partner logos, floating fragments |
| [Linear](https://linear.app/homepage) | Compact navigation; left rail with quiet section labels and a clear current item; low-contrast chrome so content leads | Staff header at 52px and a white rail with one cobalt current item; section labels in plain sentence case | The dark theme, marketing glows |
| [Linear](https://linear.app/homepage) | A property list beside the main content | The owner's home: the next action in the main column, where things stand in a side column | Their issue model or density |
| [Mercury](https://mercury.com/business-banking) | Financial figures in generous rows, one primary figure, aligned amounts, little decoration | Tabular numerals right-aligned in every schedule; the one difference is the only large figure on the sheet | Lavender gradients, centered hero, pill buttons |
| [Mercury](https://mercury.com/business-banking) | A short plain list beside a product panel, rather than three cards | "What you receive" is a numbered contents list beside a report page; fees are a schedule, not cards | Their arrows and illustrations |

## The Tieout system

- **Motif:** two records, offset, tied by one cobalt line (`templates/_brand.html`). It says what the company does: line up records and reconcile the difference. The same idea sets the "difference" and "resolution" columns on the home page.
- **Color:** white surfaces, graphite text and rules, cool neutral ground, one cobalt `#1f4fd8` for actions and current location. Green, amber and red carry status only. SYNTHETIC is a graphite label, so it can't be mistaken for decoration.
- **Type:** Instrument Sans for headlines, tightly set; Inter for text and tabular figures. Both self-hosted (`docs/image-sources.md`), with system fallbacks that a test checks.
- **Shape:** 6px corners, 1px borders where they group something useful, one small offset behind the report page and no other shadows at rest.
- **Tokens and components:** `tools/intake/assets/tieout.css`. Each surface adds layout only: `site.css`, `app.css`, `portal.css`.
