# BUS 3221 company repo

Everything the company knows, decides, or sells. Read `CLAUDE.md` first — it holds the working
rules. `docs/records-architecture.md` says where each type of record lives.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # then put your key in it
```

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

Nine tests. Test 6 is a regression test for the first real defect this tool had: the money regex
ended in `\s*`, which swallowed the space before "per user per month", so `$49 per user per month`
was recorded as a bare `$49` one-time cost. A pricing comparison built on that would have been wrong
and would have looked completely fine.

## Known constraint: SQLite in OneDrive

This repo sits in a OneDrive folder. SQLite's default `DELETE` journal fails there (it unlinks the
journal on every commit) and WAL needs shared-memory locking OneDrive does not provide, so the store
opens with `PRAGMA journal_mode=TRUNCATE`. Two people running the importer at the same moment can
still produce a OneDrive sync conflict on the `.db` file — coordinate, or move the repo to a plain
local folder and use GitHub for sharing. **Recommended:** push this to a private GitHub repo and work
from a non-synced local clone.
