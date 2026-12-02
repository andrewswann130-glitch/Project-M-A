# Tieout — full project handoff (2026‑12‑02)

A self‑contained briefing for another AI/agent picking up this project. Everything below is
current as of 2026‑12‑02. Note: `main` moves fast (several agents commit to it); re‑check SHAs
and `git fetch` before acting.

---

## 1. What Tieout is

A student company for **BUS 3221 (Managing AI, Washington & Lee, Fall 2026)**. Product: a flat‑fee
"sell‑ready" service for small‑business owners who want to sell. Tieout takes a seller's messy
records and **ties them out** — checks that revenue on the profit‑and‑loss statements agrees with
the filed tax returns and bank deposits, documents earnings add‑backs that have support, lists the
issues a buyer/lender will raise, and produces a report + a blind buyer summary.

Repo: `https://github.com/andrewswann130-glitch/Project-M-A` (private). Local path:
`C:\Users\andre\OneDrive\Desktop\AI Project`. Owner: Andrew Swann; teammate: Luke.

## 2. THE RULES (do not violate — these are the course Honor System)

From `CLAUDE.md` / `AGENTS.md`:
- **No fabricated evidence.** Customer contacts, quotes, results, revenue must be real and
  traceable. Anything modeled/synthetic must be labeled `SYNTHETIC` or `ESTIMATE` in the record.
- **Only synthetic data is committed.** Practice companies live in `practice/` with `SYNTHETIC` in
  file names. Never commit real owner documents, databases, `.env`, or backup archives.
- **Human approval before any merge, main push, or production deploy. Never enable auto‑merge.**
- Separate branch → tests → review → PR. Auth/data/migrations/financial‑calc/secrets/infra changes
  need explicit scope approval. Stop after two failed repair attempts.
- Preserve Luke's and all contributors' work and attribution.

## 3. Tech stack (current production app)

- **Flask + Jinja templates + plain CSS/JS** in `tools/intake/`. No Node runtime for the app.
- SQLite (`intake.db`, schema v7) for the data room; Neon Postgres holds public inquiries.
- Financial logic is **deterministic Python** (`tools/intake/`: `tieout.py`, `adjust.py`,
  `analysis.py`, `exhibit.py`, `finance/build_model.py`).
- Tests: `tools/tests/`. Run with `.venv\Scripts\python.exe -m pytest tools/tests -q`. Browser
  tests use Playwright (`TIEOUT_REQUIRE_BROWSER=1`). Lint: `flake8 --select=E9,F63,F7,F82`.
- Hosting on Render (see §6). Commit identity:
  `git -c user.name="Andrew Swann" -c user.email="andrew.swann130@gmail.com"`.
  Commits end with `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`.

## 4. The AI reconciliation feature (built this session, IN MAIN)

A new **AI‑first** path, alongside (not replacing) the deterministic pipeline.
- `tools/intake/ai_reconcile.py` — `reconcile(docs)` sends each document's **redacted** text to
  Claude (`claude-sonnet-5-5`), which reads them and reconciles P&Ls → tax returns → bank deposits.
  **Every figure is grounded**: `verified` = the number is actually in the cited document; a figure
  in no document is flagged "needs a source," never shown as fact.
- Staff UI: an **"AI reconciliation" page** at the top of each data room's index
  (`templates/ai_reconcile.html`, route `ai_reconciliation` in `web.py`). Button runs it; shows the
  tie‑out with per‑figure citations + a grounding score + issues.
- Gated on `ANTHROPIC_API_KEY`. The app reads it from `.env` (gitignored) locally, or Render env.
  Privacy page (`templates/privacy.html`) and `docs/runbook-real-client.md` disclose AI processing.
- **Proven live** on the synthetic company: found the FY2024 v2 P&L at $1,145,100 vs the return's
  $1,157,750 (−$12,650, "does not agree"), grounded 7/7 figures.
