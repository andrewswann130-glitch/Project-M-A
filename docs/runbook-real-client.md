# Real-client deployment runbook

**Real-client status: prepared, not verified as deployed.** The public demo is already hosted in the cloud;
that does not establish a real-client service, persistent storage, working email or protected backups.
Passing tests does not complete the launch checks below. See `client-ready-handoff.md` for dated observations.

## The two deployments

| | Public demo (last recorded live setup) | Prepared real-client configuration (`render-real-client.yaml`) |
|---|---|---|
| Service | `tieout-app` (not Blueprint-managed) | `tieout-clients` |
| `DEMO_MODE` | `true` | `false` |
| Data | `/tmp/tieout`, rebuilt from `practice/` at every start | `/var/data/tieout` on a persistent disk |
| Records | SYNTHETIC only | Real owners |
| Deploys | Last recorded as On Commit, without waiting for CI; verify the actual service setting | By hand, after approval, passing checks and a backup |
| Secrets, inquiries | Its own | Its own; never shared |

`render.yaml` separately declares a service named `tieout`; it does not configure the manually created
`tieout-app` service. A checked-in Blueprint is configuration, not proof that Render applied it. Before
changing a deployment, identify its service ID, actual URL, linked branch, database/disk dependencies and
Blueprint ownership. Do not create another service to resolve a naming mismatch. Record the deployed
commit from `/healthz` and the observed settings; preserve any unique data before retiring a duplicate.

**Why SQLite stays:** the app shares one SQLite connection, and one small team uses it. One instance, one worker
and one disk are the simplest setup that fits. The trade-offs: a restart or deploy briefly takes the site down,
and it can't run several instances.

## Startup safeguards
On Render, or with `TIEOUT_DEPLOYMENT=real-client`, a non-demo server won't start unless all of these hold
(`config.deployment_problems`):
- `SECRET_KEY` is set and at least 32 characters
- `ACCOUNT_SECRETS_KEY` is set, at least 32 characters, and differs from `SECRET_KEY`
- `PUBLIC_BASE_URL` is this site's https address
- `TRUSTED_PROXY_HOPS` is at least 1
- `ADMIN_PASSWORD` is **unset** (inquiries are read through named staff accounts with MFA)
- `MAIL_PROVIDER` isn't `capture`
- `DATA_DIR` is absolute, writable and not temporary (`/tmp`, `/var/tmp`, `/dev/shm`, the system temp folder)
- `SECURE_COOKIES` is on
- `DEMO_ALLOW_UPLOADS` is off

It can't detect that a secret was reused from the demo. Check that by hand below.

## Opening for accounts and real records
A server that has started is still closed: no registration, invitations to real rooms, or real uploads. `/ops` lists what's
missing (`config.opening_problems`). Turning off `DEMO_MODE` opens nothing, and a Neon `DATABASE_URL` proves nothing: it holds
inquiries only. To open, all of these must hold:
- `ACCOUNTS_ENABLED=true`
- `MAIL_PROVIDER=smtp`, with `SMTP_HOST`, `MAIL_FROM` and a working `SMTP_SECURITY` (`starttls` or `ssl`)
- `TIEOUT_CONTACT_EMAIL` is a confirmed, monitored address (clients are told to use it)
- the storage marker exists: `python -m intake.backup init-storage --data-dir /var/data/tieout --deployment real-client`, run once
  after `df -h` shows the disk. If the disk later fails to attach, the marker is gone and everything closes again.
- real-client only: off-site backups set up, with one succeeding in the last 48 hours (below)
- real-client only: a restore from that off-site copy proved in the last 90 days: `python -m intake.offsite prove-restore`

Staging (`render-staging.yaml`) follows the same rules, holds SYNTHETIC rooms only, and never takes real uploads.

## Off-site backups
The server backs itself up once a day: database and stored files, encrypted before upload, to any S3-compatible store. The newest 30 are kept (`BACKUP_KEEP`). The provider only sees ciphertext. Each result shows on `/ops`, and a real-client server closes if none has succeeded in 48 hours.

Set `BACKUP_S3_BUCKET`, `BACKUP_S3_ACCESS_KEY`, `BACKUP_S3_SECRET_KEY`, `BACKUP_ENCRYPTION_KEY`, plus `BACKUP_S3_ENDPOINT` and `BACKUP_S3_REGION` where the provider needs them. Limit the access key to that one bucket.

**Store a copy of `BACKUP_ENCRYPTION_KEY` and `ACCOUNT_SECRETS_KEY` somewhere other than Render and the bucket,** such as a password manager both founders can reach. Without the backup key the backups can't be read, and nobody can recover it. Render's disk snapshots are separate and don't replace this.

