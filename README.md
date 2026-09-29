# Tieout — BUS 3221 company project

**What we do:** we get small businesses ready to sell. The owner sends us their messy records, we clean them up with AI, and they get a price range and a 2-page summary to send buyers. $3,500 flat fee.

## Start here

| I want to... | Open this |
|---|---|
| See if the business makes money | `finance/Tieout_Financial_Model.xlsx` → **Start Here** tab |
| Read the latest plan and decision | `submissions/` (newest date first) |
| Log a conversation with an owner, broker or buyer | `docs/interviews/TEMPLATE.md` (instructions at the top) |
| See the market research | `docs/market-comparison.md` and `evidence/research/` |
| Try the upload website | double-click `start_intake_site.bat` (walkthrough: `docs/build-notes/2026-09-29-intake.md`) |
| Same upload website, Streamlit version (same data) | double-click `start_intake_streamlit.bat` |
| Check the model's math | run `.venv\Scripts\python.exe tools\tests\test_financial_model.py` → should say PASS |

## What's in each folder

| Folder | What's in it |
|---|---|
| `finance/` | The money model and the script that builds it |
| `submissions/` | Everything we turned in or presented, one file per date |
| `docs/` | Plans, notes, interview template, build notes for each class build |
| `evidence/` | Market research sources and the database of evidence and conversations |
| `practice/` | A made-up messy company (Hollins Creek Lawn) to test with, plus its answer key. All SYNTHETIC |
| `tools/` | Code: intake website (`tools/intake`), evidence importer, class builds (game, fly box), and the tests in `tools/tests/` |
| `reference/` | The syllabus |
| `Claude outputs/` | Older drafts from Claude; nothing current lives here |

## Key dates

- **Sept 29:** money model and keep-going decision (done)
- **Oct 1:** first working version of the AI clean-up, run on the practice business (step 1, the upload website, is built: `tools/intake`)
- **Oct 15:** tested version with 3 outside users
- **Nov 5:** public launch
- **Dec 3:** everything due

## Missing from this folder

- `intake/` (the upload database) is created the first time you run the site. It is gitignored on purpose.
- The first practice business (Pruitt Heating & Air) from Sept 23. Download `ai-project_additions_2026-09-23.zip` from that session and unzip it here.

## Setup (Windows)

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONPATH="tools"
```

Always use `.venv\Scripts\python.exe`, never `python3`. More detail in `docs/technical-notes.md`.
