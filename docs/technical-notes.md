# Technical notes (the old README, kept for reference)

Everything the company knows, decides, or sells. Read `CLAUDE.md` first — it holds the working
rules. `docs/records-architecture.md` says where each type of record lives.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then put your key in it
```

**On Windows**, use `py -3 -m venv .venv`, then call `.venv\Scripts\python.exe` directly rather
than activating — PowerShell blocks `activate` by default with `running scripts is disabled on this
system`. Never use `python3` there; it opens the Microsoft Store. So a command written below as
`python3 -m evidence_importer report` is `.venv\Scripts\python.exe -m evidence_importer report`.

## Market-evidence importer

Pulls market evidence out of a URL, a file, or pasted text and writes it to the canonical store
(`evidence/evidence.db`) with full provenance — source, retrieval timestamp, and the verbatim
excerpt the claim came from. The store rejects any row without a supporting quote.

```bash
export PYTHONPATH=tools       # Windows PowerShell: $env:PYTHONPATH="tools"

# a competitor's pricing page
python3 -m evidence_importer import --url https://competitor.com/pricing \
    --subject "Competitor" --kind competitor

# a saved PDF, docx, html, or txt
python3 -m evidence_importer import --file research/report.pdf --subject "Industry" --kind market

# pasted text
python3 -m evidence_importer import --text "They quoted us $1,200/mo." --subject "Vendor"

# log a customer conversation toward the Sept 17 target of 8 (4+ outside the close circle)
python3 -m evidence_importer conversation --contact "Jane Doe" --org "Acme" --role Owner \
    --date 2026-09-12 --notes notes/jane.md --outside

python3 -m evidence_importer report      # store status + provenance check
python3 -m evidence_importer export      # refresh evidence/evidence.csv
```

### Two extractors, on purpose

| | what it does | needs |
|---|---|---|
| `--extractor heuristic` (default) | regex over money / percent / hours, keeps the surrounding sentence as the quote | nothing |
| `--extractor llm` | reads the whole document, returns structured claims | `ANTHROPIC_API_KEY` |

The heuristic extractor is the **baseline for the frontier experiment** — the LLM extractor has to
measurably beat it on the same documents. Keep it working.

Every LLM-extracted record is checked against the source before it is stored: if the quote the model
returned is not present verbatim in the text we sent, the record is dropped. The run reports how many.

### Synthetic data

Any file named `SYNTHETIC_*` — or any import passed `--synthetic` — is stored with
`evidence_class='synthetic'` no matter what the extractor said. Demo material must never be able to
masquerade as real evidence. There is a test for this (test 9).

`evidence/samples/` holds synthetic fixtures for demos. Nothing in there is real.

## Tests

```bash
python3 tools/tests/test_importer.py          # no pytest needed
python3 -m pytest tools/tests -q              # if you have pytest
```

Twelve tests, four of them regression tests standing on real defects this tool had:

- **6** — the money regex ended in `\s*`, which swallowed the space before "per user per month", so
  `$49 per user per month` was recorded as a bare `$49` one-time cost.
- **10** — the recurrence table knew `/mo` and `per month` but not `a month`, so the syllabus line
  `$20 a month` for ChatGPT was stored as a one-time $20. A recurring cost recorded as a one-off is
  exactly the error that quietly understates a cost line in the financial model.
- **11** — found while fixing 10: the magnitude suffix matched `[KkMm]?` with no word boundary, so
  the "m" in "monthly" read as *millions* and `$99 monthly` became $99,000,000.
- **12** — `source_file` stored an absolute path from whichever machine ran the import, so a
  teammate's checkout could not resolve the provenance of any row. Files inside the repo are now
  recorded repo-relative.

Each of these would have produced a wrong number that looked completely fine.

## Holdfast — the Sept 15 build

An original two-player board game with an automated opponent, in `tools/holdfast/`.
Course build assignment, not company infrastructure, but it lives here because the
portfolio and the repository are the same thing.

```bash
export PYTHONPATH=tools       # Windows PowerShell: $env:PYTHONPATH="tools"

python3 -m holdfast rules                          # the rules, one screen
python3 -m holdfast play --level standard          # play it
python3 -m holdfast selfplay --a expert --b greedy --show
python3 -m holdfast bench --a standard --b greedy --games 40 --seed 7
```

Five opponents on one ladder — `random`, `greedy`, `novice`, `standard`, `expert`.
`greedy` evaluates one ply ahead with no lookahead at all and is the **baseline**:
everything above it is the same alpha-beta search on a different clock, so "does search
help" and "does more search help" stay two separate measurable questions. `bench` plays
every pairing twice on each board, once with each engine moving first.

Rules: `docs/holdfast-rules.md`. What broke while building it, with the numbers:
`docs/build-notes/2026-09-15-holdfast.md` — three of the four defects were in the game's
*design* rather than its code, and all four were found by running engines against each
other rather than by reading anything.

```bash
python3 tools/tests/test_holdfast.py          # 19 groups, no pytest needed
python3 -m pytest tools/tests -q              # both test files
```

Test 14 is the one worth copying elsewhere: it runs the fast search and a deliberately
slow, obviously correct plain negamax on the same position and demands the same answer.
It caught a search that reported a position was worth 448 and then played a move worth
379 — no crash, no illegal move, no visible symptom, just quietly worse play.

## Known constraint: SQLite in OneDrive

This repo sits in a OneDrive folder. SQLite's default `DELETE` journal fails there (it unlinks the
journal on every commit) and WAL needs shared-memory locking OneDrive does not provide, so on Windows
the store opens with `PRAGMA journal_mode=TRUNCATE`. On the server (Linux) `store.JOURNAL_MODE` is
`WAL` with a 30-second busy timeout: with a rollback journal, the mail worker's commit waited on any
open read in the site's connection, and the site's next write got an instant "database is locked",
which is what broke sign-in on tieoutbusiness.com on December 3, 2026 (`tools/tests/test_store_locks.py`). Two people running the importer at the same moment can
still produce a OneDrive sync conflict on the `.db` file — coordinate, or move the repo to a plain
local folder and use GitHub for sharing. **Recommended:** push this to a private GitHub repo and work
from a non-synced local clone.
