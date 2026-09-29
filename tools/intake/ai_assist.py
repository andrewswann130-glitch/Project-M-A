"""Optional: ask Claude about a file the rules couldn't sort.

Only used when ANTHROPIC_API_KEY is set (in .env). Claude only ever sees the
REDACTED text - never the original file, never an SSN or account number.

Same safety rule as the evidence importer: Claude has to quote the words that
made it decide, and if that quote isn't really in the document we throw the answer away.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .classify import DOC_TYPES, Classified

MODEL = os.environ.get("INTAKE_MODEL", "claude-sonnet-5-5")
MAX_CHARS = 6000

PROMPT = """You are sorting documents a small-business owner uploaded so their business can be prepared for sale.
File name: {name}

Document text (sensitive numbers already hidden):
<document>
{text}
</document>

Reply with JSON only, no other words:
{{"doc_type": one of {types},
  "years": [calendar years the document covers, e.g. 2024],
  "months": ["YYYY-MM" for a bank statement, else []],
  "quote": "a short phrase copied EXACTLY from the document that shows what it is",
  "reason": "one plain sentence"}}
If you can't tell, use "other"."""


def _load_env():
    env = Path(__file__).resolve().parents[2] / ".env"
    if env.exists() and not os.environ.get("ANTHROPIC_API_KEY"):
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("ANTHROPIC_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"')
                if key and not key.endswith("..."):
                    os.environ["ANTHROPIC_API_KEY"] = key


def available() -> bool:
    _load_env()
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def ask(name: str, redacted_text: str, client=None) -> tuple[Classified | None, str]:
    """Returns (answer or None, note). `client` can be passed in by tests."""
    if client is None:
        if not available():
            return None, "no API key"
        import anthropic
        client = anthropic.Anthropic()
    try:
        msg = client.messages.create(
            model=MODEL, max_tokens=400,
            messages=[{"role": "user", "content": PROMPT.format(
                name=name, text=redacted_text[:MAX_CHARS], types=list(DOC_TYPES))}])
        raw = msg.content[0].text
        data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except Exception as exc:
        return None, f"Claude call failed ({type(exc).__name__})"

    doc_type = data.get("doc_type")
    quote = (data.get("quote") or "").strip()
    if doc_type not in DOC_TYPES:
        return None, f"Claude gave an unknown type: {doc_type!r}"
    if not quote or quote.lower() not in redacted_text.lower():
        return None, "Claude's quote isn't in the document, so we didn't trust the answer"
    years = [int(y) for y in data.get("years", []) if str(y).isdigit()]
    months = [m for m in data.get("months", []) if re.fullmatch(r"20\d{2}-\d{2}", str(m))]
    return Classified(doc_type, "medium",
                      f'Claude: {data.get("reason", "").strip()} (quote: "{quote}")',
                      years, months), "ok"
