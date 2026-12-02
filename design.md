# Design system

The visual system for the firm — an AI consulting practice that builds AI systems for small
businesses — and for the products it ships (Tieout is the first). One identity across the marketing
site, the staff workspace and the client portal. **Every UI change follows this file** (see `CLAUDE.md`).

The target is the polish of **Accenture and McKinsey** (institutional trust: a dark base, generous
whitespace, restraint) fused with **Stripe and Linear** (product craft: a sharp type scale, one accent
used with discipline, subtle depth, a strict 8px grid). The result should read as *a serious firm
that builds real software* — never as a template, a SaaS card kit, or an "AI" cliché.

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
| `--text-3` | `#7A8595` | Tertiary text, placeholders, disabled. |
| `--on-navy` | `#F4F7FB` | Text on `--navy`. |
| `--on-navy-2` | `#AEB8C8` | Secondary text on `--navy`. |

### Semantic (meaning only — never decoration)

| Token | Hex | Role |
|---|---|---|
| `--success` | `#17865A` | Confirmed, agrees, done. |
| `--warning` | `#B45F06` | Needs attention, pending. |
| `--danger` | `#C8321E` | Does not agree, error, destructive. |
| `--info` | `--accent` | Informational — reuses the accent. |

Each semantic color pairs with a tint (`#E6F4EC`, `#FBF0DF`, `#FBE9E6`) for chips and callouts.
A figure that is *wrong* is red; a figure that *ties* is green; nothing else gets those colors.

### Dark mode

Same roles, inverted ground. `--bg #0B1018`, `--surface-2 #121A26`, `--border #1F2A3A`,
`--ink/#text #E8ECF2`, `--text-2 #A9B4C4`, accent unchanged (`#1D5BFF` passes on dark). Dark mode
is optional for the marketing site and expected in the workspace.

### Contrast (checked)

White on `--accent` = 5.3:1 ✓ · `--accent` on white = 5.3:1 ✓ · `--text-2` on white = 7.9:1 ✓ ·
`--text-3` on white = 4.6:1 ✓ (body text and above only). Keep every text/background pair ≥ 4.5:1.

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

- **Section rhythm:** 96–128px vertical padding on desktop, 56–72px on phones. Whitespace is a
  feature; never fill a gap with decoration.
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

**Footer** — `--navy`, `--on-navy` text, wordmark, ≤ 2 link columns, the disclosures.

**Wordmark** — the existing two-records-and-a-tie mark is kept; the tie line is `--accent`, the
records `--ink` (or `--on-navy` on dark). Never stretch, recolor, or add a tagline to it.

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

## 10. References compared and decisions left open

**Compared (by principle, not copied):** Accenture and McKinsey — the dark institutional base,
long-form whitespace, and restraint with imagery; Stripe — the tight display tracking, one brand
accent used with discipline, tabular figures; Linear — low-contrast chrome so content leads, a
compact nav with one clear current item, subtle layered shadows. UXKIN comparison tools were not
connected in this session; these are their established conventions, not a live crawl.

**Decisions left to the owner**
1. **The firm's name.** This file is written for "the firm"; the wordmark is still the Tieout mark.
2. **The accent.** `#1D5BFF` (Signal Blue) is the recommendation — trust + modern. Alternatives that
   fit the brief: a deeper royal `#1F4FD8`, or an indigo `#4F46E5`. Pick one; never more than one.
3. **Dark mode scope** — workspace only, or the marketing site too.
4. **Applying it to the live code.** The current site runs *two* older systems (a violet app, a
   green/ivory marketing pair). Migrating `tools/intake/assets/tieout.css` and the React `frontend/`
   to these tokens is the next project, done once, everywhere — not page by page.
