"""Automatic, encrypted, off-site backups of everything a real-client deployment holds.

A thread in the web process runs once a day (Render's cron jobs can't reach a service's disk):

    backup.create -> encrypt with BACKUP_ENCRYPTION_KEY -> upload -> keep the newest BACKUP_KEEP -> record the result

The provider only ever sees ciphertext. Any S3-compatible store works (Backblaze B2, Cloudflare R2, AWS S3). The key is
never stored with the backups: lose it and they can't be read, so keep a copy somewhere else (docs/runbook-real-client.md).

    python -m intake.offsite run                          back up now
    python -m intake.offsite list                         what the store holds
    python -m intake.offsite prove-restore                fetch the newest, restore it to a throwaway folder, verify, record
    python -m intake.offsite restore --name X --target D  into a new, empty folder only

File format: "TIEOUTB1", a random 16-byte salt, a random 7-byte nonce prefix, then AES-256-GCM chunks, each with a 4-byte length.
Each chunk's nonce holds its number and whether it's the last one, so a changed, reordered or truncated file is refused.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import shutil
import struct
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import backup, config

MAGIC = b"TIEOUTB1"
CHUNK = 4 * 1024 * 1024
STATUS_FILE = ".offsite-status.json"
SUFFIX = ".tar.gz.enc"
MAX_AGE_HOURS = 48          # older than this and a real-client server closes
EVERY_SECONDS = 24 * 3600
log = logging.getLogger(__name__)


class OffsiteError(Exception):
    pass


# ---------------------------------------------------------------- encryption

def _derive(key: str, salt: bytes) -> AESGCM:
    material = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=b"tieout-offsite-backup-v1").derive(key.encode())
    return AESGCM(material)


def _nonce(prefix: bytes, n: int, last: bool) -> bytes:
    return prefix + struct.pack(">I", n) + (b"\x01" if last else b"\x00")


def encrypt_file(src: Path, dst: Path, key: str):
    salt, prefix = secrets.token_bytes(16), secrets.token_bytes(7)
    aead = _derive(key, salt)
    header = MAGIC + salt + prefix
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        fout.write(header)
        n, chunk = 0, fin.read(CHUNK)
        while True:
            following = fin.read(CHUNK)
            sealed = aead.encrypt(_nonce(prefix, n, not following), chunk, header)
            fout.write(struct.pack(">I", len(sealed)) + sealed)
            if not following:
                return
            n, chunk = n + 1, following


def decrypt_file(src: Path, dst: Path, key: str):
    """Refuses a wrong key and any altered, reordered or shortened file, leaving nothing behind."""
    try:
        with open(src, "rb") as fin, open(dst, "wb") as fout:
            header = fin.read(len(MAGIC) + 16 + 7)
            if len(header) != len(MAGIC) + 23 or not header.startswith(MAGIC):
                raise OffsiteError("This isn't a Tieout backup file.")
            salt, prefix = header[len(MAGIC):len(MAGIC) + 16], header[len(MAGIC) + 16:]
            aead = _derive(key, salt)
            n, finished = 0, False
            while True:
                raw = fin.read(4)
                if not raw:
                    break
                if finished or len(raw) != 4:
                    raise OffsiteError("This backup file is damaged.")
                sealed = fin.read(struct.unpack(">I", raw)[0])
                try:
                    plain = aead.decrypt(_nonce(prefix, n, False), sealed, header)
                except InvalidTag:
                    try:
                        plain, finished = aead.decrypt(_nonce(prefix, n, True), sealed, header), True
                    except InvalidTag as exc:
                        raise OffsiteError("This backup can't be read: the key is wrong or the file was changed.") from exc
                fout.write(plain)
                n += 1
            if not finished:
                raise OffsiteError("This backup file is incomplete.")
    except OffsiteError:
        Path(dst).unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------- where backups go

class FolderStore:
    """A plain folder: for tests and for rehearsing a restore."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def put(self, local: Path, name: str):
        shutil.copyfile(local, self.folder / name)

    def get(self, name: str, local: Path):
        shutil.copyfile(self.folder / name, local)

    def names(self) -> list[str]:
        return sorted(p.name for p in self.folder.iterdir() if p.name.endswith(SUFFIX))

    def size(self, name: str) -> int:
        return (self.folder / name).stat().st_size

    def delete(self, name: str):
        (self.folder / name).unlink()


class S3Store:
    """Any S3-compatible provider. The credentials should only reach this one bucket."""

    def __init__(self, cfg):
        import boto3                                  # only a server that backs up needs this loaded
        self.bucket = cfg.backup_bucket
        self.s3 = boto3.client("s3", endpoint_url=cfg.backup_endpoint or None, aws_access_key_id=cfg.backup_access_key,
                               aws_secret_access_key=cfg.backup_secret_key, region_name=cfg.backup_region or None)

    def put(self, local: Path, name: str):
        self.s3.upload_file(str(local), self.bucket, name)

    def get(self, name: str, local: Path):
        self.s3.download_file(self.bucket, name, str(local))

    def names(self) -> list[str]:
        out = []
        for page in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket):
            out += [o["Key"] for o in page.get("Contents", []) if o["Key"].endswith(SUFFIX)]
        return sorted(out)

    def size(self, name: str) -> int:
        return self.s3.head_object(Bucket=self.bucket, Key=name)["ContentLength"]

    def delete(self, name: str):
        self.s3.delete_object(Bucket=self.bucket, Key=name)


def configured(cfg) -> bool:
    return bool(cfg.backup_bucket and cfg.backup_key and cfg.backup_access_key and cfg.backup_secret_key)


