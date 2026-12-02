# Design system

The single visual standard for every screen this company ships: the public site, the staff
workspace, the owner portal, and anything new. Every UI change must follow this file
(see `CLAUDE.md`).

**Direction.** Modern corporate: a deep navy base, one confident indigo accent, generous
whitespace, Inter with a sharp type scale, borders before shadows, and an 8px spacing grid. The
brief named Accenture, McKinsey, Stripe and Linear as the polish to match. Those sites were not
inspected while writing this file, so nothing here is a claim about how they are built; the
direction comes from the brief and from the tokens already in this repository.

**Where the values live.** `tools/intake/assets/tieout.css` (`:root`) is the one authoritative
home for tokens. This file explains roles and rules; the CSS holds the values. If the two ever
disagree, fix them in the same change. Pages use token names, never raw hex, pixel or shadow
values.

Contrast ratios below were computed with the WCAG 2.x relative-luminance formula on 2026-12-02
and are enforced by `tools/tests/test_design_tokens.py`.

---

## 1. Colors

One base, one accent. Semantic colors carry meaning only and are never decoration.

### Base: navy and neutrals

| Token | Value | Role | Contrast |
|---|---|---|---|
| `--ink` | `#0f2138` | Headings, dark bands, footer | 16.22:1 on white |
| `--ink-2` | `#1c3150` | Raised surfaces inside a dark band | |
| `--ink-3` | `#3d4f6b` | `SYNTHETIC` marks, dark dividers | |
| `--on-ink` | `#ffffff` | Primary text on `--ink` | 16.22:1 |
| `--on-ink-2` | `#c9d3e3` | Secondary text on `--ink` | 10.74:1 |
| `--text` | `#0f2138` | Body text | 16.22:1 on white, 14.99:1 on `--bg` |
| `--text-2` | `#4a5872` | Secondary text, hints | 7.17:1 on white |
| `--text-3` | `#5d6a82` | Tertiary text, metadata. Lightest text allowed | 5.46:1 on white, 5.04:1 on `--bg` |
| `--bg` | `#f4f6fa` | App page background | |
| `--surface` | `#ffffff` | Cards, panels, tables, marketing page background | |
| `--surface-2` | `#f8f9fc` | Quiet bands, table headers, hover fills | |
| `--border` | `#dde3ec` | Card and table borders | Decorative only |
| `--border-2` | `#eaeef4` | Hairlines, row dividers | Decorative only |
| `--control-line` | `#7f8ba0` | Input and control borders | 3.44:1 on white (meets 3:1 for UI) |

### Accent: indigo (the only one)

| Token | Value | Role | Contrast |
|---|---|---|---|
| `--accent` | `#4338ca` | Primary buttons, links, focus ring, selected state | White on it 7.90:1; as text on white 7.90:1 |
| `--accent-2` | `#3529a8` | Hover and pressed | White on it 10.32:1 |
| `--accent-bg` | `#eef0fe` | Selected rows, quiet button hover | |
| `--accent-line` | `#c9cdf8` | Borders on accent-tinted areas | |
| `--accent-on-ink` | `#a5b0ff` | Links and accents on `--ink` bands | 7.92:1 on `--ink` |

`--accent` on `--ink` is only 2.05:1. Never put indigo text on navy; use `--accent-on-ink`.
A filled `--accent` button on navy is fine because its label is white.

The accent is for things a person can act on. Target: roughly 5% of any screen. One primary
button per view.

### Semantic

| Meaning | Text | Background | Border | Text on its background |
|---|---|---|---|---|
| Success | `--ok` `#0b7550` | `--ok-bg` `#e6f6ee` | `--ok-line` `#b6e1cb` | 5.11:1 |
| Warning | `--warn` `#8a5a00` | `--warn-bg` `#fdf4e1` | `--warn-line` `#f0d9a4` | 5.42:1 |
| Error | `--bad` `#b42331` | `--bad-bg` `#fdeced` | `--bad-line` `#f4c3c7` | 5.70:1 |
| Info | `--info` `#3f3bc4` | `--info-bg` `#eef0fe` | `--info-line` `#cbcff7` | Enforced ≥ 4.5:1 |

