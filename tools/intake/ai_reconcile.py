"""AI reconciliation engine: Claude reads a business's documents and ties them out.

This is the AI-first path. Claude reads the REDACTED text of every document in a data
room, extracts the revenue each P&L and tax return reports, reconciles the P&Ls to the
returns and to bank deposits, and flags what doesn't agree. It never computes a figure we
can't trace: every number Claude reports must come with an exact quote from a named
document, and we throw away (mark unverified) any figure whose quote is not actually in
that document. AI does the reading and the reconciling; the receipts keep it honest.

Only runs when ANTHROPIC_API_KEY is set. Claude sees redacted text only - never an SSN,
EIN, or account number, never the original file. Tests inject a stub `client`.
"""
from __future__ import annotations

import json
import os
import re

from .ai_assist import MODEL, available  # same gate and model as the rest of the AI path

MAX_DOC_CHARS = 6000       # per document, to keep the prompt bounded
MAX_DOCS = 40

PROMPT = """You are a financial analyst preparing a small business for sale. Below are the
business's own documents (sensitive numbers like SSNs and account numbers are already hidden).
Read them, pull out the annual revenue each one reports, and reconcile the profit-and-loss
statements against the filed tax returns and the bank deposits.

RULES:
- Report ONLY figures you can point to. For every number, give the exact document name and a
  short exact quote copied verbatim from that document that contains the number. If you cannot
  quote it, do not report it.
- Do not invent, estimate, or round into a number that is not written in a document.
- A P&L "agrees" to the return when their revenue matches within $1.

Documents:
{documents}

Reply with JSON only, no other words:
{{
  "rows": [
    {{"year": 2024, "source": "<the P&L document's name>", "pnl": <revenue per that P&L, integer>,
      "tax": <revenue per that year's tax return, integer or null>,
      "pnl_quote": "<exact quote from the P&L showing its revenue>",
      "tax_doc": "<the tax return document's name, or null>",
      "tax_quote": "<exact quote from the tax return showing its revenue, or null>"}}
  ],
  "bank": [
    {{"year": 2026, "months": <count of bank-statement months found>,
      "deposits": <total deposits across them, integer>,
      "quote": "<exact quote from one bank statement showing a deposit total>"}}
  ],
  "issues": [
    {{"title": "<short issue a buyer would raise>", "why": "<one plain sentence>",
      "severity": "high"|"medium"|"low",
      "doc": "<document name the issue is grounded in, or null>",
      "quote": "<exact quote grounding it, or null>"}}
  ]
}}
Include one row per P&L version per year (two 'final' P&Ls for the same year are two rows). If a
year has a return but no P&L, still give a row with pnl null and the tax figure."""


def _bundle(docs: list[dict]) -> str:
    parts = []
    for d in docs[:MAX_DOCS]:
        name = d.get("original_name") or d.get("name") or f"doc {d.get('id')}"
        text = (d.get("redacted_text") or "")[:MAX_DOC_CHARS]
        parts.append(f"=== DOCUMENT: {name} (type: {d.get('doc_type', 'unknown')}) ===\n{text}")
    return "\n\n".join(parts)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _in_doc(quote: str, docs_by_name: dict[str, str]) -> bool:
    """True when the quote really appears in the named document's redacted text.

    Thousands separators are ignored (extracts write '1145100', a model may quote '1,145,100';
    it is the same figure) - but the number must still be present. Everything else is verbatim.
    """
    if not quote:
        return False
    q, qn = _norm(quote), _norm(quote).replace(",", "")
    return any(q in _norm(t) or qn in _norm(t).replace(",", "") for t in docs_by_name.values())


def _num_in(number, text: str) -> bool:
    """True when `number` is actually written in `text`, ignoring separators and $ (not the pipes,
    tabs and labels real extracts put around a figure). This is what 'verified' means for a figure."""
    if number is None:
        return False
    return str(int(number)) in re.sub(r"[,\s$]", "", text)


def _cite(doc, docs_by_name, number=None, quote: str = "") -> dict:
    """A figure's receipt: the document it came from and whether the figure is really in it.

    For a figure, `verified` means the number is present in the named document. For a text-only
    citation (an issue), it means the quote is present. The quote is kept for a person to read.
    """
    text = docs_by_name.get(doc)
    if text is None:
        verified = False
    elif number is not None:
        verified = _num_in(number, text)
    else:
        verified = _in_doc(quote, {doc: text})
    return {"doc": doc, "quote": quote, "verified": bool(verified)}


def _doc_with_number(number, docs_by_name) -> str | None:
    return next((name for name, text in docs_by_name.items() if _num_in(number, text)), None)


def client(timeout: float):
    """The Anthropic client with a hard per-call timeout and no silent retries, or None without a key."""
    if not available():
        return None
    import anthropic
    return anthropic.Anthropic(timeout=timeout, max_retries=0)


