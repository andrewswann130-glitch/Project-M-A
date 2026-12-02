# Image and font sources

The wordmark and the two-records-and-a-tie motif are original to Tieout, drawn as inline SVG in `tools/intake/templates/_brand.html`.

## Photographs

Seven stock photographs were added by Luke Noack on 2026-11-30 (commits `d5f909d`, `b58cff6`) for the UI restyle, described in
those commits as Unsplash images. They were resized to 1800px wide for the web on 2026-12-01; the originals remain in git history.
They are served from a fixed allow-list in `tools/intake/assets.py`.

| File in `tools/intake/assets/images/` | Served as | Used on | Source |
|---|---|---|---|
| `landing-storefront.jpg` | `photo-storefront.jpg` | Home page hero | Unsplash (per commit); photographer and URL not yet recorded |
| `hero-tax-review.jpg` | `photo-tax-review.jpg` | Home page, "What you receive" | Unsplash (per commit); photographer and URL not yet recorded |
| `marketplace-night-shop.jpg` | `photo-night-shop.jpg` | Marketplace header | Unsplash (per commit); photographer and URL not yet recorded |
| `landing-handshake.jpg` | `photo-handshake.jpg` | Not used yet | Unsplash (per commit); photographer and URL not yet recorded |
| `demo-shop-owner.jpg` | `photo-shop-owner.jpg` | Not used yet | Unsplash (per commit); photographer and URL not yet recorded |
| `demo-tax-docs.jpg` | `photo-tax-docs.jpg` | Not used yet | Unsplash (per commit); photographer and URL not yet recorded |
| `marketplace-cafe.jpg` | `photo-cafe.jpg` | Not used yet | Unsplash (per commit); photographer and URL not yet recorded |

**To do:** record each photo's Unsplash page URL and photographer here. The Unsplash License allows free commercial use without
attribution, but the source should still be traceable. No photo shows a Tieout team member or a client; the people pictured
are not associated with Tieout, so none is used where it could be read as the team.

## Fonts (self-hosted, so pages make no outside font requests)

| File | Font | Source | License |
|---|---|---|---|
| `tools/intake/assets/inter-latin.woff2` | Inter, variable weight, Latin subset | [`@fontsource-variable/inter@5.2.5`](https://www.npmjs.com/package/@fontsource-variable/inter) | SIL Open Font License 1.1 |
| `tools/intake/assets/instrument-sans-latin.woff2` | Instrument Sans, variable weight, Latin subset | [`@fontsource-variable/instrument-sans@5.2.5`](https://www.npmjs.com/package/@fontsource-variable/instrument-sans) | SIL Open Font License 1.1 |

Both packages' LICENSE files state the SIL Open Font License, Version 1.1 (retrieved 2026-11-05). The license allows bundling with software.
