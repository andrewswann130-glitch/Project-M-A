"""Back up and restore everything a real-client deployment holds: both databases and every stored file.

    python -m intake.backup create  --data-dir /var/data/tieout --out /var/data/backups
    python -m intake.backup verify  --data-dir /path/to/any/data_dir
    python -m intake.backup restore --archive tieout-backup-....tar.gz --target /new/empty/dir

Restore never touches an existing database: the target must be empty or new, so a restore can't
overwrite live data. The archive holds owner records in the clear. It is written readable only by
its owner, and must be encrypted before it leaves the server (docs/runbook-real-client.md).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

DATABASES = ("intake.db", "inquiries.db")
PATH_COLUMNS = (("owner_files", "stored_path"), ("releases", "stored_path"))


class BackupError(Exception):
    pass


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def create(data_dir: Path, out_dir: Path) -> Path:
    """A consistent copy while the site runs: SQLite's backup API, then the files."""
    data_dir, out_dir = Path(data_dir).resolve(), Path(out_dir).resolve()
    if not (data_dir / "intake.db").exists():
        raise BackupError(f"No intake.db in {data_dir}.")
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tieout_backup_") as tmp:
        work = Path(tmp) / "backup"
        work.mkdir()
        for name in DATABASES:
            if (data_dir / name).exists():
                src, dst = sqlite3.connect(data_dir / name), sqlite3.connect(work / name)
                with dst:
                    src.backup(dst)
                src.close()
                dst.close()
        if (data_dir / "uploads").exists():
            try:
                shutil.copytree(data_dir / "uploads", work / "uploads")
            except (OSError, shutil.Error) as exc:
                raise BackupError("Files changed during the backup. Nothing was saved; run it again.") from exc
        _check_snapshot(work, data_dir)
        files = {str(p.relative_to(work)).replace(os.sep, "/"): _sha(p) for p in sorted(work.rglob("*")) if p.is_file()}
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        (work / "manifest.json").write_text(json.dumps({"created": stamp, "data_dir": str(data_dir), "files": files}, indent=1))
        archive = out_dir / f"tieout-backup-{stamp}.tar.gz"
        fd = os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)    # readable only by its owner
        with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
            tar.add(work, arcname="backup")
    return archive


def _check_snapshot(work: Path, data_dir: Path):
    """The database copy came first, so every file it names must be in the copied files, unchanged. A file added
    after the snapshot has no record and does no harm; a file purged or replaced meanwhile would make a bad archive."""
    conn = sqlite3.connect(work / "intake.db")
    old = str(data_dir).replace("\\", "/").rstrip("/") + "/"
    uploads_prefix = old + "uploads/"
    bad = []
    for name, path, sha in conn.execute("SELECT original_name, stored_path, sha256 FROM owner_files WHERE stored_path IS NOT NULL"):
        norm = str(path).replace("\\", "/")
        if not norm.startswith(uploads_prefix):
            continue
        copy = work / norm[len(old):]
        if not copy.exists() or _sha(copy) != sha:
            bad.append(name)
    conn.close()
    if bad:
        raise BackupError(f"Files changed during the backup ({len(bad)}). Nothing was saved; run it again.")


def restore(archive: Path, target: Path) -> dict:
    """Into a new or empty folder only. Stored-file paths are repointed at the restored copies."""
    target = Path(target).resolve()
    if target.exists() and any(target.iterdir()):
        raise BackupError(f"{target} isn't empty. Restore never overwrites existing data; choose a new folder.")
    with tempfile.TemporaryDirectory(prefix="tieout_restore_") as tmp:
        root = Path(tmp).resolve()
        with tarfile.open(archive, "r:gz") as tar:
            for m in tar.getmembers():                       # refuse anything that would land outside the folder
                if not (m.isfile() or m.isdir()) or not (root / m.name).resolve().is_relative_to(root):
                    raise BackupError(f"Unsafe entry in archive: {m.name}")
            tar.extractall(root, filter="data")
        work = root / "backup"
        manifest = json.loads((work / "manifest.json").read_text())
        for rel, sha in manifest["files"].items():
            if not (work / rel).exists() or _sha(work / rel) != sha:
                raise BackupError(f"{rel} doesn't match the manifest; this archive is damaged.")
        target.mkdir(parents=True, exist_ok=True)
        for item in work.iterdir():
            if item.name != "manifest.json":
                shutil.move(str(item), str(target / item.name))
    _repoint(target, manifest["data_dir"])
    return verify(target)


