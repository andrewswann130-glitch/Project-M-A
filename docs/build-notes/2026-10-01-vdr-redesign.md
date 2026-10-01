# Data room redesign (Oct 1, 2026)

**What changed:** the data room now looks and works like an institutional virtual data room
(Datasite / Intralinks style). Same data, same rules, same tests, plus three new pages.

## Layout

- **Global bar:** Tieout · Virtual Data Room, a room switcher, search across the open room's
  documents, a help link, and a user menu (sign in / switch name). Inter font, icon set inline.
- **Room header:** room name and type, creation details, a readiness ring, the "records as of"
  date, and one-click Buyer summary and Sell-Ready Report (Word) downloads.
- **Left index:** Overview, then sections 1-9 with icons (2 Documents keeps its folder tree
  2.1-2.8), then room tools. The footer states the room's real safeguards: identifiers redacted
  on upload, originals not retained, views logged and watermarked.

## New pages

| Page | URL | What it does |
|---|---|---|
| Overview | `/demo/c/<id>/overview` | KPI cards, readiness breakdown, folder status, key figures, outstanding items, top issues, recent activity. Rooms now open here |
| Activity log | `/demo/c/<id>/activity` | The full audit trail, filterable by user, action and text; CSV export (the export itself is logged) |
| Search | `/demo/c/<id>/search?q=` | Searches document names and redacted text, with highlighted snippets. Hidden identifiers can't be found, because they were never stored |

## Rebuilt screens

- **Documents:** toolbar with a live name filter, a status filter (All / Filed / Needs review /
  Duplicate), sortable columns (sorting flattens the folders; a third click restores them),
  collapsible folders, file size, and a collapsible required-documents checklist.
- **Viewer:** dark viewer toolbar with "n of N in folder", previous/next (also the arrow keys),
  zoom, "View only · redacted text". Download is shown as unavailable because originals are not
  kept. Watermarked page, redaction markers shown as black bars. Side panel with Details
  (including the file fingerprint) and Activity (this document's own history).
- **Data rooms list:** KPI cards, filter, practice/live type, "Enter room".

Nothing claims a feature we don't have: there are no user/permission screens or fake Q&A.
"Requests to owner" remains our request list.

## Defect found while building

The search snippet code had a literal line break where `"\n"` was meant, a syntax error that
stopped the whole app from starting. All eight web tests failed at once, which caught it before
anything was pushed.

## Tests

Test 31 covers the new pages: overview content, search finds and highlights text, a hidden SSN
is not searchable, searches are logged, the activity CSV respects filters, and the viewer has
previous/next and the watermark. Test 27b now loads 15 room pages including the new ones.
68 pass, 3 Pruitt tests skip.

## House style (same day, second pass)

The first pass used the default look of most AI-built apps: Inter, rounded cards with soft
shadows, a bright blue accent and a progress ring. Replaced with a look taken from financial
documents rather than software:

- **Type:** Source Serif 4 for titles, room names and headline figures (like a printed offering
  memorandum); Public Sans for text; IBM Plex Mono for index numbers, file badges and document
  text. Table headings and labels in small caps instead of uppercase.
- **Shapes:** square corners everywhere, hairline rules instead of shadows, a double rule under
  page titles, headline numbers as one ruled ledger strip, square status pips and initials,
  a 10-segment readiness gauge instead of a ring.
- **Colour:** warm paper ground, near-black ink bar with a brass rule, ink-blue accent, oxblood
  for problems, brass for practice data. The public landing page uses the same type and colours.

One bug caught while checking it: the room name is an `h2`, so it picked up the small-caps label
style and rendered in capitals. Fixed by exempting the room name and the buyer-summary headings.

## Landing page as a brochure, index export, finishing touches (third pass)

- **Landing page rewritten.** The old one was the standard template (big headline, three cards, a
  button). Now: a masthead with a "What we check" docket; **Exhibit A**, the practice company's
  revenue tie-out computed live by `tools/intake/exhibit.py` from the demo room (it shows the
  second "FINAL" 2024 P&L that is $12,650 short of the return), with numbered footnotes; "How an
  engagement runs" in five steps; the contents of the Sell-Ready Report with dotted leaders; a
  schedule of fees (still read from `finance/build_model.py`). The exhibit is cached for five
  minutes and is simply left out when there is no practice room (a fresh local install).
- **Document index export** (`/demo/c/<id>/index.csv`, button on 2 Documents): one row per
  document with its index number, folder, type, period, status, redactions, size and who added it.
  The export is logged.
- **Own icon** (`/favicon.svg`, a framed serif T with the brass rule), **styled 404 and 500 pages**,
  and a **print stylesheet**: printing any data-room page drops the navigation and controls.
- **CI:** a newer push now cancels the older queued run (`concurrency` in the workflow).

Bugs caught while checking: the masthead inherited the 56px section margin and left a gap under
the top bar; and with no practice room the nav still offered an "Exhibit A" link that went nowhere
(test 32b). Both fixed. Test 32 covers the exhibit, the index export, the 404 page and the icon.
69 pass, 3 Pruitt tests skip.
