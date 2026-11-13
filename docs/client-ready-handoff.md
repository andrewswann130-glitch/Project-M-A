# Client-readiness handoff

**Status: not cleared for real clients.** The public demo runs in the cloud. Real SMTP delivery and a staging or real-client
deployment have not been verified by this review. Real accounts and real uploads stay closed until the launch checklist
at the end has been demonstrated in the intended environment.

## Current review and cloud setup (verified 2026-11-05)

This review starts from merged main `a8255f0`; its [GitHub Actions run](https://github.com/andrewswann130-glitch/Project-M-A/actions/runs/42082000955)
succeeded. The bank-comparison, spreadsheet-example and public-example isolation changes being prepared in the current
review are **not claimed as merged or deployed**. Their branch needs its own validation and human release approval.
This document update does not verify a new live commit or provision any launch infrastructure.

- The Copilot cloud agent produced the report-only [audit PR #7](https://github.com/andrewswann130-glitch/Project-M-A/pull/7),
  with [successful Actions](https://github.com/andrewswann130-glitch/Project-M-A/actions/runs/42091477023). The report awaits human review;
  it does not authorize a marketplace or public exposure of private rooms. The agent-run success is distinct from PR #7
  application CI, which was awaiting workflow approval (`action_required`) at the setup check; it is not a passing test claim.
- [Native cloud automation `0a0885cc-577d-4f36-aaad-6fe04c5e1ad2`](https://github.com/andrewswann130-glitch/Project-M-A/agents/automations/0a0885cc-577d-4f36-aaad-6fe04c5e1ad2),
  version 2, is configured daily at 10:00 UTC (02:00 Pacific Standard Time), review-only, with at most one new issue per run.
  Manual run `bbb3f247-5fee-411f-ba48-95f65bc6a5d9` completed and created [issue #8](https://github.com/andrewswann130-glitch/Project-M-A/issues/8);
  [its Actions](https://github.com/andrewswann130-glitch/Project-M-A/actions/runs/42094022152) succeeded. The first manual attempt
  `d3ad1f1e-390e-451d-b06a-ccd9ef27fb42` stopped because Issues were disabled; Issues were restored before the successful retry.
- The native limits are AI credits: 30 per run, 30 daily, 180 weekly and 600 monthly; extra usage is off.
  The run limit is a hard stop. Period caps block new starts, but an in-flight run can exceed a period cap within its 30-credit run allowance.
- The overlapping Codex desktop heartbeat was retired. Independent automatic AI code review and Claude/Codex partner agents remain unverified.
  GitHub Actions tests and Render hosting are separate from the now-demonstrated Copilot cloud review.

See [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md) for the observed native configuration and its limits. A repository prompt edit
does not itself update the saved native automation, and a manual success does not prove future scheduled runs succeeded.
Real SMTP delivery, staging/real-client storage, protected off-site backups, restore proof, agreements and launch approval remain open.

## Concurrent backup work

Claude has opened [PR #9](https://github.com/andrewswann130-glitch/Project-M-A/pull/9), `offsite-backups`, head `70e95f42`
at the review check. It adds encrypted off-site backups and launch-health checks, but is not in this review base.
Do not recreate it. Its Linux run [42098797340](https://github.com/andrewswann130-glitch/Project-M-A/actions/runs/42098797340)
reported 386 passed, 2 failed and 4 skipped. Both failures are positive deployment tests using Linux temporary
folders while leaving the production temporary-storage roots in their fixture configuration. The test-only
correction is [PR #14](https://github.com/andrewswann130-glitch/Project-M-A/pull/14), targeting `offsite-backups`;
its two focused tests and blocking lint passed locally. Its non-main target does not trigger the main-only PR workflow,
so Linux verification is still needed after human-approved integration. The production storage guard remains intact. This result is
not evidence that a real backup provider failed. Real-provider upload and demonstrated restoration remain
unverified. Resolve any shared documentation edits with this PR during integration, preserving both sets of work.

## Earlier release observations (recorded 2026-11-05)

The rows below preserve the earlier release handoff. Service settings, URLs and live commits are observations from that check,
not fresh verification by this review. Inspect actual service IDs and dependencies before changing or removing a deployment.

| Where | State |
|---|---|
| GitHub `main` at the earlier release | Client-readiness work merged: direct push `2d14735`, then PR #4 (`83ec53a`), then PR #2 (`05ccec2`). The current review base is noted above |
| Tested in the cloud | GitHub Actions run 24 at `0f09548`, Linux, Python 3.13, required browser checks: 328 passed, 0 failed, 4 skipped |
| Live demo at that check | https://tieout-app.onrender.com, service `tieout-app`, free plan, at `05ccec2` per `/healthz`. Public pages checked at 390, 768, 1024, 1440. Sign-in flows were not exercised on the live site |
| Old demo address | The PR #9 handoff reports that Andrew suspended service `tieout-site` (https://tieout-iuz6.onrender.com) on 2026-11-05. The dashboard state has not been rechecked in this integration |
| Third service | The PR #9 handoff reports that Andrew deleted `tieout` on 2026-11-05. The dashboard state has not been rechecked in this integration |
| Runtime data | Demo data: temporary and rebuilt at each start, by design. Inquiries: Neon Postgres, through `DATABASE_URL` on `tieout-app`. A marked test inquiry was accepted; reading it back from Neon needs the admin password, so a person must confirm it |
| Persistent disk, off-site backup store, mail provider | None were verified at that release. PR #9 records spending approval from 2026-11-05 and supplies backup code tested against a stand-in store; provider selection, live configuration and a real restore remain unverified. This integration does not provision services |
| AI coding agents in the cloud | None were verified at that earlier check. Superseded by the observed Copilot task and native automation above; independent automatic code review remains unverified |

**How this release happened, plainly:** `2d14735` went to `main` and to the live demo before GitHub's tests ran on it, and those tests then failed
on phone layouts on Linux (run 19). No backup was taken first; the demo rebuilds its data at each start and the inquiry code didn't change.
The layout problems were fixed through PR #4 before anything else merged.

**Recorded deployment-gate failure; do not assume it is corrected.** At the earlier check, `tieout-site` was set to "After CI Checks Pass", but Render's history showed Auto-Deploy on `3ba61a2`
and `8573116`, whose GitHub runs failed, and on `2d14735` while its run was still going. A Blueprint-triggered deploy also ran for `2d14735`. Why isn't
established. At that check, `tieout-app` was set to "On Commit" and wasn't Blueprint-managed, so `render.yaml` did not configure it, and `main` had no branch protection.
The PR #9 handoff later reports a branch rule whose enforcement was unavailable on the private repository's plan.
Current dashboard settings and enforcement require observation before release; checked-in YAML or this document cannot establish them.

**Phone failures on Linux, cause established:** a button that wouldn't wrap on Templates pages, and a long file name in the owner's activity table on `/portal`.
Linux's fallback font is wider, so the laptop didn't show either until the test forced a wide font. Earlier failures below stay as recorded.

**Laptop-only files (nothing here is required to run the site; don't delete until the checks at the end are done):** `BUS3221_Oct6_Build_Note_Swann.docx`
(not on GitHub; keep or back up); `intake/intake.db` (4 rooms, all named SYNTHETIC); `evidence/evidence.db` (11 rows; `evidence/evidence.csv` has the same count, contents not compared)
and one saved page in `evidence/sources/`; `test-artifacts/`; `.venv/`.

Branch history: `client-ready` reached `2d14735` on `main`; earlier local branches are all contained in `main`. Tested code for the laptop runs below: `825c46a`.

Setup and procedures: [runbook-real-client.md](runbook-real-client.md). Where each record lives: [records-architecture.md](records-architecture.md).

## Checklist

### Implemented and verified (automated tests, synthetic data, local)
| Requirement | Evidence |
|---|---|
| Accounts and real uploads closed on the demo and on any unprepared server; a Neon database counts for nothing | `test_deployment.py` |
| Email queue: states, bounded retries, duplicate protection, worker on its own connection, sealed links, no private content | `test_mail.py` (fake transport, capture files) |
| Registration creates a pending identity with no access; same answer for new and existing emails; forged fields ignored | `test_accounts.py`, `test_portal.py` 1d and 1e |
| Email verification; forgotten password for an existing account, ending every session and not signing in | `test_accounts.py`, `test_journey.py` |
| Tokens: expired, revoked, reused, wrong purpose, and 6 used at once (exactly one succeeds) | `test_accounts.py` |
| Invitations: new account; existing account must sign in and keeps its password; wrong account refused; room comes only from the invitation | `test_accounts.py` |
| Account settings, password and email change, sign out everywhere, idle and absolute expiry, immediate disable | `test_accounts.py`, `test_journey.py` |
| MFA: enrollment, challenge, replay refused, throttling, recovery codes, staff and shell recovery, logged, secrets encrypted | `test_accounts.py` (codes generated by pyotp) |
| Staff approval: verified email required, logged, repeatable, one room, staff only, fresh sign-in | `test_accounts.py` |
| Onboarding read from records; no way to tick an NDA | `test_accounts.py`, `test_browser.py` |
| Upload, refusal, processing state, replacement with reason, duplicates, questions and answers, release and owner download | `test_journey.py`, `test_browser.py` |
| Default deny, cross-client refusal, CSRF, unsafe redirects, read-only View as client | `test_portal.py`, `test_accounts.py` |
| Durable throttling; spoofed `X-Forwarded-For` ignored | `test_accounts.py` |
| Staff hub, failed-mail retry, real and test inquiries kept apart, shared admin password refused on a server | `test_accounts.py`, `test_prospects.py` |
| Layout, labels and reachable controls at 390, 768, 1024, 1440; Templates at 768 | `test_browser.py` |
| Upgrade from code at `8548d9a`; rollback; backup and restore together; copy works with originals gone; files changing mid-backup | see "Migration and recovery" |

### Implemented but not verified
- **A real SMTP provider.** The adapter was tested against a stand-in for Python's mail library, never a real server.
- **A real authenticator app** scanning the QR code. Only generated codes were used.
- **The current review branch's own Linux/browser CI.** The merged application has successful cloud checks as noted above;
  those results do not validate newly prepared review changes.
- **`TRUSTED_PROXY_HOPS=1` on Render.** Render's actual `X-Forwarded-For` behaviour hasn't been checked; the runbook says how.
- **Screen readers.** Labels, alerts and keyboard focus are tested; no screen reader has been used.
- **The deployed mail worker, storage marker and staging Blueprint** on a real server.

### Incomplete
- **Delivered status** can only be recorded by hand (`flask mail-event`), because plain SMTP reports nothing back. No provider webhook is built.
- **Password checks** use a short built-in list, not a breached-password service.
- **Privacy and retention wording** is accurate to the code, but nobody has approved it, and there is no retention schedule to describe.
- **Older items recorded in the merged base:** Excel via Documents counts a template's example row; template drafts aren't redacted; year rollover loses a column; marker spoofing and small status and autosave races in Templates. The current review prepares example-row ingestion, stale-year workbook rejection, format recognition and client autosave/status fixes; do not treat them as deployed or open duplicate tasks. Existing saved-draft year rollover remains unresolved and needs explicit year/retention handling; rejecting old workbooks does not migrate stored drafts. [Issue #8](https://github.com/andrewswann130-glitch/Project-M-A/issues/8) tracks the draft data-handling boundary. The demo's duplicate add-back overlap, signed-in `$3,500` wording, and missing approved Luke/team details still need deliberate follow-up; this review does not change pricing or invent biographies.

### Blocked by external configuration or decisions
See "External setup required".

## Historical laptop test results

All at `825c46a`. Tree clean except the untracked `BUS3221_Oct6_Build_Note_Swann.docx` (not ours) and this document. Python 3.14.7. Web fonts blocked in browser checks.

| Run | Command | Environment | Passed | Failed | Skipped |
|---|---|---|---|---|---|
| A | `python -m pytest tools/tests -q -rs` | project `.venv`, no Playwright | 305 | **1** | 24 |
| B (the required one) | same, with `TIEOUT_REQUIRE_BROWSER=1 TIEOUT_BROWSER_CHANNEL=chrome` | scratch venv, Playwright 1.64.1, local Chrome | 326 | 0 | 4 |
| C | same as A, excluding `test_browser.py` | project `.venv` | 306 | 0 | 3 |
| D, E | same as A, with `-rfEs --junitxml` | project `.venv` | 306 each | 0 | 24 each |
| Browser only, ×3 | `pytest tools/tests/test_browser.py -q`, required browser | scratch venv, Chrome (`0802c7b`) | 21 each | 0 | 0 |
| Lint | `flake8 tools --select=E9,F63,F7,F82` | project `.venv` | 0 errors | | |

**Skip reasons:** 21 Playwright isn't installed in `.venv` (these run in B). 3 the Pruitt practice files aren't in the repo. 1 in B only: Streamlit isn't installed in the scratch venv (that test runs in A, C, D and E). The earlier counts of 151 and 16 were smaller because they predate this work.

## Intermittent failures

| What | Status | Evidence |
|---|---|---|
| One unnamed test failed in run A | **Intermittent, cause unknown.** My command filtered out its name, so I can't say which test. Three later non-browser runs were clean. That run took 21m42s against about 7m normally, which suggests the machine was slowed or asleep, but that isn't established. Tests that depend on the clock (two-step codes, the mail worker) are candidates, nothing more. | None. Full logs are now kept: `test-artifacts/repeat-runs/` |
| `test_layouts_at_each_width`, sideways scroll at 768 on `/value` | **Cause established and fixed.** A threaded server let a page and its stylesheet use the one SQLite connection at once. The stylesheet got a 500 and the page laid out wrong. Reproduced: 240 requests gave 67 errors before the fix and none after. Production already runs one thread; a lock now makes that true on any server, including the local site. | `test-artifacts/KEEP_threaded_server_css_500/` |
| `test_staff_actions_stay_reachable_on_narrow_screens`, ran 725s | **Laptop sleep, from the browser's own error:** `ERR_NETWORK_IO_SUSPENDED`. Not a site fault. | `test-artifacts/KEEP_laptop_sleep_network_suspended/` |
| The earlier failure of `test_layouts_at_each_width` in a 13m25s run | **Not established.** I deleted its artifacts before looking, which was my mistake. The two causes above are plausible, and neither is proven for that run. Google Fonts was never shown to be the cause. | None |

Folder timestamps on the artifacts are out of order because the system clock moved overnight. Each failed browser test now saves its screenshot, trace, console errors, slow and failed requests, server log and original error separately, so one failing can't lose the others.

**Templates at 768:** the fix (`8178b3a`, `.sheet-wrap` `position: relative`) is in this branch. Removing it makes `test_templates_tables_stay_inside_the_page_at_768` fail, on `payroll`; restoring it makes it pass.

## Migration and recovery

Run on disposable synthetic copies, with a database built by the real older code (`8548d9a`: schema 5, 26 documents, 8 add-backs, 1 released report, 1 outstanding invitation).

- **Upgrade to schema 6:** integrity check and foreign keys clean; every count kept. Old passwords work; owner file and report downloads work; the outstanding invitation still works.
- **Calculations:** add-backs, computed earnings, tie-out, value range and readiness are identical before and after.
- **Mail:** the raw invitation link is gone from the old outbox, and old rows stay unsent.
- **Failed upgrade:** leaves the old table in place. Upgrading twice changes nothing. Pre-v6 sessions end.
- **Rollback:** restoring the pre-upgrade backup into a new folder and running the older code works (26 of 26 files verified, schema 5).
- **Unsafe path, tested on a copy:** older code on an upgraded database lets a password alone past two-step sign-in, and rewrites the schema label to 5. **Never do this.** The current code refuses a newer database; older code can't.
- **Backup:** a restored copy runs and serves files after the originals are destroyed. A file that vanishes or changes mid-backup stops it with nothing saved; a newer file with no record does no harm. Restore refuses to overwrite. Concurrency was simulated by changing files during the copy step, not with live traffic.

## Integration plan (historical: written before the merge, and since carried out)

1. `client-ready` contains everything: Luke's Templates work (`2709631`, authorship intact), the fixes (`d2d0df2`), the integration merge (`a2aa513`), the photo redesign (`8fd42e4`), PR #3 through `78ed18c`, and this work.
2. Push `client-ready` as a branch so GitHub's Linux CI runs. Pushing a branch shouldn't deploy anything.
3. Merge to `main` only after Andrew and Luke have read it. **A push to `main` appears to go live on the demo regardless of test results:** a commit with a failing test went live about 90 seconds after a push, despite `autoDeployTrigger: checksPass`. Check the setting in Render's dashboard first.
4. Leave `origin/chore/github-agent-workflow` alone until someone identifies it. I don't know who made it.

## External setup required

| Item | Who | What it unlocks |
|---|---|---|
| Mail provider, SMTP credentials, sending domain with its DNS records | Andrew | `SMTP_HOST`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `MAIL_FROM` |
| Paid Render service and disk, for staging then real clients | Andrew, after checking the cost | `render-staging.yaml`, `render-real-client.yaml` |
| The site's https address | Andrew | `PUBLIC_BASE_URL` |
| A monitored support address, and phone if wanted | Andrew and Luke | `TIEOUT_CONTACT_EMAIL`, `TIEOUT_CONTACT_PHONE`. The default `team@tieout.example` isn't real, and a server won't open without this |
| Approved NDA and engagement letter | Team, with an adviser or the course | Real uploads stay closed per room until a signed NDA is recorded |
| Approved privacy wording and a retention schedule | Team | `/privacy` |
| Encrypted off-server backup location and schedule | Andrew | Runbook, "Before the first real record" |
| A decision on unencrypted originals on the disk | Team | File-level encryption isn't built, and `/privacy` says so |
| Adviser or course sign-off on real financial records | Team | Launch |
| Luke's approved name and role | Luke | Team section |

## Launch checklist (do these on the real environment, in order; all open)

1. CI passes on the pushed branch, and Render's deploy gate is confirmed or corrected.
2. Staging created. `init-storage` run after checking the disk, and `/ops` shows no problems.
3. A real test email reaches a team inbox, and the queue row reads Accepted. A bounce shows as failed.
4. The full journey is run by hand on staging: register, verify, approve, upload, replace, answer, release, reset, MFA with a real phone, disable.
5. Proxy hops confirmed from the activity log. Secure cookies and https confirmed.
6. Restart and redeploy staging: accounts and files survive. Detach the disk: everything closes.
7. `prove-restore` on the real-client server. A separate restore from the off-server copy.
8. Real-client server: unique staff accounts with MFA, unique secrets, `ACCOUNT_SECRETS_KEY` stored separately, no demo data.
9. Agreements, privacy wording and adviser sign-off in hand. Only then `ACCOUNTS_ENABLED=true`.

## Screenshots

Regenerate with the Run B command plus `TIEOUT_KEEP_SCREENS=1`; they land in `test-artifacts/client-flows/` (not committed), at 1440 and 390 where it matters. All show a SYNTHETIC room.
