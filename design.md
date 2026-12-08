# Design system

The visual system for **Tieout** — an AI consulting firm that builds AI systems for small
businesses — one identity across the marketing site, the staff workspace and the client portal.
**Every UI change follows this file** (see `CLAUDE.md`).

The primary references are **Carta and Middesk** (trust-first B2B fintech: the product as the hero
image, a logo-and-stat trust strip, a quote band, compliance shown plainly, generous air between
hairline-separated sections — see §10). Behind them, the institutional restraint of **Accenture and
McKinsey** and the product craft of **Stripe and Linear**. The result should read as *a serious
firm that builds real software* — never as a template, a SaaS card kit, or an "AI" cliché.

---

## 1. Color

One dark base, one confident accent, a cool neutral ramp, and semantic colors that carry meaning
only. Nothing else. If a design "needs" another color, it needs a layout fix instead.

### Roles (light mode — the default)

| Token | Hex | Role |
|---|---|---|
| `--navy` | `#0B1526` | **Brand dark.** Dark bands, the footer, hero backgrounds, the wordmark. |
| `--ink` | `#0C1322` | Headings and body text. Near-black with navy in it; never pure `#000`. |
| `--accent` | `#1D5BFF` | **The one accent ("Signal Blue").** Primary buttons, links, active nav, focus rings, the single emphasized figure. |
| `--accent-hover` | `#1548D1` | Accent on hover/pressed. |
| `--accent-tint` | `#E9F0FF` | Accent at low strength: selected rows, active-nav background, info surfaces. |
| `--accent-ring` | `rgba(29,91,255,.35)` | Focus ring. |
| `--bg` | `#FFFFFF` | Page background. |
| `--surface-2` | `#F6F8FB` | Alternate sections, table stripes, input backgrounds. Cool, not warm. |
| `--border` | `#E5EAF1` | Hairline rules and card edges. |
| `--border-strong` | `#CBD3DE` | Input borders, dividers that must be seen. |
| `--text-2` | `#4B5565` | Secondary text, labels, captions. |
| `--text-3` | `#5F6B7C` | Tertiary text, captions, placeholders. (Darker than it looks it should be: `#7A8595` only reaches 3.7:1 on white.) |
| `--input-border` | `#7A8595` | Input and textarea borders — must stay ≥ 3:1 against white; `--border-strong` is too faint for a form field. |
| `--on-navy` | `#F4F7FB` | Text on `--navy`. |
| `--on-navy-2` | `#AEB8C8` | Secondary text on `--navy`. |

### Semantic (meaning only — never decoration)

| Token | Hex | Role |
|---|---|---|
| `--success` | `#146A47` | Confirmed, agrees, done. |
| `--warning` | `#8A5A00` | Needs attention, pending. |
| `--danger` | `#B8301F` | Does not agree, error, destructive. |
| `--info` | `--accent` | Informational — reuses the accent. |

Each semantic color pairs with a tint (`#E6F4EC`, `#FBF0DF`, `#FBE9E6`) for chips and callouts.
A figure that is *wrong* is red; a figure that *ties* is green; nothing else gets those colors.

### Dark mode

Same roles, inverted ground. `--bg #0B1018`, `--surface-2 #121A26`, `--border #1F2A3A`,
`--ink/#text #E8ECF2`, `--text-2 #A9B4C4`, accent unchanged (`#1D5BFF` passes on dark). Dark mode
is for the **workspace and client portal only**. The marketing site is always light; its dark
`--navy` bands are a light-site device, not a theme.

### Contrast (checked)

White on `--accent` = 5.3:1 ✓ · `--accent` on white = 5.3:1 ✓ · `--text-2` on white = 7.5:1 ✓ ·
`--text-3` on white = 5.4:1 ✓ · each semantic color on its own tint ≥ 4.5:1 ✓. Keep every
text/background pair ≥ 4.5:1 — `tools/tests/test_design_tokens.py` enforces these pairs on the live
tokens, including the semantic colors against their tints, so a value that only passes on white is not
enough.

---

## 2. Typography

**One family: Inter**, self-hosted (variable weight), with `font-feature-settings: "cv11", "ss03"`
for the sharper alternates. A monospace (`ui-monospace, "JetBrains Mono", Consolas`) for figures,
code and file names only. No second display face — personality comes from scale and weight.

### Type scale (sharp, with tight tracking on large sizes)

