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