`--tie` `#0ea371` (with `--tie-bg`) is reserved for the wordmark and the "numbers agree" motif.
It is a brand mark and a fill, not a text color and not a second accent.

Color never carries meaning alone: every status is a word plus a dot or icon.

There is no dark mode. Do not add `prefers-color-scheme` rules until one is designed here first.

---

## 2. Typography

**Inter, one family, for everything.** Self-hosted variable font
(`tools/intake/assets/inter-latin.woff2`, licence in `docs/image-sources.md`). No requests to
outside font services. Monospace (`--mono`, system stack) is for code and verbatim evidence
excerpts only.

| Step | Tokens | Size / line | Weight | Tracking | Use |
|---|---|---|---|---|---|
| Display | `--fs-display` / `--lh-display` | 56 / 60 | 600 | -0.03em | One per marketing page (hero). 40 / 44 below 640px |
| H1 | `--fs-h1` / `--lh-h1` | 40 / 44 | 600 | -0.025em | Page title. 32 / 40 below 640px |
| H2 | `--fs-h2` / `--lh-h2` | 32 / 40 | 600 | -0.02em | Section title. 24 / 32 below 640px |
| H3 | `--fs-h3` / `--lh-h3` | 24 / 32 | 600 | -0.015em | Sub-section, card group title |
| H4 | `--fs-h4` / `--lh-h4` | 18 / 28 | 600 | -0.01em | Card title, panel heading |
| Lead | `--fs-lead` / `--lh-lead` | 18 / 28 | 400 | 0 | Intro paragraph under a title |
| Body | `--fs-body` / `--lh-body` | 16 / 24 | 400 | 0 | Default reading text |
| Small | `--fs-small` / `--lh-small` | 14 / 20 | 400 or 500 | 0 | Labels, table cells, buttons |
| Caption | `--fs-caption` / `--lh-caption` | 12 / 16 | 500 | 0 | Metadata, tags. Overline: 600, uppercase, +0.06em |

Rules:

- Weights in use: 400 (text), 500 (emphasis, labels), 600 (headings, buttons). 700 only in the
  wordmark. Nothing lighter than 400.
- Every line height is a multiple of 4px.
- Reading text is 16px or larger with lines of 60 to 75 characters (`max-width: var(--measure)`).
- Dense working screens (staff workspace, owner portal) may set body to 14 to 15px through
  `--text-size`; nothing readable goes below 12px.
- Headings are sentence case, left-aligned, in `--ink`. No all-caps headings, no gradient text.
- Numbers in tables and figures use tabular figures (`.num` / `.tnum`) and align right.
- Never skip heading levels for size; pick the level for structure and the step for size.

---

## 3. Spacing and layout

**8px grid.** Every margin, padding and gap is a token. 4px and 12px are half-steps for use
inside components only (icon gaps, control padding); layout uses 8 and up.

| Token | Value | Typical use |
|---|---|---|
| `--s1` | 4px | Icon-to-label gap, tight stacks (half-step) |
| `--s2` | 8px | Inline gaps, compact padding |
| `--s3` | 12px | Control padding, notice padding (half-step) |
| `--s4` | 16px | Default gap, phone gutter |
| `--s5` | 24px | Card padding, grid gutter |
| `--s6` | 32px | Between groups inside a section |
| `--s7` | 48px | Between a section's heading and its content; app section spacing |
| `--s8` | 72px | Marketing section spacing on phones |
| `--s9` | 96px | Marketing section spacing on desktop |
| `--s10` | 128px | Hero top and bottom on desktop |

- Content width `--content` (1200px), centered, with a 24px gutter (16px below 640px).
- 12-column grid, 24px gutters, on desktop; one column below 640px.
- Whitespace is the main separator. Before adding a rule, a box or a tint, try more space.
- Sections alternate alignment and structure; not every section is a centered heading over a
  row of cards.
