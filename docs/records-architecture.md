# Shared records architecture

One authoritative home per record type. If a number appears twice, one of the two is **derived** and
says so. This document is the answer to the syllabus requirement to "designate one authoritative
location for each type of record."

| Record type | Authoritative home | Format | Written by | Derived views |
|---|---|---|---|---|
| Owner-uploaded documents (redacted text, type, period) | `intake/intake.db` (hosted demo: rebuilt from `practice/` at each start, synthetic only) (tables `clients`, `documents`, `access_log`) | SQLite, **gitignored** | `tools/intake` only (both front ends: Flask `tools/intake/web.py`, Streamlit `app/intake.py`) | intake website checklist |
| Owner-stated business facts (industry, founded, reason for sale) | `intake/intake.db` (table `profiles`) | SQLite, gitignored | About tab | buyer summary, value |
| Add-backs and who accepted/rejected them, with their supporting document, stated basis and `duplicate_of` | `intake/intake.db` (table `adjustments`) | SQLite, gitignored | Add-backs tab | `adjust.annotate()` decides what counts; SDE, value, owner report and buyer summary all read that one flag |
| Decisions that two add-backs are one expense or two | `intake/intake.db` (table `adjustment_resolutions`; reversed decisions are kept) | SQLite, gitignored | Add-backs tab | possible-overlap list, what counts toward SDE |
| Revenue, SDE, tie-outs, issues, value range | **not stored**: recalculated from `documents` + `adjustments` each time | derived | `tools/intake/analysis.py` | every tab |
| Sale-multiple benchmarks (BizBuySell, IBBA) | `tools/intake/valuation.py` `BENCHMARKS` for now. **TODO:** import into `evidence` | Python constants with URL + quote | humans | Value tab |
| NDA / engagement letter dates and agreed fee | `intake/intake.db` (table `engagements`) | SQLite, gitignored | 1 Business overview | upload gate, economics |
| Team hours per business | `intake/intake.db` (table `time_entries`) | SQLite, gitignored | Time & economics page | CSV export → model Actuals tab |
| Status of each diligence issue | `intake/intake.db` (table `issue_status`) | SQLite, gitignored | 5 Diligence issues | value, buyer summary, owner report |
| Requests to the owner and their status | `intake/intake.db` (table `requests`) | SQLite, gitignored | 8 Requests to owner | email text, owner report |
| Accounts, roles, approvals, session version, MFA state, notification choices; one-time invitations | `intake/intake.db` (tables `users`, `invites`; passwords scrypt-hashed, invitation tokens hashed, MFA secrets encrypted) | SQLite, gitignored | `accounts.py` | staff hub, onboarding |
| Single-use account links and recovery codes | `intake/intake.db` (tables `account_tokens`, `recovery_codes`; hashes only) | SQLite, gitignored | `accounts.py` | none |
| Every email and how far it got | `intake/intake.db` (table `outbox`; secure links encrypted, erased once accepted) | SQLite, gitignored | `notify.py` | staff hub, Client page |
| Sign-in throttling | `intake/intake.db` (table `rate_events`; hashed keys, kept a day) | SQLite, gitignored | `auth.RateLimiter` | none |
| Who has read which question | `intake/intake.db` (table `message_reads`) | SQLite, gitignored | owner portal | unread marks |
| Onboarding progress | **not stored**: read from the records above each time | derived | `onboarding.py` | owner home, status page |
| Encrypted backups of the database and stored files | The off-site S3-compatible bucket; never GitHub. Latest result: `DATA_DIR/.offsite-status.json` | Encrypted archives | `offsite.py` | staff hub |
| Fee, AI cost, hourly value used on the Time page | **read from** `finance/build_model.py` INPUTS | derived | `tools/intake/economics.py` | Time & economics |
| Market & competitor evidence | `evidence/evidence.db` (table `evidence`) | SQLite | `tools/evidence_importer` only | `evidence/evidence.csv` |
| Raw source snapshots | `evidence/sources/` | HTML/PDF/TXT as captured | importer | — |
| Customer conversations | `evidence/evidence.db` (table `conversations`) | SQLite | `tools/evidence_importer conversation` | Sept 17 comparison |
| Competitor/price comparison | derived from `evidence` | generated Markdown | report generator | `docs/market-comparison.md` |
| Opportunity definitions | `docs/opportunities.md` | Markdown, git-versioned | humans | — |
| Financial assumptions | `docs/financial-assumptions.md` → later `finance/model.xlsx` | Markdown → spreadsheet | humans + review | model outputs |
| Financial actuals: money received (revenue, refunds), each row with a payment reference; the counterparty is an inquiry or room id, never a name | `finance/actuals.csv` | CSV, append-only, committed | operations | Operating results (`/pipeline/results`) via `tools/intake/ledger.py`; rows that break a rule show as exceptions and aren't counted |
| Product specs | `docs/specs/` | Markdown, git-versioned | humans | — |
| Source code | this git repo | git | everyone, own commits | — |
| Prices / offers (ours) | `docs/pricing.md` | Markdown, git-versioned | humans | site, proposals |
| Campaigns | TBD (Oct 20 milestone) | — | — | — |
| Owner portal records: checklist, questions and threads, questionnaire, releases | `intake/intake.db` (tables `checklist_items`, `messages`, `questionnaire`, `releases`, `staff_seen`) | SQLite, gitignored | `tools/intake/portal.py` (owner side), `staff_portal.py` (staff side) | owner portal pages, built only from owner-safe serializers |
| Owner template drafts (rows typed into a Templates-tab table, or read from its Excel version, not yet sent) | `intake/intake.db` (table `template_drafts`) | SQLite, gitignored | `tools/intake/portal.py` Templates tab (`owner_templates.py` defines the tables) | **a draft, not a record.** On Send, revenue by customer, payroll and debts/equipment become a CSV document (`owner_files` + `documents`, the authoritative copy); personal expenses become owner-proposed rows in `adjustments` and are cleared from the draft |
| Marketplace listings: staff SYNTHETIC certifications, immutable listing revisions, seller and staff approvals, source flags, event log | `intake/intake.db` (tables `synthetic_certifications`, `listings`, `listing_revisions`, `listing_seller_approvals`, `listing_staff_approvals`, `listing_source_flags`, `listing_events`; schema v7, additive) | SQLite, gitignored | `tools/intake/listings.py` (data), `listings_web.py` (routes); see `docs/marketplace.md` | public `/marketplace` pages, built only from `listings.public_view`. A listing's figures are **derived** from the room's tie-out or typed in as SYNTHETIC examples; a range stores only its public bounds |
| Original files owners upload through the portal | `DATA_DIR/uploads/<room uid>/` (bytes) + table `owner_files` (metadata, versions, withdraw/purge) | files on disk, **unencrypted for now**, never served statically | portal upload only | redacted copy in `documents` |
| Inquiry follow-up: stage, responsible person, last contact, next action, what the prospect reported, closed reason, linked room | Same `inquiries` row (added columns), written by `tools/intake/prospects.py` | Postgres / SQLite, never committed | Staff inquiry queue (`/pipeline`) | Operating results. Onboarding milestones aren't stored here; they're read from the room's records |
| Website inquiries (readiness-check requests; first step toward customers) | Hosted: Neon Postgres via `DATABASE_URL` (table `inquiries`). Local: `DATA_DIR/inquiries.db` | Postgres / SQLite, never committed | landing-page form only (`tools/intake/inquiries.py`) | `/admin/inquiries`, test and real shown apart |
| Customers & orders | TBD (Oct 29 milestone) | — | — | — |
| Costs & subscriptions: each charge paid (with receipt, payer and approver) and each free service in use, including the team's AI tool subscriptions, which are company costs (D-001 in `docs/DECISIONS.md`) | `finance/costs.csv` | CSV, append-only, committed | whoever buys it | Operating results via `tools/intake/ledger.py` |
| Feedback | TBD (Oct 15 milestone) — will be a `feedback` table, not a flag on `conversations` | — | — | — |

