# Image and font sources

The local photographs in `tools/intake/assets/images/` are presentation assets, not business evidence. They are used on the landing page, in the clearly marked synthetic demo, and on the marketplace header. The issue supplied these files; source and license details were not included in the repository.

The wordmark and the two-records-and-a-tie motif are original to Tieout, drawn as inline SVG in `tools/intake/templates/_brand.html`.

## Fonts (self-hosted, so pages make no outside font requests)

| File | Font | Source | License |
|---|---|---|---|
| `tools/intake/assets/inter-latin.woff2` | Inter, variable weight, Latin subset | [`@fontsource-variable/inter@5.2.5`](https://www.npmjs.com/package/@fontsource-variable/inter) | SIL Open Font License 1.1 |
| `tools/intake/assets/instrument-sans-latin.woff2` | Instrument Sans, variable weight, Latin subset | [`@fontsource-variable/instrument-sans@5.2.5`](https://www.npmjs.com/package/@fontsource-variable/instrument-sans) | SIL Open Font License 1.1 |

Both packages' LICENSE files state the SIL Open Font License, Version 1.1 (retrieved 2026-11-05). The license allows bundling with software.