- Controls are 38px tall (`--control-h`); anything tapped on a phone is at least 44px
  (`--touch-h`).

### Shape and depth

| Token | Value | Use |
|---|---|---|
| `--radius` | 8px | Buttons, inputs, tags with corners, notices |
| `--radius-panel` | 12px | Cards, panels, modals |
| `--radius-media` | 18px | Feature photographs and hero media |
| `--radius-pill` | 999px | Pill tags and status chips only |
| `--shadow-1` | `0 1px 2px rgba(15,33,56,.06)` | A resting card that needs lifting off a tinted band |
| `--shadow-2` | `--shadow-1` + `0 4px 12px -2px rgba(15,33,56,.08)` | Hover on an interactive card |
| `--lift` | `0 1px 2px …, 0 12px 32px -8px rgba(15,33,56,.18)` | Things that float: menus, popovers, modals, the hero figure |

Borders first: a card is a 1px `--border` on `--surface`. Shadows are navy-tinted, never pure
black, and never stacked under every card.

---

## 4. Components

Shared components are defined once in `tieout.css`. Surface files (`site.css`, `app.css`,
`portal.css`, `marketplace.css`) add layout only, never a new palette or a second version of a
component.

**Buttons** (`.btn`, `button`): 38px tall, 16px horizontal padding, `--radius`, 600 14px label.

| Variant | Rest | Hover | Use |
|---|---|---|---|
| Primary | `--accent` fill, white label | `--accent-2` | The one main action in a view |
| Secondary (`.secondary`) | `--surface`, `--border`, `--text` label | `--surface-2`, `--control-line` border | Everything else |
| Quiet (`.link`) | No fill or border, `--link` label | `--accent-bg` fill | Tertiary and inline actions |
| Danger (`.danger`) | `--surface`, `--bad` label, `--bad-line` | `--bad-bg`, `--bad` border | Destructive actions, never as primary |

Disabled: `--surface-2` fill, `--text-3` label, `not-allowed` cursor. Labels are verbs
("Request a readiness check"), sentence case, no trailing arrows or emoji.

**Focus.** Every interactive element shows a 2px `--focus` outline with 2px offset on
`:focus-visible`. Never remove it.

**Links.** `--link`, underlined in body text, `--accent-2` and a thicker underline on hover.
On navy, `--accent-on-ink`.

**Inputs.** 38px tall, 1px `--control-line` border, `--radius`, visible label above the field
(weight 600), optional `.hint` below. Focus swaps the border to `--focus` with the outline.
Errors: `--bad` border plus a `.field-error` message in words. Placeholders are never the label.

**Cards.** `--surface`, 1px `--border`, `--radius-panel`, 24px padding, no shadow at rest.
Interactive cards gain `--shadow-2` and a `--control-line` border on hover. Do not nest cards.

**Navigation.** White header with a 1px bottom border, wordmark left, at most five destinations,
one primary button right. Current page is marked with weight and `--ink`, not a filled pill.
Sticky headers account for `scroll-padding-top`.

**Dark band.** A full-width `--ink` section with `--on-ink` text, used at most once per page
plus the footer. Buttons inside stay `--accent`; links use `--accent-on-ink`.

**Tables.** `--surface-2` header row with Small 600 labels, 1px `--border-2` row dividers, no
zebra stripes, numbers right-aligned in tabular figures. Wide tables scroll inside
`.table-scroll`, never the page.

**Status and tags.** `.status` is a dot plus a word. `.tag` is a 12px pill with the semantic
text, background and border trio. `SYNTHETIC` and `ESTIMATE` use `.synthetic-mark`: square,
graphite, uppercase, identical everywhere, never restyled or hidden.

**Notices.** `.notice` with the info, ok, warn or bad trio, icon at left, text in `--text`.

**Empty states.** `.empty`: one bold line saying what is missing, one line saying what to do.

**Footer.** `--ink` band, `--on-ink-2` text, legal disclosures in full, no decoration.

**Motion.** 120ms colour and border transitions only. Nothing moves on scroll. All motion is
disabled under `prefers-reduced-motion`.