def _repoint(target: Path, old_root: str):
    conn = sqlite3.connect(target / "intake.db")
    old = old_root.replace("\\", "/").rstrip("/") + "/"
    for table, col in PATH_COLUMNS:
        for rid, path in conn.execute(f"SELECT rowid, {col} FROM {table} WHERE {col} IS NOT NULL").fetchall():
            norm = path.replace("\\", "/")
            if norm.startswith(old):
                conn.execute(f"UPDATE {table} SET {col}=? WHERE rowid=?", (str(target / norm[len(old):]), rid))
    conn.commit()
    conn.close()


def verify(data_dir: Path) -> dict:
    """Database integrity, record counts, and every stored file present with the right contents."""
    data_dir = Path(data_dir)
    conn = sqlite3.connect(f"file:{(data_dir / 'intake.db').as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    problems = []
    if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        problems.append("intake.db failed its integrity check")
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("clients", "users", "documents", "owner_files", "adjustments", "releases", "access_log")}
    checked = 0
    for f in conn.execute("SELECT id, original_name, stored_path, sha256 FROM owner_files WHERE stored_path IS NOT NULL"):
        p = Path(f["stored_path"])
        if not p.exists():
            problems.append(f"missing file: {f['original_name']}")
        elif _sha(p) != f["sha256"]:
            problems.append(f"wrong contents: {f['original_name']}")
        else:
            checked += 1
    for r in conn.execute("SELECT id, title, stored_path FROM releases WHERE stored_path IS NOT NULL"):
        if not Path(r["stored_path"]).exists():
            problems.append(f"missing released report: {r['title']}")
    conn.close()
    return {"ok": not problems, "problems": problems, "counts": counts, "files_verified": checked}


def init_storage(data_dir: Path, deployment: str) -> Path:
    """Mark this folder as the confirmed persistent storage. Run once, after checking the disk is mounted.
    A marker that later goes missing means the disk isn't attached, and accounts and uploads close."""
    from . import config
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    marker = data_dir / config.STORAGE_MARKER
    if marker.exists():
        raise BackupError(f"{marker} already exists; this storage has already been confirmed.")
    marker.write_text(json.dumps({"deployment": deployment, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}))
    return marker


def prove_restore(data_dir: Path, work_dir: Path | None = None) -> dict:
    """Back up, restore into an isolated folder, verify, delete the copy, and record the result in DATA_DIR."""
    from . import config
    data_dir = Path(data_dir)
    with tempfile.TemporaryDirectory(dir=work_dir) as tmp:
        tmp = Path(tmp)
        result = restore(create(data_dir, tmp / "archives"), tmp / "restored")
    proof = {"ok": result["ok"], "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "files_verified": result["files_verified"], "counts": result["counts"], "problems": result["problems"]}
    (data_dir / config.RESTORE_PROOF).write_text(json.dumps(proof, indent=1))
    return proof


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="intake.backup", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create"); c.add_argument("--data-dir", required=True); c.add_argument("--out", required=True)
    r = sub.add_parser("restore"); r.add_argument("--archive", required=True); r.add_argument("--target", required=True)
    v = sub.add_parser("verify"); v.add_argument("--data-dir", required=True)
    i = sub.add_parser("init-storage"); i.add_argument("--data-dir", required=True); i.add_argument("--deployment", required=True, choices=("staging", "real-client"))
    pr = sub.add_parser("prove-restore"); pr.add_argument("--data-dir", required=True); pr.add_argument("--work-dir")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "init-storage":
            print(init_storage(Path(a.data_dir), a.deployment))
            return 0
        if a.cmd == "prove-restore":
            result = prove_restore(Path(a.data_dir), Path(a.work_dir) if a.work_dir else None)
            print(json.dumps(result, indent=1))
            return 0 if result["ok"] else 1
        if a.cmd == "create":
            print(create(Path(a.data_dir), Path(a.out)))
            return 0
        result = restore(Path(a.archive), Path(a.target)) if a.cmd == "restore" else verify(Path(a.data_dir))
    except BackupError as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=1))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
