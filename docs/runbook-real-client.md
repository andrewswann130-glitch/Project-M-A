# Real-client deployment runbook

**Status: prepared, not deployed.** No paid service has been created, no real records are connected, and the
public demo is unchanged. Passing tests does not make this production-ready: see "Before the first real record".

## The two deployments

| | Public demo (`render.yaml`) | Real clients (`render-real-client.yaml`) |
|---|---|---|
| Service | `tieout` | `tieout-clients` |
| `DEMO_MODE` | `true` | `false` |
| Data | `/tmp/tieout`, rebuilt from `practice/` at every start | `/var/data/tieout` on a persistent disk |
| Records | SYNTHETIC only | Real owners |
| Deploys | Automatically after CI passes | By hand, after a backup |
| Secrets, inquiries | Its own | Its own; never shared |

**Why SQLite stays:** the app shares one SQLite connection, and one small team uses it. One instance, one worker
and one disk are the simplest setup that fits. The trade-offs: a restart or deploy briefly takes the site down,
and it can't run several instances.

## Startup safeguards
On Render, or with `TIEOUT_DEPLOYMENT=real-client`, a non-demo server won't start unless all of these hold
(`config.deployment_problems`):
- `SECRET_KEY` is set and at least 32 characters
- `DATA_DIR` is absolute, writable and not temporary (`/tmp`, `/var/tmp`, `/dev/shm`, the system temp folder)
- `SECURE_COOKIES` is on
- `ADMIN_PASSWORD` is set
- `DEMO_ALLOW_UPLOADS` is off

It can't detect that a secret was reused from the demo, or that a disk is actually attached at `DATA_DIR`. Check
both by hand below.

## First setup
1. Create a Render Blueprint from `render-real-client.yaml`. **Your decision: plan and disk cost.**
2. Enter a new `ADMIN_PASSWORD`. If using Neon for inquiries, create a separate database for `DATABASE_URL`.
3. In the Render shell, confirm the disk is mounted: `df -h /var/data`
4. Create each staff account (there is no public sign-up, and the password prompt stays out of logs):
   `cd tools && python -m flask --app intake.wsgi create-staff`
5. Sign in. Confirm no demo room or demo login exists, and the demo banner is absent.
6. Take a backup, restore it elsewhere, and verify it (below) before any real record arrives.

## Database migrations
Migrations run on start, in `store.connect` and `portal_db.migrate`: new tables and added columns only. They never
drop or rewrite data. Take a backup before every deploy.

## Deploying
1. `python -m intake.backup create --data-dir /var/data/tieout --out /var/data/backups`
2. Copy that archive off the server, encrypted.
3. Deploy the commit from the Render dashboard, then check `/healthz` and sign in.

## Rolling back
Redeploy the previous commit from Render's deploy list. Added columns are harmless to older code, so the database
usually needs no change. If a release damaged data, restore a backup to a **new** folder, verify it, stop the site,
then point `DATA_DIR` at the restored folder. Never restore over the live folder.

## Backups
`python -m intake.backup create` copies `intake.db` and `inquiries.db` with SQLite's backup API, so it is safe while
the site runs, plus all of `uploads/` (owner originals and released reports), with a checksum manifest.

- **Protection:** the archive holds owner records in the clear and is written readable only by its owner. Encrypt it
  before it leaves the server, for example `age -p archive.tar.gz > archive.tar.gz.age`, and keep the passphrase out
  of the repo and off the server. **Your decision: tool and where backups live.** A disk snapshot on the same provider
  doesn't replace an off-site copy.
- **Schedule:** nothing runs on its own yet. **Your decision: how often**, plus a Render cron job or a manual habit.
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
No email provider is configured, so **nothing is emailed**. Invitations and notifications are recorded in the room's
outbox, marked unsent. The manual process: copy the invitation link from the Client portal page and send it yourself.
Use a channel you'd trust with a password-setup link. Links are single-use and expire.

## Before the first real record
Your decisions and actions; none of them can be done from the repo:
1. Create the paid service and disk, and accept the cost.
2. Decide where encrypted backups live and how often they run, then run one real restore there.
3. Set retention periods, and align the NDA and engagement letter with the storage table above.
4. Decide whether unencrypted originals on the disk are acceptable. Disk-level encryption depends on the provider;
   file-level encryption isn't built.
5. Get adviser or course sign-off on handling real financial records and identifiers.
6. Create staff accounts with unique passwords, for each team member.