| Style | Size / line | Weight | Tracking | Use |
|---|---|---|---|---|
| Display | 56 / 60 | 600 | −0.03em | One per page. The hero statement. |
| H1 | 40 / 46 | 600 | −0.025em | Page title. |
| H2 | 30 / 36 | 600 | −0.02em | Section title. |
| H3 | 22 / 28 | 600 | −0.015em | Card / panel title. |
| H4 | 18 / 26 | 600 | −0.01em | Subheading, table group. |
| Body L | 18 / 28 | 400 | 0 | Lede paragraphs. |
| Body | 16 / 26 | 400 | 0 | Default. |
| Body S | 14 / 22 | 400 | 0 | Dense UI, table cells, help text. |
| Caption | 13 / 18 | 500 | 0 | Labels, meta. Sentence case — **never all-caps**. |
| Figure | 16–40, tabular | 600 | −0.01em | Money and counts: `font-variant-numeric: tabular-nums`, right-aligned. |

Rules: body line length **45–70 characters**; headings sentence case; only **one** large figure per
view is emphasized; no italic-one-word or color-one-word headline tricks. Scale down one step on
phones (Display → 40, H1 → 32, H2 → 26).

---

## 3. Spacing — the 8px grid

Every margin, padding, gap and size is a multiple of **8px** (4px allowed for fine optical nudges
inside components, never for layout).

`4 · 8 · 12 · 16 · 24 · 32 · 40 · 48 · 64 · 80 · 96 · 128`

- **Section rhythm:** 96–160px vertical padding on desktop (feature lists and proof sections at the
  top of that range — Carta and Middesk both run wider than feels safe), 56–72px on phones.
  Whitespace is a feature; never fill a gap with decoration.
- **Container:** max-width **1200px**, side gutters 24px (16px on phones). Reading columns 640–720px.
- **Component padding:** cards 24px, compact cards 16px, buttons 0 × 20px (md), inputs 0 × 14px.
- **Stacks:** related items 8–12px apart, groups 24px, sections 48–64px.

---

## 4. Shape and depth

**Radius** — modest and consistent; hierarchy by size, not by mixing radii.

| Token | Value | Use |
|---|---|---|
| `--r-sm` | 6px | Chips, tags, inputs' inner elements. |
| `--r-md` | 10px | Buttons, inputs, small cards. |
| `--r-lg` | 14px | Cards, panels, dialogs. |
| `--r-xl` | 20px | Hero media, large feature panels. |
| `--r-pill` | 999px | Status pills only. |

**Shadows** — subtle, navy-tinted, layered. Depth signals *elevation above the page*, not decoration.
Most surfaces use a border and **no** shadow; shadows are for things that float.

| Token | Value | Use |
|---|---|---|
| `--shadow-sm` | `0 1px 2px rgba(12,19,34,.06)` | Resting cards that must lift slightly. |
| `--shadow-md` | `0 4px 12px rgba(12,19,34,.08), 0 1px 2px rgba(12,19,34,.05)` | Hover state, dropdowns, popovers. |
| `--shadow-lg` | `0 16px 40px rgba(12,19,34,.12)` | Dialogs, sheets, the hero's floating exhibit. |

No glows, no colored shadows, no inner shadows except a 2px accent focus ring.

---

## 5. Components

Specs are the contract; implement them in whatever layer the surface uses (plain CSS tokens today,
shadcn/Tailwind in the React frontend). Same look either way.

**Buttons** — height 44px (md), 36px (sm), 52px (lg); `--r-md`; weight 600; 16px text; 20px side padding.
- *Primary:* `--accent` fill, white text; hover `--accent-hover`; focus 2px `--accent-ring`.
- *Secondary:* white fill, `--border-strong` border, `--ink` text; hover `--surface-2`.
- *Ghost:* no fill, `--accent` text; hover `--accent-tint`.
- *Destructive:* `--danger` fill only for irreversible actions, always confirmed.
- One primary per view. Labels are verbs ("Request a readiness check"), never "Submit".

**Cards** — white, 1px `--border`, `--r-lg`, 24px padding, no shadow at rest; `--shadow-md` on hover
only if the card is a link. Never nest cards. Never put every piece of content in a card.

**Inputs** — height 44px, `--r-md`, 1px `--border-strong`, white fill; label above in Caption/500;
focus: border `--accent` + `--accent-ring`; error: border `--danger` + a plain-language message
below. Help text in `--text-2`.