---

## 5. Imagery

- **Photographs** show real small-business settings: shopfronts, counters, workshops, paperwork
  on a desk. Natural light, unposed, no visible brand names. `--radius-media`, no filters,
  duotones or colour overlays other than a plain `--ink` scrim (at most 60%) under text.
- **No AI clichés:** no robots, glowing brains, circuit boards, neural-net meshes, sparkles or
  blue holograms. No handshake or boardroom stock poses.
- **People.** A photo of a stranger is never placed where it could be read as a team member or a
  client. No stock testimonial portraits.
- **Product screenshots** are real renders of the software using `SYNTHETIC` fixtures, with the
  mark visible, 1px `--border`, `--radius-panel`, and `--lift` only when floating in a hero.
  Never mock up features that do not exist.
- **Illustration and diagrams** are flat line work: 1.5 to 2px `--ink` strokes with `--accent`
  for the single point of emphasis. No 3D, isometric scenes, blobs or gradients.
- **Icons** come from the one inline sprite (`tools/intake/templates/_sprite.html`): 24px
  viewBox, stroke 1.7, round caps, `currentColor`, drawn at 16px beside text. No second icon
  set, no filled icons, no emoji as icons.
- **Sourcing.** Every photo and font is self-hosted, served through the allow-list in
  `tools/intake/assets.py`, and recorded in `docs/image-sources.md` with its source and licence
  before it ships. Every meaningful image has alt text; decorative ones have `alt=""`.
- **Charts** use `--ink` for the main series, `--accent` for the highlighted one, greys for the
  rest. Semantic colours only where the data means good or bad.

---

## 6. Do's and don'ts

**Do**

- Use tokens for every colour, size, space, radius and shadow.
- Keep one primary action per view, and let it be the only solid indigo on screen.
- Use whitespace and alignment before borders, and borders before shadows.
- Left-align text; keep lines to 60 to 75 characters.
- Pair every status colour with a word.
- Check text contrast (4.5:1; 3:1 for large text and control borders) and extend
  `test_design_tokens.py` when adding a colour.
- Check every screen at 390px and 1440px, by keyboard, before calling it done.
- Label anything modelled or synthetic with the standard mark.

**Don't**

- Don't add a second accent, a new font, a new icon set, or a per-page palette.
- Don't use gradients, glassmorphism, glows, gradient text or coloured shadows.
- Don't put indigo text on navy, or grey text lighter than `--text-3` on anything.
- Don't centre every section or repeat three identical feature cards down the page.
- Don't put shadows under every card, or nest cards inside cards.
- Don't use emoji as icons, all-caps headings, or text below 12px.
- Don't write raw hex, pixel or shadow values in surface CSS or inline styles.
- Don't remove focus outlines or rely on hover alone to reveal an action.
- Don't show invented metrics, logos, testimonials or features in any design.

---

## 7. Known gaps between this file and the code (2026-12-02)

These are existing styles that predate this file. They are recorded, not silently changed;
each needs a human decision and its own scoped change.

1. **Heading font.** `--head` in `tieout.css` resolves to Instrument Sans, so headings and the
   wordmark are not Inter today. Aligning means setting `--head` to the `--sans` stack (and then
   dropping the font file, its allow-list entry and its test assertion).
2. **Homepage and sample report palette.** `body.site.ed` in `site.css` overrides the tokens
   with an ivory, ink and green palette. That is a per-page palette, which section 6 forbids
   for new work.
3. **Type scale adoption.** Existing CSS uses about 30 raw font sizes (13px most often). The
   `--fs-*` tokens are defined but not yet applied. New and touched rules use the tokens.
4. **Public body size.** `body.site` sets 15px; this file sets 16px for reading text.
5. **Raw shadows.** `app.css` and `portal.css` contain four black or grey `box-shadow` values
   that should become `--shadow-1`, `--shadow-2` or `--lift`.
6. **Photo sources.** `docs/image-sources.md` still lacks photographer and URL for the seven
   stock photographs.
