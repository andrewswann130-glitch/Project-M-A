# Tieout

**Sell-ready packages for small businesses.** An owner sends us their messy records; we turn them
into a package for buyer and lender questions: an earnings recast, comparisons with tax returns
and bank deposits, visible differences and missing records, a business description, and a blind
buyer summary. The existing offer is a quoted engagement fee plus the model-derived 2% when a
business sells through a licensed partner; see `docs/pricing.md`. We do not provide assurance,
legal, tax, or investment advice.

BUS 3221 (Managing AI, Prof. Schatten, Fall 2026) company project. Private repository.

> **Only synthetic data is committed. Never commit real owner documents.**
> Practice companies live in `practice/` and have `SYNTHETIC` in every folder and file name.
> Redacted document records go into the gitignored intake database. Portal uploads also keep
> protected originals under `DATA_DIR/uploads/`; see `docs/records-architecture.md`. Never commit
> those files, databases, or `.env`. If you're not sure whether something is real, don't commit it. Ask first.

## Start here

| I want to... | Open this |
|---|---|
| See if the business makes money | `finance/Tieout_Financial_Model.xlsx` → **Summary** tab |
| Read the latest plan and decision | `submissions/` (newest date first) |
| Log a conversation with an owner, broker or buyer | `docs/interviews/TEMPLATE.md` (instructions at the top) |
| See the market research | `docs/market-comparison.md` and `evidence/research/` |
| Run the Tieout data room (upload → numbers → add-backs → issues → value → buyer summary → requests → owner report, plus time log and test scorecard) | double-click `start_intake_site.bat` (walkthrough: `docs/build-notes/2026-09-29-intake.md`) |
| Same upload step, Streamlit version (same data; Files step only) | double-click `start_intake_streamlit.bat` |
| Run the tests | double-click `run_intake_tests.bat`, or see [Tests](#tests) |

## What's in each folder

| Folder | What's in it |
|---|---|
| `tools/intake/` | The data-room site (Flask): extract → redact → classify → checklist → tie-outs → add-backs → issues → value → buyer summary |
| `app/` | Streamlit front end over the same `tools/intake` code and database |
| `tools/evidence_importer/` | Imports market evidence with provenance into `evidence/evidence.db` |
| `tools/tests/` | All tests |
| `tools/holdfast/`, `tools/flybox/` | Earlier class builds (game, 3D-printed fly box) |
| `finance/` | The money model (`Tieout_Financial_Model.xlsx`) and the script that builds it |
| `practice/` | A made-up messy company (Hollins Creek Lawn) plus its answer key. All SYNTHETIC |
| `evidence/` | Market research sources and `evidence.csv` (readable export of the evidence store) |
| `docs/` | Plans, records architecture, interview template, build notes for each class build |
| `submissions/` | Everything we turned in or presented, one file per date |
| `reference/` | The syllabus |
| `Claude outputs/` | Older drafts from Claude; nothing current lives here |

## Install (Windows)

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Always use `.venv\Scripts\python.exe`, never `python3`. More detail in `docs/technical-notes.md`.

### Secrets and settings (`.env`)

```powershell
copy .env.example .env
```

Then edit `.env` for the environment you intend to run. Real-client operation has required
settings and launch checks in `docs/runbook-real-client.md`:

- `ANTHROPIC_API_KEY`: lets intake ask Claude about files the rules can't sort (Claude only ever
  sees redacted text), and powers the evidence importer's `--extractor llm`. Do not enable a
  model provider for real records without the agreed data-handling authorization.
- `SECRET_KEY`: signs the site's session cookie. Without it a random one is made at each start.
- `ADMIN_PASSWORD`, `DATABASE_URL`, `DEMO_MODE`: only matter for the hosted site (below).
  All settings are described in `tools/intake/config.py`.

`.env` is gitignored. Never commit it, and never paste a key into code.

## Run the data room (Flask)

Double-click **`start_intake_site.bat`**. It sets up `.venv` the first time, installs
`requirements.txt`, and opens the data room at http://127.0.0.1:5050/demo (the public landing page
is at http://127.0.0.1:5050/). Leave the black window open; closing it stops the site. Locally,
demo mode is off: real owner rooms are allowed and everything stays on your computer.

Or from PowerShell:

```powershell
$env:PYTHONPATH="tools"
.venv\Scripts\python.exe -m intake
```

## The hosted site (public demo)

The public demo is hosted on Render. `render.yaml` describes a demo configuration; its presence
does not prove a service is managed by that file. Every push to `main` runs GitHub Actions
(`.github/workflows/python-package.yml`). Render has been observed deploying before CI finished;
a green deployment badge does not establish passing tests. Merge and deployment require human
approval. See `docs/client-ready-handoff.md` for verification and remaining launch gates.

- `/` landing page with the readiness-check request form
- `/demo` data room in **demo mode**: the SYNTHETIC Hollins Creek room only, rebuilt at every
  start, uploads off, banner on every page
