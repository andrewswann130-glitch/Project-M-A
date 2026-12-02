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
    """Read KEY=VALUE lines from the repo's .env into os.environ (same idea as python-dotenv,
    without the extra install). Real environment variables win; placeholder values copied
    from .env.example (ending in '...') are ignored."""
    env = Path(__file__).resolve().parents[2] / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip().strip('"').strip("'")
        if v and not v.endswith("..."):
            os.environ.setdefault(k.strip(), v)


def available() -> bool:
    _load_env()
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _interpret(raw: str, redacted_text: str, label: str) -> tuple[Classified | None, str]:
    """Turn a model's raw reply into a Classified, or reject it. Same safety for
    every model (Claude or the routine open-weight model): the reply must be JSON,
    name a known type, and QUOTE the document - a quote that isn't really in the
    redacted text means the answer is thrown away, so no model can invent a type."""
    try:
        data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
    except Exception:
        return None, f"{label} returned no JSON we could read"
    doc_type = data.get("doc_type")
    quote = (data.get("quote") or "").strip()
    if doc_type not in DOC_TYPES:
        return None, f"{label} gave an unknown type: {doc_type!r}"
    if not quote or quote.lower() not in redacted_text.lower():
        return None, f"{label}'s quote isn't in the document, so we didn't trust the answer"
    years = [int(y) for y in data.get("years", []) if str(y).isdigit()]
    months = [m for m in data.get("months", []) if re.fullmatch(r"20\d{2}-\d{2}", str(m))]
    return Classified(doc_type, "medium",
                      f'{label}: {data.get("reason", "").strip()} (quote: "{quote}")',
                      years, months), "ok"


def ask(name: str, redacted_text: str, client=None) -> tuple[Classified | None, str]:
    """Ask Claude (the strong tier) to sort a file. Returns (answer or None, note).
    `client` can be passed in by tests."""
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
    except Exception as exc:
        return None, f"Claude call failed ({type(exc).__name__})"
    return _interpret(raw, redacted_text, "Claude")


def ask_routine(name: str, redacted_text: str, routine_client=None) -> tuple[Classified | None, str]:
    """Ask the cheap open-weight (routine) model to sort a file - the first AI pass
    in the hybrid design. Same redacted-text-only, must-quote safety as ask(), so a
    wrong or unverifiable answer is dropped and the caller escalates to Claude.

    Returns (None, note) when no routine model is configured, so a caller with no
    injected client simply falls through to Claude. `routine_client` is injected by
    tests; in production it is built from the OPENWEIGHT_* environment."""
    if routine_client is None:
        from . import agent_router
        routine_client = agent_router.routine_from_env()
        if routine_client is None:
            return None, "no routine model configured"
    try:
        resp = routine_client.complete(
            "You sort documents a small-business owner uploaded. Reply with JSON only.",
            [{"role": "user", "text": PROMPT.format(
                name=name, text=redacted_text[:MAX_CHARS], types=list(DOC_TYPES))}],
            [])
        raw = resp.text or ""
    except Exception as exc:
        return None, f"routine model call failed ({type(exc).__name__})"
    return _interpret(raw, redacted_text, "Routine model")


OVERVIEW_PROMPT = """Write the opening paragraph of a confidential, blind business summary for buyers.
Use ONLY these facts. Do not invent anything. Do not name the business, the owner, employees,
customers, streets or towns. Plain, factual tone - no hype words like "thriving" or "unique opportunity".
3 to 4 sentences.

Facts:
{facts}"""


def draft_overview(facts: str, client=None) -> tuple[str | None, str]:
    """Claude drafts the overview from facts that already contain no names. A person edits it after."""
    if client is None:
        if not available():
            return None, "no API key"
        import anthropic
        client = anthropic.Anthropic()
    try:
        msg = client.messages.create(model=MODEL, max_tokens=400,
                                     messages=[{"role": "user", "content": OVERVIEW_PROMPT.format(facts=facts)}])
        return msg.content[0].text.strip(), "ok"
    except Exception as exc:
        return None, f"Claude call failed ({type(exc).__name__})"