- Tests: `tools/tests/test_ai_reconcile.py`, `test_ai_reconcile_ui.py` (pass with a stubbed model).
- NOTE: another agent also merged `tools/intake/agent_tools.py` (PR #54) — a *different* AI approach
  (exposes the deterministic functions as LLM‑callable tools). Two AI paths now coexist in main.

## 5. The React/shadcn frontend (built this session, ON A BRANCH)

- Branch `redesign-frontend`, commit `6af8f9d`. New `frontend/` folder: **Vite + React + TS +
  Tailwind v4 + shadcn/ui**. Components added: button, card, navigation‑menu, accordion, badge,
  separator, sheet. `npm run build` passes. `node_modules`/`dist` gitignored.
- **It is an empty scaffold** — no pages built, not wired to the Flask app.
- Requires Node (now installed: v26.14, npm 11.21). `cd frontend; npm install; npm run dev`
  (http://localhost:5173).
- Gotcha fixed: Node 26's TS removed `baseUrl`; configs use `paths` only.
- CAUTION: this contradicts the app's "no Node runtime" architecture. Using it = a full React
  re‑platform (Flask becomes an API), a weeks‑long decision, not a casual merge.

## 6. Deployments (Render) — CURRENT STATE

| Service | What it is | State |
|---|---|---|
| `tieout-app` | Public **demo** (DEMO_MODE, synthetic). Auto‑deploys `main`. | **SUSPENDED / down** ("suspended by its owner" — resume in Render; cause unknown) |
| `tieout-clients` | Real **client portal** (DEMO_MODE=false). **Manual** deploy. | **UP but STALE** on old commit `bfb731d` — has none of this session's work. Still **closed** to real accounts (launch gates unmet). |

- `main` is far ahead of what the client portal runs. Bringing it current = **one manual Render
  deploy** of `main` to `tieout-clients` (safe, additive — schema still 7, no migration) + adding
  `ANTHROPIC_API_KEY` in its env. **Only the owner can do this (Render access).**
- Because the demo auto‑deploys `main`, putting code on the client portal via `main` also hits the
  demo unless the demo's auto‑deploy is turned off in Render first.
- Blueprints: `render.yaml` (demo), `render-real-client.yaml` (client — now declares
  `ANTHROPIC_API_KEY sync:false`), `render-staging.yaml`.

## 7. What's merged into `main` (done)

- AI reconciliation (engine + staff page + real‑client wiring) — PR #56.
- Homepage hero reworked to "Two 'final' numbers. One of them is wrong." (reconciliation‑led).
- Broker referral path ("For brokers" nav + "When to send us a client" section + role pre‑fill).
- Plus other agents' work: onboarding flow, owner report, agent‑tool‑layer, a public‑home redesign,
  agent router, template fixes, stock photos (Luke).

## 8. What's PENDING / BLOCKED

1. **Client portal is stale** → owner must deploy `main` to `tieout-clients` in Render + set
   `ANTHROPIC_API_KEY`. (Owner action; agent can't reach Render.)
2. **Client portal still closed** to real accounts — launch gates unmet: email‑delivery proof,
   off‑site backup + restore proof (the earlier Backblaze key was exposed in chat and must be
   replaced), staff MFA, NDA/engagement wording, course sign‑off. See `docs/client-ready-handoff.md`.
3. **Before any REAL seller doc is AI‑processed**: engagement/NDA wording must get the seller's
   consent (privacy page already discloses it; no real sellers exist yet).
4. **Frontend redesign** (`redesign-frontend`) is an empty scaffold — no pages yet.
5. **axe‑accessibility MCP plugin** is broken (its plugin folder is empty / files never installed;
   "connection closed"). Reinstall via `/plugin`. Not a blocker. Playwright MCP works.
6. **Business reality (from an earlier read‑only assessment):** zero logged customer conversations,
   $0 revenue. The real constraint is demand evidence, not code. Draft broker outreach +
   discovery‑call materials exist (`docs/broker-referral-email.md`, `docs/broker-discovery-guide.md`).

## 9. Coordination warning

Multiple agents (this session, Luke, Codex, Copilot) commit to this repo in parallel — `main` moved
several times mid‑session, and two different AI approaches now live in it. Always `git fetch` and
re‑check `origin/main` before merging. Don't force‑push over others' work.

## 10. Suggested next steps (pick by goal)

- **To ship AI to real clients:** owner deploys `main` to `tieout-clients` + sets the key (§6/§8).
- **To pursue the redesign:** build real pages in `frontend/` with the shadcn components (decide if
  the React re‑platform is actually wanted first).
- **To make the business real:** send the broker outreach, log replies as evidence (§8.6).
- **To reconcile the two AI approaches:** compare `ai_reconcile.py` (reads docs) vs `agent_tools.py`
  (tools over deterministic pipeline) and decide which is the path.
