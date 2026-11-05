"""Step 1 of intake: pull readable text from uploaded bytes.

This module does not store originals. The portal upload layer retains protected
originals as described in docs/records-architecture.md; pipeline.py redacts this
module's extracted text before storing or analyzing it.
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


class TemplateUploadError(ValueError):
    """A recognized template needs correction or the explicit template workflow."""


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
    from . import owner_templates
    wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    tag = wb[owner_templates.MARKER_SHEET] if owner_templates.MARKER_SHEET in wb.sheetnames else None
    found = str(tag.cell(1, 1).value or "") if tag is not None else ""
    start_title = str(wb["Start here"].cell(1, 1).value or "") if "Start here" in wb.sheetnames else ""
    known_layout = start_title in {t.title for t in owner_templates.all_templates().values()}
    if found.startswith("TIEOUT TEMPLATE") or known_layout:
        # The example and hidden schema are instructions, never customer or payroll records.
        # Reuse the checked import path rather than flattening those sheets into financial data.
        import re
        match = re.match(r"TIEOUT TEMPLATE ([a-z_]+)\b", found)
        t = owner_templates.get(match.group(1)) if match else None
        labels = sorted({label for ws in wb.worksheets for row in ws.iter_rows(values_only=True)
                         for cell in row if isinstance(cell, str)
                         for label in re.findall(r"\b(?:SYNTHETIC|ESTIMATE)\b", cell)})
        wb.close()
        if t is None:
            raise TemplateUploadError("This workbook's Tieout template information is missing or changed. "
                                      "Open Templates, download a fresh copy, and copy your rows into it.")
        if t.doc_type is None:
            raise TemplateUploadError("Open Templates > Personal expenses and upload this Excel file there. "
                                      "Check your rows, then press Send to Tieout to propose the expenses.")
        try:
            rows = owner_templates.from_xlsx(t, data)
        except owner_templates.Bad as exc:
            raise TemplateUploadError(f"Open Templates > {t.title}: {exc}") from None
        if not owner_templates.row_count(rows):
            raise TemplateUploadError(f"This Excel file has no filled-in rows. Open Templates > {t.title}, "
                                      "add your rows, then send them to Tieout.")
        if owner_templates.check(t, rows):
            raise TemplateUploadError(f"Some template cells need correcting. Open Templates > {t.title}, "
                                      "upload this Excel file there, and check the highlighted cells before sending.")
        source_note = "Read from an uploaded Excel workbook"
        if labels:
            source_note += "; labels present in the workbook: " + ", ".join(labels)
        body = owner_templates.to_csv(t, rows, "", "", False, source_note=source_note)
        return _delimited(body, ".csv")
    out = []
    for ws in wb.worksheets:
        out.append(f"[Sheet: {ws.title}]")
        for row in ws.iter_rows(values_only=True):
            cells = ["" if v is None else str(v) for v in row]
            if any(c.strip() for c in cells):
                out.append(" | ".join(cells).rstrip(" |"))
    wb.close()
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
        return Extracted("", False, "Image file; no text layer.")
    if ext not in SUPPORTED:
        return Extracted("", False, f"Unsupported file type ({ext or 'none'}).")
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
    except TemplateUploadError as exc:
        return Extracted("", False, str(exc))
    except Exception as exc:  # a broken or password-protected file
        return Extracted("", False, f"File could not be opened ({type(exc).__name__}); may be damaged or password-protected.")
    if len(text.strip()) < MIN_TEXT_CHARS:
        return Extracted(text, False, "No text layer; likely a scan.")
    return Extracted(text, True)