**Navigation** — top bar 64px, white with a 1px bottom `--border` (or `--navy` on dark heroes);
wordmark left, ≤ 5 links, one primary button right; active link = `--accent` text, no underline.
Sticky with backdrop blur on scroll. Collapses to a sheet on phones.

**Tables / schedules** — hairline row rules, `--surface-2` header, figures right-aligned and tabular,
the exception row tinted with the semantic tint, source file names in mono. Wide tables scroll inside
a box; never shrink the type.

**Badges / status** — `--r-pill`, 12px/500, semantic tint background + semantic text. A dot + a word.

**Accordion** — hairline-separated rows, chevron right, 16px padding; content Body S.

**Sheet / drawer** — slides from the right, 480px, `--shadow-lg`, dim scrim 40% navy.

**Trust strip** — directly under the hero: one headline figure in Figure style (a real, traceable
count) beside a single row of client/partner logos in `--text-3` monochrome, 32px tall, evenly
spaced, optionally auto-scrolling. Only real logos used with permission; never a fabricated one.

**Stat row** — 3 (max 4) figures in a hairline-separated row: the number at Figure/H1 size, a
Caption beneath. Every stat must be real and sourced (`ESTIMATE` if modeled). Never invent a stat
to fill the row — fewer real numbers beat a full row of fake ones.

**Testimonial band** — a full-width `--surface-2` (or `--navy`) band with one quote at Body L /
H3 weight, the attribution in Caption, optionally a 3-stat row beneath. One per page. Only real,
attributed quotes.

**Compliance / security cards** — a 2×2 grid mixing dark (`--navy`, `--on-navy` text) and light
cards: what is protected, how, and any audited claim (e.g. a SOC 2 report) stated plainly with its
date. Never show a badge for a certification the firm does not hold.

**Dark card** — a card on `--navy` with `--on-navy` text and a `rgba(255,255,255,.12)` hairline
border; used only inside the compliance grid and dark bands, never mixed into a light card row.

**Repeated primary CTA** — the same primary button and label (e.g. "Request a readiness check")
appears in the nav, the hero, and once more at the end of the page. Nowhere else.

**Footer** — `--navy`, `--on-navy` text, wordmark, ≤ 4 link columns, a hairline separator, the
disclosures and legal line.

**Wordmark** — the Tieout two-records-and-a-tie mark is the firm's mark and appears on every
surface (marketing, workspace, portal); the tie line is `--accent`, the records `--ink` (or
`--on-navy` on dark). Never stretch, recolor, or add a tagline to it. An oversized wordmark as the
footer's final sign-off (as Middesk does) is allowed on the marketing site only.

---

## 6. Imagery

Imagery is rare and purposeful. The product's own output is the hero image.

- **Lead with the real work:** a tie-out table, a reconciliation card, a report page — framed with
  `--r-xl`, `--shadow-lg`, on `--surface-2` or `--navy`. This beats any photograph.
- **Photography:** only when it shows real people doing real work (an owner at a counter, a shop
  floor). Natural light, no posing, no stock-smile. Treat with a light navy duotone or desaturation
  so it sits inside the palette. Never a photo of a laptop, a handshake, or a skyline.
- **Never the AI clichés:** no glowing brains, robots, circuit boards, blue particle swirls,
  "neural" line networks, or hands touching holograms.
- **Diagrams** over illustrations: thin `--ink` lines, `--accent` for the one thing to notice,
  labels in Caption. Drawn as real elements, not a flat picture.
- **Icons:** one set, 1.75px stroke, 20px grid, `currentColor`. No emoji.
- Every image has `alt` text or is `aria-hidden`. Images get `--r-lg`/`--r-xl`, never square.

---

## 7. Motion

Motion answers an action or guides attention — once.
- 150–200ms, `ease-out`. One orchestrated reveal per page at most; no per-section fade-ins.
- Hover: color/elevation only; no scale bounces. Expand/collapse animates height.
- Respect `prefers-reduced-motion: reduce` (disable all non-essential motion).

---

## 8. Accessibility (non-negotiable)

Contrast ≥ 4.5:1 for text (3:1 for ≥ 24px); visible 2px focus ring on every interactive element;
touch targets ≥ 44px; real `<button>`/`<a>`/`<label>` elements; color never the only signal (pair
with a word or icon); works at 390px wide with no horizontal scroll; keyboard-navigable menus
with Escape to close.

---

## 9. Do's and don'ts

