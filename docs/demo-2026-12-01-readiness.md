# Demo readiness and real-client decision: checked November 30, 2026

Companion to [`demo-2026-12-01-run-sheet.md`](demo-2026-12-01-run-sheet.md). Prepared with Claude Code.
Every figure below is from the SYNTHETIC Hollins Creek fixture.

> **Addresses below are historical.** Since December 3, 2026 the hosted site is https://tieoutbusiness.com on the
> `tieout-clients` service; `tieout-app.onrender.com` is suspended. See `client-ready-handoff.md`, "Update, 2026-12-03".

## Three statuses

| | Status | Evidence |
|---|---|---|
| December 1 synthetic demo | **GO, with the fallback open** | The presenter path passed 45 of 45 scripted checks twice from a fresh start on the local rehearsal copy; the hosted public pages passed 36 of 36 signed-out checks |
| New public release | **Not needed for the demo** | The hosted demo runs `4b2b3dd`, the same commit as `main`. This branch adds a rehearsal launcher, one wording fix and these notes |
| Real-client opening | **NO-GO** | Gates below. Nothing here opens accounts or accepts a real record |

## What was checked, where

**Meaning of the words:** *Verified* means the check was run on November 30 and its output kept. *Reported* means
Andrew ran it on the server and showed the output; it wasn't re-run. *Present in code* means built and covered by
automated tests on synthetic data, not seen working in the intended environment.

### Hosted public demo, https://tieout-app.onrender.com (verified, read-only, signed out)

- `/healthz`: commit `4b2b3dd`, `demo_mode: true`, schema 7, `status: ok`. Matches `origin/main`.
- At 1440 and 390 wide: home, `/sample-report`, `/login`, `/help`, `/privacy` and `/marketplace` load with no
  failed requests and no sideways page scroll. "Request a readiness check" is visible and leads to the form. A
  visible sign-in link exists on the phone layout.
- The example shows `$1,145,100`, `$1,157,750` and `(12,650)`. `1,157,750 − 1,145,100 = 12,650`.
- The sample Word report downloads without sign-in and says "Practice document. Fictitious company.", "SYNTHETIC
  Hollins Creek Lawn", FY2024 revenue `$1,157,750` agreeing to the return, and the `$12,650` conflict.
- A signed-out visitor is sent to sign-in for the data room and is asked for a password at `/pipeline/results`.
- The marketplace shows no listings.
- Not done on the hosted site: sign-in, the inquiry form (no test lead was submitted), uploads.

Output: `test-artifacts/demo-2026-12-01/hosted.txt`, screenshots in `test-artifacts/demo-2026-12-01/hosted/`.

### Local rehearsal copy (verified, twice, each from a fresh start)

Started by `start_demo_rehearsal.bat`: demo mode, uploads allowed, a throwaway data folder, no inquiry database,
no mail sending, no backup store, no model key. One synthetic business from start to finish:

1. Public home and example; sample report opens and downloads signed out.
2. Staff: data rooms, room overview, the document register filtered to the two "FINAL" files and the 2024 return.
3. Staff: the tie-out marks `QB export FINAL.xlsx` "Used in analysis" and "Agrees", and `QB export FINAL v2.xlsx`
   "Differs" by `-$12,650`. The v2 link opens the document, which shows `Total Income | 1145100`, with a link back.
4. Staff sends request 8.8 to the owner in rewritten words. The owner sees those words and nothing else.
5. Owner at 390 wide: Home names the next step and the reason a new copy is needed; answers the question; staff
   sees the answer in the thread.
6. Owner uploads `SYNTHETIC_debt_schedule.csv`: shown as received, "A person at Tieout checks it next", not as
   accepted. Sending the same file again is reported and not added twice.
7. The owner's Reports page is empty before release. Staff releases the Sell-Ready Report. The owner can then
   download it; the Word file carries the synthetic label, the FY2024 figure and the conflict.
8. After sign-out the owner's pages need a sign-in again. A signed-out visitor can't open the staff tie-out.

No browser console errors in either run. Output: `test-artifacts/demo-2026-12-01/run1.txt` and `run2.txt`,
screenshots and both Word files in `run1/` and `run2/`. The two scripts are saved beside them.

**This was an agent rehearsal and automated tests. It is not an outside-user test.** `docs/interviews/` holds only
templates.

### Automated tests

On this laptop (Windows, Python 3.14, Chrome driven by Playwright 1.64.1, `TIEOUT_REQUIRE_BROWSER=1`):

- Blocking lint (`flake8 --select=E9,F63,F7,F82`): 0 findings.
- Full suite at `4b2b3dd`: **561 passed, 4 skipped** in 43 minutes. The 4 skips are expected: 3 need the Pruitt
  practice files, which aren't in the repo, and 1 needs Streamlit. No browser test was skipped.
- After the wording fix: the marketplace suites, including the browser one, were re-run and passed, with the new
  test included.
- Results file: `test-artifacts/results.xml`. Client-flow screenshots: `test-artifacts/client-flows/`.

GitHub's Linux run for this branch is the pull request's own check; see the pull request for its result. CI runs
Python 3.13, the version Render uses.

## What changed on this branch

