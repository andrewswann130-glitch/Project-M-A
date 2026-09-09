# Project instructions — BUS 3221 company

## What this repo is
The operating system for our company in BUS 3221 (Managing AI, Prof. Schatten, Fall 2026).
Everything the company knows, decides, or sells lives here or is pointed to from here.
Course requirements live in `reference/` and in the project doc `claude/bus3221-syllabus.md`.

## Non-negotiables from the syllabus
- **No fabricated evidence.** Customer contacts, quotes, results, and revenue must be real and
  traceable to a source. Fabrication is an Honor System violation. Anything modeled, estimated, or
  synthetic must be labeled `SYNTHETIC` or `ESTIMATE` in the record itself, not just in prose.
- **Every team member writes code.** Substantial coded contributions across multiple business
  functions, individually explainable and modifiable. Commit under your own name.
- **Assumptions are separated from actuals.** Never mix them in the same column, sheet, or table.
- **Records are connected, not re-keyed.** If a number appears in two places, one of them is derived.
- **Failures are preserved.** When something breaks, write the repro before the fix, and leave a test
  behind that catches it.

## Working rules for Claude Code
1. Read `docs/records-architecture.md` before creating any new file that stores business data.
   Each record type has exactly one authoritative home. Do not invent a second one.
2. Never write an unsourced number into `evidence/` or any doc under `docs/`. Every evidence row
   carries `source_url` (or `source_file`), `retrieved_at`, and a `verbatim` excerpt.
3. Estimates are allowed and useful — tag them `ESTIMATE` and record the derivation in the same row.
4. Prefer extending `tools/evidence_importer/` over writing one-off scrapers.
5. Tests live in `tools/tests/` and must run with `python3 -m pytest tools/tests -q` (or
   `python3 tools/tests/test_importer.py` with no pytest installed).
6. When you change the evidence schema, migrate `evidence/evidence.db` and bump `SCHEMA_VERSION`.

## Stack
- Python 3.10+ for pipelines and the evidence importer
- SQLite (`evidence/evidence.db`) as the canonical structured store; CSV exports are derived views
- Anthropic API for extraction (`ANTHROPIC_API_KEY` in `.env`, never committed)
- Git for version history; every milestone gets a tag (`milestone/2026-09-10`, etc.)

## Current state (2026-09-09)
Pre-selection. Three opportunities under evaluation — see `docs/opportunities.md`.
Selection decision is due **Sept 29** and must be defended with customer evidence and a live demand test.