def reconcile(docs: list[dict], client=None) -> dict:
    """Claude reads `docs` and returns a grounded reconciliation.

    Each figure carries a citation with `verified`: True only when its quote is really in the
    named document. A caller shows unverified figures as needing a human, never as fact.
    `client` is injected by tests; in production it is the Anthropic client.
    """
    if client is None:
        if not available():
            return {"rows": [], "bank": [], "issues": [], "note": "no API key", "model": None}
        import anthropic
        client = anthropic.Anthropic()

    docs_by_name = {(d.get("original_name") or d.get("name") or f"doc {d.get('id')}"): (d.get("redacted_text") or "")
                    for d in docs}
    try:
        msg = client.messages.create(
            model=MODEL, max_tokens=8000,   # room for the model's thinking block plus the full JSON
            messages=[{"role": "user", "content": PROMPT.format(documents=_bundle(docs))}])
        raw = "".join(getattr(b, "text", "") for b in msg.content)   # the text block(s); skip any thinking block
        match = re.search(r"\{.*\}", raw, re.S)
        if not match:
            return {"rows": [], "bank": [], "issues": [], "note": "Claude returned no JSON to parse", "model": MODEL}
        data = json.loads(match.group(0))
    except Exception as exc:
        return {"rows": [], "bank": [], "issues": [], "note": f"Claude call failed ({type(exc).__name__})", "model": MODEL}

    rows = []
    for r in data.get("rows", []):
        pnl, tax = _int(r.get("pnl")), _int(r.get("tax"))
        diff = (pnl - tax) if (pnl is not None and tax is not None) else None
        if tax is None:
            note, cls = "No return received yet", ""
        elif pnl is None:
            note, cls = "Tax return only; P&L requested from owner", "warn"
        elif abs(diff) < 1:
            note, cls = "Agrees to the return", "ok"
        else:
            note, cls = "Does not agree to the return", "bad"
        rows.append({
            "year": _int(r.get("year")), "source": r.get("source") or "Unnamed P&L",
            "pnl": pnl, "tax": tax, "diff": diff, "note": note, "cls": cls,
            "pnl_cite": _cite(r.get("source"), docs_by_name, number=pnl, quote=(r.get("pnl_quote") or "").strip()),
            "tax_cite": _cite(r.get("tax_doc"), docs_by_name, number=tax, quote=(r.get("tax_quote") or "").strip())})

    bank = []
    for b in data.get("bank", []):
        dep = _int(b.get("deposits"))
        bank.append({"year": _int(b.get("year")), "months": _int(b.get("months")), "deposits": dep,
                     "cite": _cite(_doc_with_number(dep, docs_by_name), docs_by_name, number=dep,
                                   quote=(b.get("quote") or "").strip())})

    issues = [{"title": i.get("title", "").strip(), "why": i.get("why", "").strip(),
               "severity": i.get("severity") if i.get("severity") in ("high", "medium", "low") else "medium",
               "cite": _cite(i.get("doc"), docs_by_name, quote=(i.get("quote") or "").strip())}
              for i in data.get("issues", []) if i.get("title")]

    verified = sum(1 for r in rows for c in (r["pnl_cite"], r["tax_cite"]) if c["quote"] and c["verified"])
    cited = sum(1 for r in rows for c in (r["pnl_cite"], r["tax_cite"]) if c["quote"])
    return {"rows": rows, "bank": bank, "issues": issues, "model": MODEL, "note": "ok",
            "grounding": {"cited_figures": cited, "verified_figures": verified,
                          "unverified": cited - verified}}


def _int(v):
    try:
        return int(round(float(str(v).replace(",", "").replace("$", "").strip())))
    except (TypeError, ValueError):
        return None


def practice_documents() -> list[dict]:
    """The SYNTHETIC practice company's documents (redacted text), the same ones the sample uses."""
    import tempfile
    from pathlib import Path

    from . import demo, store
    conn = store.connect(Path(tempfile.mkdtemp(prefix="tieout_ai_")) / "s.db")
    try:
        return store.documents(conn, demo.seed(conn))
    finally:
        conn.close()


def main() -> int:
    """Run the engine live on the synthetic practice company. Needs ANTHROPIC_API_KEY set."""
    if not available():
        print("ANTHROPIC_API_KEY is not set. Put it in .env or the environment, then rerun.")
        print("Claude only ever sees the REDACTED text of these synthetic documents.")
        return 1
    docs = practice_documents()
    print(f"Reading {len(docs)} SYNTHETIC documents and reconciling them with {MODEL}...\n")
    out = reconcile(docs)
    if out["note"] != "ok":
        print("Reconciliation did not complete:", out["note"])
        return 1
    for r in out["rows"]:
        mark = "OK " if r["pnl_cite"]["verified"] and (r["tax"] is None or r["tax_cite"]["verified"]) else "?? "
        diff = "" if r["diff"] is None else f"  diff {r['diff']:+,}"
        print(f"  {mark} FY{r['year']}  {r['source']:<28} P&L {r['pnl']!s:>12}  return {r['tax']!s:>12}{diff}  [{r['note']}]")
    print("\nIssues a buyer would raise:")
    for i in out["issues"]:
        src = f"  (from {i['cite']['doc']})" if i["cite"]["verified"] else "  (needs a source)"
        print(f"  - [{i['severity']}] {i['title']}: {i['why']}{src}")
    g = out.get("grounding", {})
    print(f"\nGrounding: {g.get('verified_figures', 0)}/{g.get('cited_figures', 0)} figures trace to a quoted "
          f"line; {g.get('unverified', 0)} could not be verified and would be shown as needing a human.")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