def store_for(cfg):
    if not configured(cfg):
        raise OffsiteError("Off-site backups aren't set up: BACKUP_S3_BUCKET, BACKUP_S3_ACCESS_KEY, BACKUP_S3_SECRET_KEY and BACKUP_ENCRYPTION_KEY are needed.")
    return S3Store(cfg)


# ---------------------------------------------------------------- what the site reports

def status(data_dir) -> dict:
    try:
        result = json.loads((Path(data_dir) / STATUS_FILE).read_text(encoding="utf-8"))
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError):
        return {}


def _record(data_dir, **result):
    previous = status(data_dir)
    result["last_success_at"] = result["at"] if result.get("ok") else previous.get("last_success_at")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=data_dir,
                                         prefix=".offsite-status-", suffix=".tmp", delete=False) as output:
            temporary = Path(output.name)
            json.dump(result, output, indent=1)
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(Path(data_dir) / STATUS_FILE)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return result


def recent(data_dir, now: datetime | None = None) -> bool:
    last = status(data_dir).get("last_success_at")
    return config._recent_timestamp(last, timedelta(hours=MAX_AGE_HOURS), now=now)


def _public_error(exc: BaseException) -> str:
    """Enough to act on. Backup errors are ours; a provider's text could carry a URL or key id, so only its type is kept."""
    return str(exc)[:200] if isinstance(exc, (OffsiteError, backup.BackupError)) else type(exc).__name__


# ---------------------------------------------------------------- the work

def run_once(data_dir, store, key: str, keep: int = 30) -> dict:
    """One backup. Never raises for an ordinary failure: the failure is recorded, and shows on the staff hub."""
    data_dir = Path(data_dir)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        with tempfile.TemporaryDirectory(prefix="tieout_offsite_", dir=data_dir.parent) as tmp:
            tmp = Path(tmp)
            archive = backup.create(data_dir, tmp)
            sealed = tmp / (archive.name + ".enc")
            encrypt_file(archive, sealed, key)
            archive.unlink()
            store.put(sealed, sealed.name)
            if store.size(sealed.name) != sealed.stat().st_size:
                raise OffsiteError("The uploaded backup isn't the same size as the file sent.")
            names = store.names()
            for old in names[:-keep] if keep > 0 else []:
                store.delete(old)
            return _record(data_dir, ok=True, at=now, name=sealed.name, bytes=sealed.stat().st_size, kept=min(len(names), keep))
    except Exception as exc:  # noqa: BLE001  a failed backup must be reported, and must not take the site down
        return _record(data_dir, ok=False, at=now, error=_public_error(exc))


def fetch_and_restore(store, key: str, name: str, target: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix="tieout_fetch_") as tmp:
        sealed, plain = Path(tmp) / name, Path(tmp) / name.removesuffix(".enc")
        store.get(name, sealed)
        decrypt_file(sealed, plain, key)
        return backup.restore(plain, target)


def prove_restore(data_dir, store, key: str) -> dict:
    """The newest off-site backup, restored to a throwaway folder and verified. Recorded as the server's restore proof."""
    data_dir = Path(data_dir)
    names = store.names()
    if not names:
        raise OffsiteError("The store holds no backups yet.")
    with tempfile.TemporaryDirectory(prefix="tieout_prove_") as tmp:
        result = fetch_and_restore(store, key, names[-1], Path(tmp) / "restored")
    proof = {"ok": result["ok"], "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": names[-1],
             "files_verified": result["files_verified"], "counts": result["counts"], "problems": result["problems"]}
    (data_dir / config.RESTORE_PROOF).write_text(json.dumps(proof, indent=1))
    return proof


def start_worker(cfg, every: int = EVERY_SECONDS, store=None) -> threading.Thread | None:
    """A daemon thread, only where backups are set up. Runs soon after a start if the last one is due."""
    if not store and not configured(cfg):
        return None
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            last = status(cfg.data_dir).get("at")
            due = not config._recent_timestamp(last, timedelta(seconds=every), now=datetime.now(timezone.utc))
            if due:
                try:
                    run_once(cfg.data_dir, store or store_for(cfg), cfg.backup_key, cfg.backup_keep)
                except Exception as exc:  # noqa: BLE001
                    try:
                        _record(cfg.data_dir, ok=False, at=datetime.now(timezone.utc).isoformat(timespec="seconds"), error=_public_error(exc))
                    except OSError:
                        # A full or unavailable disk must not permanently stop later attempts.
                        log.error("Off-site backup status could not be written; the worker will retry.")
            stop.wait(min(every, 3600))
    t = threading.Thread(target=loop, name="tieout-offsite", daemon=True)
    t.stop = stop
    t.start()
    return t


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="intake.offsite", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("list")
    sub.add_parser("prove-restore")
    r = sub.add_parser("restore")
    r.add_argument("--name", required=True)
    r.add_argument("--target", required=True)
    a = ap.parse_args(argv)
    cfg = config.load()
    try:
        store = store_for(cfg)
        if a.cmd == "run":
            result = run_once(cfg.data_dir, store, cfg.backup_key, cfg.backup_keep)
        elif a.cmd == "list":
            result = {"ok": True, "backups": store.names()}
        elif a.cmd == "prove-restore":
            result = prove_restore(cfg.data_dir, store, cfg.backup_key)
        else:
            result = fetch_and_restore(store, cfg.backup_key, a.name, Path(a.target))
    except (OffsiteError, backup.BackupError) as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=1))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
