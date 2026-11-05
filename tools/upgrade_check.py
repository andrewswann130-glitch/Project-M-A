"""Upgrade check on disposable, synthetic data: builds a database with the ACTUAL older code, upgrades it with the current code,
compares add-backs and computed results, then exercises rollback and the unsafe path. Never point this at a real database.

    git archive <old commit> tools practice finance | tar -x -C /tmp/old_tree
    python tools/upgrade_check.py /tmp/old_tree . /tmp/upgrade_work
"""
import json, os, shutil, subprocess, sys, textwrap
from pathlib import Path

old, new, work = map(Path, sys.argv[1:4])
shutil.rmtree(work, ignore_errors=True); work.mkdir(parents=True)
live = work / "live"; live.mkdir()
PY = sys.executable
PW = "correct-horse-battery"


def run(tree, code, data_dir=live, check=True):
    env = {**os.environ, "PYTHONPATH": str(tree / "tools"), "DEMO_MODE": "", "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([PY, "-c", textwrap.dedent(code), str(data_dir)], env=env, capture_output=True, text=True, encoding="utf-8", cwd=str(work))
    if check and r.returncode:
        print(r.stdout[-1500:]); print(r.stderr[-2500:]); raise SystemExit("step failed")
    return r


SEED = """
import sys, json, io
from pathlib import Path
from datetime import date
from intake import config, store, demo, portal_db, auth, analysis
from intake.web import create_app
d = Path(sys.argv[1])
cfg = config.Settings(secret_key='s'*40, demo_mode=True, demo_allow_uploads=False, data_dir=d, port=0, admin_password=None, database_url=None, secure_cookies=False, demo_staff_password='correct-horse-battery', demo_owner_password='correct-horse-battery')
app = create_app(d/'intake.db', settings=cfg); app.config['CSRF_ENABLED'] = False
conn = store.connect(d/'intake.db')
staff = app.test_client(); assert staff.post('/login', data={'email': demo.DEMO_STAFF[0], 'password': 'correct-horse-battery'}).status_code == 302
owner = app.test_client(); assert owner.post('/login', data={'email': demo.DEMO_OWNER[0], 'password': 'correct-horse-battery'}).status_code == 302
room = next(c for c in store.clients(conn) if c['name'] == demo.ROOM_NAME)
owner.post('/portal/upload', data={'files': (io.BytesIO(b'Month,Revenue\\nJan,100\\n'), 'SYNTHETIC-pl.csv')}, content_type='multipart/form-data')
assert staff.post(f"/demo/c/{room['uid']}/releases", data={'kind': 'sell_ready_report'}).status_code == 302
assert staff.post(f"/demo/c/{room['uid']}/invite", data={'name': 'Waiting Person', 'email': 'waiting@example.test'}).status_code == 302
out = conn.execute("SELECT body FROM outbox WHERE kind='invite'").fetchone()[0]
token = out.split('/invite/')[1].split()[0]
a = analysis.run(conn, room['id'], date(2026, 9, 30))
print(json.dumps({'token': token, 'schema': conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0],
  'users': conn.execute('SELECT COUNT(*) FROM users').fetchone()[0], 'docs': conn.execute('SELECT COUNT(*) FROM documents').fetchone()[0],
  'adj': [tuple(r) for r in conn.execute('SELECT id, label, amount, status, year FROM adjustments ORDER BY id')],
  'files': conn.execute('SELECT COUNT(*) FROM owner_files').fetchone()[0], 'rel': conn.execute('SELECT COUNT(*) FROM releases').fetchone()[0],
  'sde': repr(a.get('sde') if isinstance(a, dict) else None), 'tieout': repr((a['tie'], a['value'], a['readiness']))}))
"""
print("1. built with older code:")
before = json.loads(run(old, SEED).stdout.strip().splitlines()[-1])
print({k: (v if k not in ("adj", "token", "sde", "tieout") else "...") for k, v in before.items()}, "adjustments:", len(before["adj"]))
assert before["schema"] == "5"

print("2. backup before the upgrade (current code's backup tool):")
archive = run(new, """
import sys
from pathlib import Path
from intake import backup
print(backup.create(Path(sys.argv[1]), Path(sys.argv[1]).parent/'archives'))
""").stdout.strip().splitlines()[-1]
print("  ", Path(archive).name)

UP = """
import sys, json, io
from pathlib import Path
from datetime import date
from intake import config, store, demo, portal_db, auth, analysis, notify, accounts, backup
from intake.web import create_app
d = Path(sys.argv[1])
token = %r
cfg = config.Settings(secret_key='s'*40, demo_mode=False, demo_allow_uploads=False, data_dir=d, port=0, admin_password=None, database_url=None, secure_cookies=False, secrets_key='k'*40, accounts_enabled=True, mail_provider='capture')
app = create_app(d/'intake.db', settings=cfg); app.config['CSRF_ENABLED'] = False
conn = store.connect(d/'intake.db')
res = {}
res['schema'] = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0]
res['fk_check'] = len(conn.execute('PRAGMA foreign_key_check').fetchall())
res['integrity'] = conn.execute('PRAGMA integrity_check').fetchone()[0]
res['outbox_raw_token_left'] = conn.execute("SELECT COUNT(*) FROM outbox WHERE body LIKE ?", ('%%' + token + '%%',)).fetchone()[0]
res['outbox_status'] = sorted({r[0] for r in conn.execute('SELECT status FROM outbox')})
staff = app.test_client(); owner = app.test_client()
res['staff_old_password_login'] = staff.post('/login', data={'email': demo.DEMO_STAFF[0], 'password': 'correct-horse-battery'}).status_code
res['owner_old_password_login'] = owner.post('/login', data={'email': demo.DEMO_OWNER[0], 'password': 'correct-horse-battery'}).status_code
room = next(c for c in store.clients(conn) if c['name'] == demo.ROOM_NAME)
res['owner_verified'] = bool(portal_db.user_by_email(conn, demo.DEMO_OWNER[0])['email_verified_at'])
res['owner_home'] = owner.get('/portal').status_code
f = next(x for x in portal_db.files(conn, room['id']) if x['original_name'] == 'SYNTHETIC-pl.csv')
dl = owner.get('/portal/files/' + f['id']); res['owner_file'] = (dl.status_code, dl.data[:5].decode())
rel = portal_db.releases(conn, room['id'], active_only=True)[0]
dl = owner.get(f"/portal/reports/{rel['id']}"); res['owner_report'] = (dl.status_code, dl.data[:2].decode())
res['staff_addbacks'] = staff.get(f"/demo/c/{room['uid']}/addbacks").status_code
res['staff_overview'] = staff.get(f"/demo/c/{room['uid']}/overview").status_code
res['staff_ops'] = staff.get('/ops').status_code
res['old_invite_page'] = app.test_client().get('/invite/' + token).status_code
inv = app.test_client(); res['old_invite_accept'] = inv.post('/invite/' + token, data={'password': 'synthetic long passphrase', 'confirm': 'synthetic long passphrase'}).status_code
res['old_invite_portal'] = inv.get('/portal').status_code
notify.deliver_due(conn, cfg); res['old_outbox_rows_sent'] = conn.execute("SELECT COUNT(*) FROM outbox WHERE status IN ('accepted','delivered')").fetchone()[0]
a = analysis.run(conn, room['id'], date(2026, 9, 30))
res['adj'] = [tuple(r) for r in conn.execute('SELECT id, label, amount, status, year FROM adjustments ORDER BY id')]
res['sde'] = repr(a.get('sde') if isinstance(a, dict) else None); res['tieout'] = repr((a['tie'], a['value'], a['readiness']))
res['users'] = conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]; res['docs'] = conn.execute('SELECT COUNT(*) FROM documents').fetchone()[0]
res['files'] = conn.execute('SELECT COUNT(*) FROM owner_files').fetchone()[0]; res['rel'] = conn.execute('SELECT COUNT(*) FROM releases').fetchone()[0]
res['verify'] = backup.verify(d)['ok']
print(json.dumps(res))
""" % before["token"]
print("3. upgraded with current code:")
after = json.loads(run(new, UP).stdout.strip().splitlines()[-1])
for k, v in after.items():
    if k not in ("adj", "sde", "tieout"):
        print("  ", k, "=", v)
assert before['sde'] != 'None' and before['tieout'] != 'None'
print('   earnings compared:', before['sde'][:120])
print("   add-backs identical:", [list(x) for x in before["adj"]] == after["adj"], "| computed earnings identical:", before["sde"] == after["sde"], "| tie-out identical:", before["tieout"] == after["tieout"])

print("4. rollback: restore the pre-upgrade backup to a new folder, run the OLDER code on it:")
target = work / "rolled-back"
print("   restore:", {k: v for k, v in json.loads(run(new, f"""
import sys, json
from pathlib import Path
from intake import backup
print(json.dumps(backup.restore(Path({str(archive)!r}), Path({str(target)!r}))))
""").stdout.strip().splitlines()[-1]).items() if k in ("ok", "files_verified")})
OLD_RUN = """
import sys
from pathlib import Path
from intake import config, store, demo, portal_db
from intake.web import create_app
d = Path(sys.argv[1])
cfg = config.Settings(secret_key='s'*40, demo_mode=False, demo_allow_uploads=False, data_dir=d, port=0, admin_password=None, database_url=None, secure_cookies=False)
app = create_app(d/'intake.db', settings=cfg); app.config['CSRF_ENABLED'] = False
c = app.test_client(); print('login', c.post('/login', data={'email': demo.DEMO_OWNER[0], 'password': 'correct-horse-battery'}).status_code, 'portal', c.get('/portal').status_code)
conn = store.connect(d/'intake.db'); print('schema', conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0])
"""
print("  ", run(old, OLD_RUN, target).stdout.strip().replace("\n", " | "))

print("5. what happens if someone points OLDER code at the UPGRADED database (a disposable copy):")
risky = work / "older-code-on-v6"
shutil.copytree(live, risky)
OLD_ON_V6 = """
import sys
from pathlib import Path
from intake import config, store, demo, portal_db, auth
from intake.web import create_app
import sqlite3
d = Path(sys.argv[1])
raw = sqlite3.connect(d/'intake.db')
raw.execute("UPDATE users SET mfa_enabled_at='2026-11-04', mfa_secret_sealed='x' WHERE email=?", (demo.DEMO_OWNER[0],)); raw.commit(); raw.close()
cfg = config.Settings(secret_key='s'*40, demo_mode=False, demo_allow_uploads=False, data_dir=d, port=0, admin_password=None, database_url=None, secure_cookies=False)
app = create_app(d/'intake.db', settings=cfg); app.config['CSRF_ENABLED'] = False
c = app.test_client(); c.post('/login', data={'email': demo.DEMO_OWNER[0], 'password': 'correct-horse-battery'})
print('MFA-enabled owner, password only, reaches portal:', c.get('/portal').status_code)
conn = store.connect(d/'intake.db'); print('schema label rewritten to', conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0])
"""
r = run(old, OLD_ON_V6, risky, check=False)
print("  ", (r.stdout.strip() or r.stderr[-300:]).replace("\n", " | "))
print("6. current code refuses a database from the future:")
r = run(new, """
import sys, sqlite3
from pathlib import Path
from intake import store
p = Path(sys.argv[1])/'intake.db'
c = sqlite3.connect(p); c.execute("UPDATE meta SET value='99' WHERE key='schema_version'"); c.commit(); c.close()
try:
    store.connect(p)
    print('NOT refused')
except store.NewerDatabase as e:
    print('refused:', str(e)[-90:])
""", risky)
print("  ", r.stdout.strip())