Commands, from a shell on the server:
```
python -m intake.offsite run
python -m intake.offsite list
python -m intake.offsite prove-restore
python -m intake.offsite restore --name <file> --target /new/empty/folder
```
A restore only goes into a new, empty folder. To put it into service, point `DATA_DIR` at that folder and restart. The automatic check doesn't replace practicing this: do a full restore once before the first real record, and again every 90 days.

## AI review (optional)
Set `ANTHROPIC_API_KEY` (in Render, `sync: false`) to turn on AI document review. With it set, staff get an
**AI reconciliation** page in each data room: Claude reads the room's documents, reconciles the P&Ls to the tax
returns and bank deposits, and flags what doesn't agree — every figure cited back to the document it came from, a
number in no document shown as needing a person. Without the key, the page says AI is off and the app runs normally.

Routine document sorting for owner uploads is separate and default-off for real rooms. It only opens when all of these
are true: `ROUTINE_MODEL_REAL_UPLOADS_ENABLED=true`, `ROUTINE_MODEL_PROVIDER` names the provider in disclosures, and
the routine destination variables (`OPENWEIGHT_BASE_URL`, `OPENWEIGHT_API_KEY`, `OPENWEIGHT_MODEL`) are set. Even then,
real-room uploads use the routine model only after the owner has signed the current agreement text/hash that names that
provider. Synthetic practice rooms are unaffected.

Before enabling it on real records, two decisions are yours, not the code's:
- **Disclosure and consent.** The working copies sent to Anthropic are redacted of SSNs, EINs and account numbers, but
  they are still the owner's real financial records going to a third-party API. The privacy page
  (`templates/privacy.html`, "Automated help (AI review)") discloses this; the **engagement/NDA wording must also say it
  and get the owner's agreement** before their documents are processed. If routine-model sorting is enabled for real
  uploads, the same disclosure/consent requirement applies to the named routine provider. This is the
  "approve the NDA/engagement wording" gate in `docs/client-ready-handoff.md`.
- **Cost.** Each run is a few cents on Sonnet; it only runs when a staff member clicks it. A person reviews the result
  before anything is released.

## Email
Requests only add to the `outbox` table; a thread started in `wsgi.py` delivers. Any SMTP provider works. `flask send-mail` delivers
once by hand. Failed messages appear on `/ops`, with **Try again** for plain notices. A message that carried a secure link can't be
resent, because the link wasn't kept: issue a new invitation or reset.

"Accepted" means the provider took it, not that it arrived. To record what a provider reports:
`flask --app intake.wsgi mail-event <id> delivered` (or `failed`). Plain SMTP reports nothing, so most rows stay "accepted".

Keep `ACCOUNT_SECRETS_KEY` with the backups, separately from them. It encrypts authenticator secrets and queued links. If it's lost,
everyone with two-step sign-in must be reset, and queued secure links fail visibly.

## Proxies
`TRUSTED_PROXY_HOPS` says how many proxies add to `X-Forwarded-For`. The app takes the entry that many from the right, because the
left end can be anything a visitor typed. Before opening, confirm the value on the real host: sign in with a wrong password, and
check that the address on the "login failed" row of the activity log is your own. If it's a proxy's, adjust the number.

## Two-step sign-in and lost phones
On a server, staff can do nothing until two-step sign-in is on. Owners choose. Someone who lost their phone uses a recovery code. With none left:
1. Another staff member confirms it's them by a channel already on record, then uses **Reset two-step** on `/ops`, giving the reason.
2. If no other staff member can, someone with shell access runs `flask --app intake.wsgi reset-mfa <email> --reason "how you confirmed it"`.
Both are logged and end every session. There's no other way around it.

## First setup
1. Create a Render Blueprint from `render-real-client.yaml`. **Your decision: plan and disk cost.**
2. Enter `PUBLIC_BASE_URL` and the mail settings. Leave `ADMIN_PASSWORD` unset. If using Neon for inquiries, create a separate database for `DATABASE_URL`.
3. In the Render shell, confirm the disk is mounted: `df -h /var/data`
4. Create each staff account (registration never makes staff, and the password prompt stays out of logs):
   `cd tools && python -m flask --app intake.wsgi create-staff`
5. Sign in. Confirm no demo room or demo login exists, and the demo banner is absent.
6. Take a backup, restore it elsewhere, and verify it (below) before any real record arrives.

## Database migrations
Migrations run on start, in `store.connect` and `portal_db.migrate`. Take a backup before every deploy.

