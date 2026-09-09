"""Input adapters. Turn a URL, a file, or pasted text into (text, meta) with provenance."""
from __future__ import annotations

import re
from pathlib import Path

from .store import sha256_bytes, utcnow

USER_AGENT = "BUS3221-evidence-importer/0.1 (W&L coursework)"


def repo_root(start: Path | None = None) -> Path:
    """Nearest ancestor holding a .git directory. Falls back to the package's grandparent."""
    here = (start or Path(__file__)).resolve()
    for candidate in [here, *here.parents]:
        if (candidate / ".git").exists():
            return candidate
    return Path(__file__).resolve().parents[2]


def portable_path(path: str | Path) -> str:
    """Record a file inside the repo by its repo-relative POSIX path.

    An absolute path names a location on whichever machine ran the import, so provenance
    written that way does not resolve on a teammate's checkout. Files outside the repo keep
    their absolute path — there is nothing portable to say about them.
    """
    p = Path(path).resolve()
    try:
        return p.relative_to(repo_root()).as_posix()
    except ValueError:
        return str(p)



def _html_to_text(html: str) -> str:
    try:
        from bs4 import BeautifulSoup
    except ImportError:  # pragma: no cover
        return re.sub(r"<[^>]+>", " ", html)
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    text = soup.get_text("\n")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _title_from_html(html: str) -> str | None:
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    return m.group(1).strip()[:200] if m else None


def from_url(url: str, snapshot_dir=None) -> dict:
    """Fetch a URL and return text plus provenance. Requires network access."""
    import requests

    resp = requests.get(url, timeout=30, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    raw = resp.content
    sha = sha256_bytes(raw)
    html = resp.text
    snapshot_path = None
    if snapshot_dir:
        snap = Path(snapshot_dir) / f"{sha[:16]}.html"
        snap.parent.mkdir(parents=True, exist_ok=True)
        snap.write_bytes(raw)
        snapshot_path = portable_path(snap)
    return {
        "text": _html_to_text(html),
        "sha256": sha,
        "source_url": url,
        "source_file": None,
        "title": _title_from_html(html),
        "retrieved_at": utcnow(),
        "snapshot_path": snapshot_path,
        "bytes": len(raw),
    }


def from_file(path: str | Path) -> dict:
    p = Path(path)
    raw = p.read_bytes()
    sha = sha256_bytes(raw)
    suffix = p.suffix.lower()

    if suffix in {".html", ".htm"}:
        text = _html_to_text(raw.decode("utf-8", errors="replace"))
    elif suffix == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(p))
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    elif suffix == ".docx":
        from docx import Document
        text = "\n".join(par.text for par in Document(str(p)).paragraphs)
    else:
        text = raw.decode("utf-8", errors="replace")

    return {
        "text": text.strip(),
        "sha256": sha,
        "source_url": None,
        "source_file": portable_path(p),
        "title": p.name,
        "retrieved_at": utcnow(),
        "snapshot_path": None,
        "bytes": len(raw),
    }


def from_text(text: str, label: str = "pasted-text") -> dict:
    raw = text.encode("utf-8")
    return {
        "text": text.strip(),
        "sha256": sha256_bytes(raw),
        "source_url": None,
        "source_file": label,
        "title": label,
        "retrieved_at": utcnow(),
        "snapshot_path": None,
        "bytes": len(raw),
    }