| Change | Problem | Result |
|---|---|---|
| `start_demo_rehearsal.bat` | No repeatable way to rehearse the steps the hosted demo blocks (upload, send, release) without touching real services | One double-click starts a throwaway synthetic copy on port 5055 that can't reach the inquiry database, mail or backups |
| Marketplace empty state | With no listings and no filters set, the public page said "No listings match. Try fewer filters." | It says "No listings yet." A filtered search with no results keeps the old wording. Failing test written first: `test_an_empty_marketplace_doesnt_blame_filters_nobody_set` |
| These two notes | | |

Found on the way: Chrome refuses port 5060 as unsafe, so a rehearsal copy there never opens. The launcher uses 5055.

## Readiness ledger

| Area | Environment | State | Next action |
|---|---|---|---|
| Public home, example, sample report | Hosted | Verified | None |
| Staff register, tie-out, source document, request | Local | Verified | None |
| Owner next step, answer, upload, released report | Local, 390 wide | Verified | None |
| Sign-out and signed-out refusal | Local and hosted | Verified | None |
| Marketplace | Hosted | Verified empty; wording fixed on this branch | Keep out of the presenter path |
| Pricing copy | Hosted | Contradiction recorded, not changed: the page shows 2% of the sale price; `README.md` says no success fees; the reply draft has a blank fee | Team decision, with a legal answer on the 2% |
| Owner-uploaded debt schedule | Local | Lands on the staff side as "Unclassified, needs review", so the next report lists it as a file to describe | Deferred. A person re-files it; say so if asked |
| Outside-user tests | | None on record | Run `docs/test-scripts/owner-portal.md` with one classmate |
| Hosted sign-in and hosted staff screens | Hosted | Not checked (no sign-in was done on the public site) | Sign in yourself during the 30-minute preflight |

## Real-client opening: NO-GO

The server exists and is closed. It stays closed until every gate has evidence from that server.

| Gate | State on November 30 | Evidence | Who closes it, and how you'd know |
|---|---|---|---|
| Environment | Running, closed | Verified: https://tieout-clients.onrender.com/healthz says `4b2b3dd`, `demo_mode: false`, schema 7. Reported Nov 13: created from `render-real-client.yaml`, Starter plan, 4.9 GB disk mounted at `/var/data` | Done. `ACCOUNTS_ENABLED` is still `false` in the blueprint |
| Release controls | Open | `main` has no enforced branch rule; Render has deployed before tests finished. The client server's auto-deploy is off in the blueprint | Andrew: deploy by hand only, after a backup |
| Staff accounts | Open | Reported Nov 13: one staff account created. Phone sign-in codes never set up. Luke has no account | Andrew and Luke: each signs in and enrolls a phone; `/ops` shows two staff with MFA |
| Owner workflow | Open | Present in code and tested on synthetic data. Never run on this server | Both: the full journey by hand on the server with a made-up room |
| Real email | Open | Settings point at the company Gmail. No message has been sent from the server | Andrew: a test message reaches a team inbox with a link on the right address; a bad address shows as failed |
| Durable storage | Partly | Reported Nov 13: storage marker written. Survival across a restart and a deploy not shown | Andrew: restart, redeploy, and the test room is still there |
| Backup and recovery | Partly | Reported Nov 13: one encrypted backup to the off-site bucket succeeded and `intake.offsite prove-restore` passed against it. Not shown: a backup in the last 48 hours, a restore on another machine, or that both keys are stored somewhere other than Render. The storage key that was shared in a chat on Nov 13 should be replaced | Andrew: replace the key, save both encryption keys off Render, check `/ops` shows a backup inside 48 hours |
| Inquiry data | Open | The client server has no separate inquiry database configured; inquiries would sit on its disk | Andrew: decide, and send one marked test inquiry |
| Agreements and handling | Open | No approved NDA, engagement letter, retention schedule, or decision on unencrypted originals. No course or adviser sign-off for real financial records. The 2% fee has no legal review | Andrew and Luke, with Prof. Schatten |
| Support | Open | A company address is configured. Nobody is named as watching it | Andrew and Luke: name who answers, and how fast |

**Shortest path, in order:** (1) email Prof. Schatten about real records, the NDA and the fee; (2) replace the storage
key and save the two encryption keys; (3) both staff enroll a phone; (4) send and receive one real test email;
(5) run the whole journey on the server with a made-up room, then restart and redeploy; (6) settle the agreements and
who answers support; (7) only then turn accounts on.

## Recovery

The public demo holds no lasting records: it rebuilds its room at every start, and inquiries live in a separate
database that this branch doesn't touch. Last known good commit: `4b2b3dd`. If a release of this branch misbehaves,
revert its merge commit on `main` and let the demo redeploy. Don't roll the real-client server back or forward
without a backup first (`docs/runbook-real-client.md`).

## After tomorrow

1. **One outside-user test and one broker conversation, logged.** It turns "rehearsed by us" into evidence.
2. **Settle the fee.** Until then the site, the README and the reply draft disagree.
3. **Add the client server to `finance/costs.csv`** with its first Render invoice as the reference, so the operating
   page shows the real monthly cost.
