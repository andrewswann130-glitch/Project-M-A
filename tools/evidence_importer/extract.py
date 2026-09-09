"""Extractors: turn source text into candidate evidence rows.

Two extractors, deliberately:

  heuristic  - deterministic, no API key, no network. Finds money/percent/time claims and
               keeps the sentence around them as the verbatim excerpt. Fast, cheap, dumb.
               This is the baseline the LLM extractor has to beat.
  llm        - Anthropic API. Reads the whole document and returns structured claims.

Both return the same record shape, so the store and the tests do not care which ran.
Every record carries the verbatim excerpt it came from; the store rejects rows without one.
"""
from __future__ import annotations

import json
import os
import re

DEFAULT_MODEL = "claude-sonnet-4-5"

MONEY = r"\$\s?\d[\d,]*(?:\.\d+)?(?:\s*[KkMm]\b)?"
PERCENT = r"\d[\d.]*\s?%"
HOURS = r"\d[\d.,]*\s*(?:hours?|hrs?)\b"
# Recurrence can be spelled several ways. "/mo" and "per month" were handled from the
# start; "a month" and "monthly" were not, so "$20 a month" was recorded as a one-time
# $20 — the same defect class as the test-6 regression. See test 10.
PER_UNIT = (
    r"(?:"
    r"(?:\s*/\s*|\s+per\s+|\s+an?\s+|\s+each\s+)"
    r"(?:mo(?:nth)?|yr|year|user|seat|week|wk|report|hour|hr)\b"
    r"|\s+(?:monthly|yearly|annually|weekly|hourly)\b"
    r")"
)

_PATTERNS = [
    ("price", re.compile(rf"({MONEY}(?:{PER_UNIT})*)", re.I)),
    ("percent", re.compile(rf"({PERCENT})")),
    ("time", re.compile(rf"({HOURS}(?:{PER_UNIT})*)", re.I)),
]

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def _sentences(text: str):
    for chunk in _SENT_SPLIT.split(text):
        s = " ".join(chunk.split())
        if 12 <= len(s) <= 400:
            yield s


def _to_number(token: str):
    """'$1,200/mo' -> 1200.0 ; '2.5K' -> 2500.0 ; '92%' -> 92.0"""
    t = token.replace(",", "").replace("$", "")
    # The K/M magnitude suffix must stand alone: in "$99 monthly" the "m" belongs to
    # "monthly", and reading it as a multiplier turned $99 into $99,000,000.
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:([KkMm])(?![A-Za-z]))?", t)
    if not m:
        return None
    val = float(m.group(1))
    mult = {"k": 1_000, "m": 1_000_000}.get((m.group(2) or "").lower(), 1)
    return val * mult


def _unit(token: str, kind: str):
    t = token.lower()
    if kind == "percent":
        return "%"
    if kind == "time":
        base = "hours"
    elif "$" in token:
        base = "USD"
    else:
        return None
    for suffix, label in (("month", "/mo"), ("/mo", "/mo"), ("year", "/yr"), ("/yr", "/yr"),
                          ("annually", "/yr"), ("week", "/wk"), ("/wk", "/wk"),
                          ("user", "/user"), ("seat", "/seat"),
                          ("hour", "/hr"), ("/hr", "/hr"), ("report", "/report")):
        if suffix in t:
            return base + label
    return base


def heuristic_extract(text: str, subject: str, kind: str = "market", max_records: int = 40):
    """Deterministic baseline extractor. No network, no key, same output shape as the LLM."""
    out, seen = [], set()
    for sentence in _sentences(text):
        for pat_kind, pattern in _PATTERNS:
            for match in pattern.finditer(sentence):
                token = match.group(1).strip()
                num = _to_number(token)
                if num is None:
                    continue
                key = (token.lower(), sentence.lower())
                if key in seen:
                    continue
                seen.add(key)
                out.append({
                    "kind": "price" if pat_kind == "price" and kind == "market" else kind,
                    "subject": subject,
                    "claim": f"{pat_kind} figure: {token}",
                    "value_num": num,
                    "value_unit": _unit(token, pat_kind),
                    "evidence_class": "stated",
                    "confidence": 0.35,
                    "derivation": None,
                    "verbatim": sentence,
                })
                if len(out) >= max_records:
                    return out
    return out


SYSTEM_PROMPT = """You extract structured market evidence from documents for a small company's \
research database. You are strict about provenance.

Return ONLY a JSON array. Each element:
{
  "kind": one of "competitor" | "price" | "offer" | "customer" | "market" | "feedback",
  "subject": the company, product, segment, or person the claim is about,
  "claim": one specific factual claim, stated plainly,
  "value_num": the number if the claim has one, else null,
  "value_unit": e.g. "USD/mo", "USD", "%", "hours/wk", else null,
  "evidence_class": "stated" if the source asserts it, "measured" if the source reports \
an observation or study result, "estimate" only if the source explicitly labels it an estimate,
  "confidence": 0.0-1.0, how confident you are the extraction is faithful to the source,
  "verbatim": an EXACT quote from the source text supporting the claim, under 300 characters
}

Rules:
- The "verbatim" field must appear verbatim in the source. Never paraphrase it. If you cannot \
find an exact supporting quote, drop the record.
- Do not infer, extrapolate, or add outside knowledge. Extract only what the text says.
- Prefer specific claims with numbers over vague ones.
- If the document contains no extractable evidence, return [].
"""


def llm_extract(text: str, subject: str, kind_hint: str = "market",
                model: str = DEFAULT_MODEL, max_chars: int = 60_000):
    """Extract via the Anthropic API. Requires ANTHROPIC_API_KEY."""
    try:
        import anthropic
    except ImportError as exc:
        raise RuntimeError(
            "The 'anthropic' package is not installed. Run: pip install -r requirements.txt"
        ) from exc
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Put it in .env or export it, then re-run. "
            "Use --extractor heuristic to run without an API key."
        )

    client = anthropic.Anthropic()
    body = text[:max_chars]
    msg = client.messages.create(
        model=model,
        max_tokens=8000,
        system=SYSTEM_PROMPT,
        messages=[{
            "role": "user",
            "content": (
                f"Subject under research: {subject}\n"
                f"Expected evidence kind (a hint, not a constraint): {kind_hint}\n\n"
                f"SOURCE TEXT:\n---\n{body}\n---\n\nReturn the JSON array."
            ),
        }],
    )
    raw = "".join(b.text for b in msg.content if getattr(b, "type", None) == "text").strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    try:
        records = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Model did not return valid JSON: {raw[:300]}") from exc

    kept = []
    for rec in records:
        verbatim = (rec.get("verbatim") or "").strip()
        if not verbatim:
            continue
        # Provenance check: the quote must actually be in the source we sent.
        if _normalize(verbatim) not in _normalize(body):
            rec["_dropped_reason"] = "verbatim not found in source"
            continue
        rec.setdefault("evidence_class", "stated")
        rec.setdefault("derivation", None)
        rec["subject"] = rec.get("subject") or subject
        kept.append(rec)
    return kept, len(records) - len(kept)


def _normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()
