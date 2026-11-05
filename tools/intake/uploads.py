"""Owner uploads: what's allowed, where originals are kept, and a first guess at what a file is.

Allowed: PDF, images (JPG, PNG, HEIC), Excel/CSV, Word. Checked by the file's first bytes, not
just its name, so a renamed .exe is refused. 25 MB per file.

Originals are written to DATA_DIR/uploads/<room uid>/<file uuid> with no extension, outside any
folder Flask serves. They can only be read through the auth-checked download routes.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

MAX_FILE_BYTES = 25 * 1024 * 1024
ALLOWED = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".heic": "image/heic",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel", ".csv": "text/csv",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
}
ACCEPT_ATTR = ",".join(ALLOWED)          # for <input type=file accept=...>


class Rejected(ValueError):
    """Plain-English reason a file can't be accepted."""


def _sniff_ok(ext: str, data: bytes) -> bool:
    head = data[:16]
    if ext == ".pdf":
        return head.startswith(b"%PDF")
    if ext in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == ".heic":
        return data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypmsf1", b"ftyphevc")
    if ext in (".xlsx", ".docx"):
        return head.startswith(b"PK\x03\x04")
    if ext in (".xls", ".doc"):
        return head.startswith(b"\xd0\xcf\x11\xe0")
    if ext == ".csv":
        sample = data[:4096]
        if b"\x00" in sample:
            return False
        try:
            sample.decode("utf-8")
        except UnicodeDecodeError:
            try:
                sample.decode("cp1252")
            except UnicodeDecodeError:
                return False
        return True
    return False


def check(name: str, data: bytes) -> tuple[str, str]:
    """Returns (safe file name, mime type) or raises Rejected."""
    safe = Path(name.replace("\\", "/")).name.strip()[:180] or "document"
    ext = Path(safe).suffix.lower()
    if ext not in ALLOWED:
        raise Rejected(f"\"{safe}\" isn't a type we can take. "
                       "Please send PDF, a photo (JPG, PNG or HEIC), Excel, CSV or Word.")
    if not data:
        raise Rejected(f"\"{safe}\" is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise Rejected(f"\"{safe}\" is {len(data) / 1048576:.0f} MB. The limit is {MAX_FILE_BYTES // 1048576} MB per file; "
                       "try saving it as a PDF, or send it in parts.")
    if not _sniff_ok(ext, data):
        raise Rejected(f"\"{safe}\" doesn't look like a real {ext[1:].upper()} file. Try saving or exporting it again.")
    return safe, ALLOWED[ext]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def store_bytes(data_dir: Path, room_uid: str, file_id: str, data: bytes) -> str:
    folder = Path(data_dir) / "uploads" / room_uid
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / file_id
    path.write_bytes(data)
    return str(path)


def read_bytes(stored_path: str | None) -> bytes | None:
    if not stored_path:
        return None
    p = Path(stored_path)
    return p.read_bytes() if p.is_file() else None


def delete_bytes(stored_path: str | None):
    if stored_path and Path(stored_path).is_file():
        Path(stored_path).unlink()


# ---------------------------------------------------------------- first guess from the file name

# (pattern on the file name, words that identify the checklist item it belongs to)
_GUESS = [
    (r"transcript", "transcript"),
    (r"1120|1065|sched(ule)?[\s_-]*c|tax[\s_-]*return|\btaxes\b|\breturn\b", "tax return"),
    (r"\bytd\b|year[\s_-]*to[\s_-]*date|interim", "year-to-date"),
    (r"p\s*(&|and)?\s*l\b|pnl|profit|income[\s_-]*st|balance[\s_-]*sheet|qb[\s_-]*export|financials?", "profit & loss"),
    (r"bank|stmt|statement|checking|savings", "bank statement"),
    (r"payroll|\bw-?2\b|wages", "payroll"),
    (r"debt|loan|note[\s_-]*payable|line[\s_-]*of[\s_-]*credit", "debt schedule"),
    (r"lease|landlord", "lease"),
    (r"contract|agreement|\bmsa\b", "contract"),
    (r"customer|sales[\s_-]*by|client[\s_-]*list", "customer list"),
    (r"org[\s_-]*chart|who[\s_-]*does|staff[\s_-]*list|employees", "org chart"),
    (r"licen[cs]e|insurance|policy|\bcoi\b", "licenses"),
]
_YEAR_RE = re.compile(r"(?<!\d)(20[0-4]\d)(?!\d)")
_SHORT_YEAR_RE = re.compile(r"(?<![\d])(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s_-]*'?(\d{2})(?!\d)", re.I)


def guess(name: str, items: list[dict]) -> dict:
    """{'item_id': id or None, 'year': year or None} for one file name. Owner confirms either way."""
    stem = Path(name).stem.lower().replace("_", " ")
    item_id = None
    for pattern, words in _GUESS:
        if re.search(pattern, stem):
            item_id = next((i["id"] for i in items if words in i["label"].lower()), None)
            if item_id:
                break
    years = [int(y) for y in _YEAR_RE.findall(stem)]
    if not years:
        m = _SHORT_YEAR_RE.search(stem)
        years = [2000 + int(m.group(1))] if m else []
    return {"item_id": item_id, "year": max(years) if years else None}