- `/admin/inquiries` form submissions, test and real kept apart (password: `ADMIN_PASSWORD`)
- `/healthz` health check

Inquiries are stored in Neon Postgres (`DATABASE_URL`) so they survive redeploys. The free site
sleeps after 15 idle minutes; the first visit after that takes about a minute.
Setup details and decisions: `docs/build-notes/2026-09-30-deploy.md`.

## Sign-in, roles and the client portal

The data room needs a sign-in. The demo takes no registrations; on a real server they open only under `docs/runbook-real-client.md`, and a registration has no access until staff approve it.

- **Staff** (the Tieout team) see every room. Create a staff account from PowerShell:

  ```powershell
  $env:PYTHONPATH="tools"
  .venv\Scripts\python.exe -m flask --app intake.wsgi create-staff
  ```

  It asks for an email, a name and a password (at least 10 characters).
- **Owners** see only their own room's client portal (`/portal`): what we need, uploads, our questions,
  a short questionnaire, personal expenses, and the reports we release to them. Staff invite an owner
  from the room's **Client portal** page; the one-time link is valid for 7 days. Until real email is
  set up, invitations and notifications go to the outbox on that page.

Every route declares who may use it, and anything undeclared is refused. Details and the list of
gaps to close before a real owner uses it: `docs/build-notes/2026-10-01-client-portal.md`.
Outside-user test script: `docs/test-scripts/owner-portal.md`.

### Demo logins

In demo mode (`DEMO_MODE=true`, which the hosted site uses) the SYNTHETIC Hollins Creek room comes with
two logins. Everything in that room is made up.

| Role | Email | Password |
|---|---|---|
| Staff | `demo-staff@tieout.example` | `tieout-demo-staff` |
| Owner (Hollins Creek) | `owner@hollinscreek.example` | `hollins-demo-owner` |

These are the defaults. Override them with `DEMO_STAFF_PASSWORD` / `DEMO_OWNER_PASSWORD` on any server
people outside the team can reach, and never reuse them for a real room.

To try demo mode locally:

```powershell
$env:PYTHONPATH="tools"; $env:DEMO_MODE="true"; $env:DATA_DIR="$env:TEMP\tieout_demo"
.venv\Scripts\python.exe -m intake
```

## Run the Streamlit front end

Double-click **`start_intake_streamlit.bat`**, or:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-streamlit.txt
.venv\Scripts\python.exe -m streamlit run app\intake.py
```

Same data as the Flask site (`intake/intake.db`). Streamlit is kept out of `requirements.txt`
because it often won't install on ARM Windows laptops; the Flask site doesn't need it.

## Tests

```powershell
.venv\Scripts\python.exe -m pytest tools/tests -q
```

`tools/tests/test_intake.py` runs all 25 practice files through the real pipeline and checks
every result against `practice/SYNTHETIC_Hollins_Creek_Lawn_answer_key.json`. The three Pruitt
tests skip until the Pruitt files are in the repo (see below).

## Rebuild the financial model

```powershell
.venv\Scripts\python.exe finance\build_model.py
.venv\Scripts\python.exe tools\tests\test_financial_model.py
```

The first command regenerates `finance/Tieout_Financial_Model.xlsx`. Every number outside the
Inputs and Actuals tabs is a formula. The second recomputes the model in Python and should say PASS.

## Databases

Neither database is committed. Both create their own tables the first time they're opened:

- `intake/intake.db`: redacted documents, accounts, access log, add-backs, and portal records.
  Portal originals are separately retained in protected `DATA_DIR/uploads/` files; they are not
  encrypted by the application. Staff direct-import processing retains redacted text. See
  `docs/records-architecture.md` and the real-client runbook before handling actual seller data.
- `evidence/evidence.db`: market evidence with provenance. Created by `tools/evidence_importer`
  (`$env:PYTHONPATH="tools"; .venv\Scripts\python.exe -m evidence_importer --help`).
  `evidence/evidence.csv` is the committed, readable export.

## Contributors / code ownership

Use Git history and pull requests to identify Andrew's, Luke's, and other contributors' actual
work; planned roles are not evidence of authorship. Preserve each person's changes and attribution.
Everyone writes code and commits under their own name (syllabus requirement). Disclose AI
assistance; it does not establish an individual student contribution.

## Course milestones (planned unless marked done)

- **Sept 29:** money model and keep-going decision (done)
- **Oct 1:** first working version of the AI clean-up, run on the practice business (built Sept 29 in `tools/intake`)
- **Oct 15:** tested version with 3 outside users
- **Nov 5:** planned course launch milestone; real-client readiness still requires the runbook gates
- **Dec 3:** everything due

## Missing from this repo

- The first practice business (Pruitt Heating & Air) from Sept 23. Download
  `ai-project_additions_2026-09-23.zip` from that session and unzip it into `practice/`
  (it must keep SYNTHETIC in its name).