## Rules

1. **Provenance or it doesn't exist.** Every row in `evidence` carries `source_url` or `source_file`,
   `retrieved_at`, and a `verbatim` excerpt supporting the extracted claim.
2. **Confidence is recorded, not implied.** Every extracted value carries `confidence` and
   `evidence_class` ∈ {`measured`, `stated`, `estimate`, `synthetic`}.
   - `measured` — we observed it (a time log, a real invoice count)
   - `stated` — a source asserts it (a vendor's pricing page, a customer's claim)
   - `estimate` — we derived it; `derivation` must be filled in
   - `synthetic` — fabricated test data. Keep it separate from actual client records. A public
     example may use it only when explicitly labeled SYNTHETIC and built from an isolated
     practice source; never present it as a real client's records or results.
3. **No re-keying.** Nothing in a derived view is typed by hand. If you need a number in a deck, it
   comes out of the store via an export, not out of your memory.
4. **Append, don't overwrite.** Evidence rows are immutable once written. Corrections add a new row
   with `supersedes` pointing at the old one, so the history of what we believed stays visible.
5. **Owner documents.** Files staff add directly in the data room keep only their redacted text. Files
   owners upload through the portal keep the original too, on the server, unencrypted and behind sign-in,
   until staff purge them (table above; `docs/runbook-real-client.md` has what's stored and for how long).
   Only redacted text is analyzed or sent to a model (SSNs, EINs, card, routing and account numbers are
   replaced first). Every upload, view and relabel is written to `access_log` with the person's name.
   `intake/` must never be committed.
6. **Access.** The git repo is the team's; API keys live in each member's local `.env` and are never
   committed. Current handling limits and real-client launch gates are in
   `docs/runbook-real-client.md`. Owner template-draft privacy/retention remains a decision in
   issue #8; storing a draft does not make it a reviewed or sent financial record.

## Why SQLite and not a spreadsheet

The store is written by code and read by several tools. A spreadsheet would drift the moment someone
edited a cell by hand — which is precisely the "repeated manual entry" the syllabus asks us to
eliminate. Humans get CSV exports; the database is the source of truth.