**Do**
- Use `--accent` for exactly one job per view: the primary action, or the one figure to notice.
- Let whitespace do the structuring; reach for a rule or a card only to encode a real boundary.
- Show the actual product (tables, reconciliations) as the proof — figures tabular, right-aligned.
- Write in sentence case, plain verbs, from the user's point of view ("Save changes", not "Submit").
- Keep one radius per component class and one shadow level per elevation.
- Label anything synthetic or estimated in the record itself (`SYNTHETIC`, `ESTIMATE`).

**Don't**
- Don't add a second accent, a gradient, a glow, or a colored shadow.
- Don't use all-caps tracked eyebrow labels, "01 / 02 / 03" numbering on non-sequences, or `→`
  glyphs stuck on links.
- Don't chop content into identical rounded cards with the same soft shadow (the SaaS card kit).
- Don't accent one word of a headline in color or italic.
- Don't use stock photography or AI-cliché imagery; don't put a photo where the product could go.
- Don't ship two visual systems side by side — a page that changes nav color from its neighbour
  is a bug.
- Don't invent a color, font, radius, or shadow that isn't in this file. Change the file first.

---

## 10. Reference patterns (Carta and Middesk — primary)

Both homepages were loaded live and read in full (Playwright, 2026-12-02). Patterns only — no
logos, copy or exact layouts are reused.

**Shared section structure** (the order both follow; Tieout's marketing pages follow it too):
1. Nav — logo, ≤ 6 items, *Sign in* + one filled CTA.
2. Hero — one statement, one CTA, the **product itself** as the image (Middesk floats an app
   screenshot; Carta uses an abstract dark field). Tieout uses the real tie-out exhibit.
3. **Trust strip** — immediately under the hero: a headline figure beside a monochrome
   client-logo row (Carta's scrolling marquee; Middesk's static row).
4. Feature/product sections — Middesk stacks numbered, hairline-separated features with very large
   gaps between them; both alternate light sections with full-bleed **dark bands**.
5. **Proof** — a testimonial band (Carta: a full-width quote band; Middesk: a quote card with a
   3-stat row beneath it).
6. **Trust / compliance** — Middesk's 2×2 grid of dark + light cards (regulated industries,
   audit-friendly data, SOC 2, regulatory compliance).
7. **Stat row** — 3 oversized numerals with captions.
8. "The latest from …" — 3–4 resource cards with date, title, tag.
9. Closing CTA — the same primary button again.
10. Footer — 4–6 link columns, a separator, a legal line; Middesk ends with an oversized wordmark.

**How they show trust:** logos and one big number *before* any feature claim; real stats with
captions; one attributed quote; compliance stated as plain cards, not badges-as-decoration;
product screenshots instead of illustrations. Tieout adopts all of these, under the Honor-System
constraint that every number, logo and quote must be real and sourced.

**Cards and buttons:** both use generously rounded cards (≈12–16px) with hairline borders and
almost no shadow at rest; Middesk mixes dark-navy and light cards in one grid. Buttons are a
single filled accent CTA with a quiet secondary, and the primary label repeats verbatim down the
page. Tieout's `--r-lg` 14px border-only cards and the repeated-CTA rule match this.

**Whitespace:** both run wider than a typical SaaS page — roughly 120–160px between sections, with
features separated by hairlines and air rather than boxes. That is why the section rhythm in §3
tops out at 160px and why "don't put everything in a card" is a rule.

**Deliberately not adopted:** their serif display faces (Inter stays, per the brief); Middesk's
lime-green and Carta's orange accents (one accent, `#1D5BFF`); Carta's dot-grid texture; and any
dark-mode marketing theme (Tieout's marketing site is light, with dark bands only).

## 11. References compared and the one decision left open

**Primary (loaded live):** Carta — headline-stat + logo marquee, full-width quote band, dark/light
alternation, dense footer. Middesk — product-screenshot hero, hairline numbered features, quote +
stat row, compliance card grid, oversized wordmark sign-off.
**Secondary (by principle):** Accenture/McKinsey — institutional dark base and restraint; Stripe —
tight tracking, disciplined accent, tabular figures; Linear — low-contrast chrome, compact nav,
layered subtle shadows.

**Settled:** firm name **Tieout**; accent **`#1D5BFF`** (Signal Blue); dark mode **workspace and
client portal only**, marketing always light.

**Left to the owner — applying it to the live code.** The site still runs two older systems (a
violet app, a green/ivory marketing pair). Migrating `tools/intake/assets/tieout.css` and the React
`frontend/` to these tokens is the next project — once, everywhere, not page by page.
