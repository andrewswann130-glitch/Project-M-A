"""Step 1 of intake: pull the readable text out of an uploaded file.

We never keep the original file. We keep the text, and only after redact.py
has blanked out the sensitive numbers.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

TEXT_TYPES = {".txt", ".md", ".csv", ".tsv"}
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".heic", ".gif", ".tif", ".tiff", ".bmp", ".webp"}
SUPPORTED = TEXT_TYPES | IMAGE_TYPES | {".pdf", ".xlsx", ".xlsm", ".docx"}

# A PDF with less readable text than this is almost certainly a scan or a photo.
MIN_TEXT_CHARS = 40


@dataclass
class Extracted:
    text: str
    readable: bool          # False means a person has to look at it
    note: str = ""          # why it isn't readable, in plain words


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _xlsx(data: bytes) -> str:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    out = []
    for ws in wb.worksheets:
        out.append(f"[Sheet: {ws.title}]")
        for row in ws.iter_rows(values_only=True):
            cells = ["" if v is None else str(v) for v in row]
            if any(c.strip() for c in cells):
                out.append(" | ".join(cells).rstrip(" |"))
    return "\n".join(out)


def _docx(data: bytes) -> str:
    import docx
    d = docx.Document(io.BytesIO(data))
    out = [p.text for p in d.paragraphs if p.text.strip()]
    for table in d.tables:
        for row in table.rows:
            out.append(" | ".join(c.text for c in row.cells))
    return "\n".join(out)


def _delimited(data: bytes, ext: str) -> str:
    text = _decode(data)
    delim = "\t" if ext == ".tsv" else ","
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    except csv.Error:
        return text
    return "\n".join(" | ".join(r) for r in rows if any(c.strip() for c in r))


def extract(filename: str, data: bytes) -> Extracted:
    ext = Path(filename).suffix.lower()
    if ext in IMAGE_TYPES:
        return Extracted("", False, "It's a photo or image. A person needs to read it (or ask the owner for the original file).")
    if ext not in SUPPORTED:
        return Extracted("", False, f"We can't open {ext or 'this kind of'} files yet. Ask the owner for a PDF, Excel, Word or CSV version.")
    try:
        if ext == ".pdf":
            text = _pdf(data)
        elif ext in (".xlsx", ".xlsm"):
            text = _xlsx(data)
        elif ext == ".docx":
            text = _docx(data)
        elif ext in (".csv", ".tsv"):
            text = _delimited(data, ext)
        else:
            text = _decode(data)
    except Exception as exc:  # a broken or password-protected file
        return Extracted("", False, f"The file wouldn't open ({type(exc).__name__}). It may be damaged or password-protected.")
    if len(text.strip()) < MIN_TEXT_CHARS:
        return Extracted(text, False, "Almost no readable text. It's probably a scan. A person needs to read it.")
    return Extracted(text, True)