Schema v6 (accounts) adds tables and columns, and it also **rebuilds `users`** once, because SQLite can't change a CHECK constraint.
Every row is kept in a single transaction, and a failure leaves the old table in place. Existing accounts count as email-verified.
Sessions from before v6 end, so everyone signs in again. Old outbox rows are marked `not_sent` and have any raw invitation link removed.

## Rolling back
**Never run older code on an upgraded database.** Code before v6 doesn't enforce two-step sign-in, so a password alone would get past
it, and it would write unencrypted links to the outbox. This was tested on a disposable copy. The current code refuses a database newer than itself; older code can't.

To go back: stop the service, restore the pre-upgrade backup into a **new** folder, point `DATA_DIR` at that folder, and deploy the older commit.
Anything recorded since that backup isn't in it, so note what happened since first. A restored server needs the same `ACCOUNT_SECRETS_KEY` for two-step sign-in to keep working.

## Deploying
1. Obtain human approval for the exact release and inspect its actual passing checks. Do not rely on Render
   to wait: a deployment before CI completion was observed on the demo.
2. `python -m intake.backup create --data-dir /var/data/tieout --out /var/data/backups`
3. Copy that archive off the server, encrypted, and retain the compatible application commit and schema version.
4. Deploy the approved commit from the Render dashboard, then check `/healthz` and sign in.
5. If rollback is needed, follow the single **Rolling back** procedure above. Never pair older code with
   the upgraded database or restore over the live folder.

## Backups
`python -m intake.backup create` copies `intake.db` and `inquiries.db` with SQLite's backup API, so it is safe while
the site runs, plus all of `uploads/` (owner originals and released reports), with a checksum manifest.

- **Protection:** the archive holds owner records in the clear and is written readable only by its owner. Encrypt it
  before it leaves the server, for example `age -p archive.tar.gz > archive.tar.gz.age`, and keep the passphrase out
  of the repo and off the server. **Your decision: tool and where backups live.** A disk snapshot on the same provider
  doesn't replace an off-site copy.
- **Schedule:** the optional off-site worker described above runs daily only when its provider and encryption settings are configured. The local archive command alone schedules nothing. Verify a successful provider upload and restore before relying on either path.
- **Not included:** a Neon inquiry database, if used. Use Neon's own backups or `pg_dump`.

## Restoring and proving a backup works
```
python -m intake.backup restore --archive tieout-backup-....tar.gz --target /new/empty/folder
python -m intake.backup verify --data-dir /new/empty/folder
```
Restore refuses any folder that isn't empty, checks every file against the manifest, repoints stored-file paths, then
verifies integrity and each file's checksum. `tools/tests/test_deployment.py` runs this end to end on synthetic data,
then signs in to the restored copy and checks document access, room boundaries, permissions and release state.

## What is actually stored, and for how long
| What | Where | Kept until |
|---|---|---|
| Original files owners upload through the portal | `DATA_DIR/uploads/<room uid>/`, **unencrypted on the disk** | Staff purge. Withdrawn and replaced versions stay until then |
| Redacted working text | `documents` | Purge of its file |
| Files staff add directly in the data room | Redacted text only; the original isn't kept | The room's life |
| Template and questionnaire text | `template_drafts`, `questionnaire`: as typed, **not redacted** | Purge clears a draft that made the purged file |
| Activity log | `access_log` | Kept, including after a purge |
| Backups | Wherever you put them | **Purged data stays in older backups until they expire** |

**Deleting a client's data today** is file by file with staff purge. There is no one-step "delete this room". **Your
decision: a written retention period** and how long backups are kept, since that sets when purged data is truly gone.
Tell owners the real answer.

## Invitations and notifications
The SMTP adapter and queued-email worker exist, but no real provider or delivery was verified in the recorded
deployment. Queueing an invitation is not proof that it was sent. On a prepared server, issue a fresh invitation
through the existing account flow and verify the provider's response. Do not promise a copyable raw link after
the encrypted link has been accepted and erased; follow the **Email** section for retry limits and replacements.
Invitations remain single-use and expire. Real accounts remain closed until their launch requirements are met.

## Before the first real record
Your decisions and actions; none of them can be done from the repo:
1. Create the paid service and disk, and accept the cost.
2. Decide where encrypted backups live and how often they run, then run one real restore there.
3. Set retention periods, and align the NDA and engagement letter with the storage table above.
4. Decide whether unencrypted originals on the disk are acceptable. Disk-level encryption depends on the provider;
   file-level encryption isn't built.
5. Get adviser or course sign-off on handling real financial records and identifiers.
6. Create staff accounts with unique passwords, for each team member.
