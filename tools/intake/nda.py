"""The confidentiality agreement (NDA) a business owner reads and signs electronically in the portal.

The wording is versioned. Each signature is recorded against the version and a hash of the exact text the owner saw,
so a later wording change never alters what an earlier signer agreed to. The text is plain-language and has not been
reviewed by a lawyer; have an adviser review it, then change VERSION when the wording changes.
"""
from __future__ import annotations

import hashlib
import os

VERSION = "2026-12-03"
TITLE = "Confidentiality agreement"

# (heading, paragraph). Headings may be empty.
_BASE_CLAUSES: list[tuple[str, str]] = [
    ("Who this is between",
     "This agreement is between you, signing on behalf of the business named in your Tieout workspace (the "
     "“Business”), and Tieout, a student company at Washington and Lee University (“Tieout”, “we”)."),
    ("Why we need it",
     "You are going to share financial and business records with us so that we can organize and cross-check them and "
     "help prepare the Business for a sale or a buyer’s due diligence (the “Purpose”)."),
    ("What counts as confidential",
     "Everything the Business shares with us through this site or otherwise for the Purpose, including financial "
     "statements, tax returns, bank records, customer, payroll and contract information, and the fact that the "
     "Business is considering a sale (“Confidential Information”)."),
    ("What we promise",
     "We will use Confidential Information only for the Purpose. We will not sell it, publish it, or show it to a buyer "
     "or anyone else without your written permission, except to Tieout team members and advisers who need it for the "
     "Purpose and are bound to keep it confidential, or where the law requires it, in which case we will tell you first "
     "if we lawfully can. We will protect it with reasonable care."),
    ("Optional AI reconciliation",
     "By signing this version, you give Tieout written permission to send redacted working copies of the Business’s "
     "profit and loss statements, tax returns, and bank records to Anthropic, an outside AI service, for the Purpose "
     "of comparing reported figures and flagging differences. Tieout removes sensitive identifiers such as Social "
     "Security, tax identification, and bank account numbers from the working copies before sending them. "
     "The copies still contain confidential financial information. A Tieout team member checks the results against "
     "the source records before any results are shared. If you prefer us to reconcile your records without AI, "
     "contact Tieout before signing."),
    ("Optional routine document sorting",
     "When Tieout has explicitly enabled routine-model sorting for real owner uploads and names the provider in this "
     "agreement, by signing you also give Tieout written permission to send redacted working copies of documents you "
     "upload to that named provider for initial document-type sorting (for example, placing a file as a bank "
     "statement or contract). Tieout removes sensitive identifiers such as Social Security, tax identification and "
     "bank account numbers first. If this routine-model paragraph names no provider, Tieout will not send your "
     "real-room uploads to any routine-model provider."),
    ("What isn’t covered",
     "Information that is already public through no fault of ours, that we already lawfully had, that we receive from "
     "someone else who was free to share it, or that we develop independently without using your information."),
    ("Returning or deleting your records",
     "When you ask, or when our work ends, we will delete or return your records, except copies kept in encrypted "
     "backups until they expire, which stay confidential under this agreement."),
    ("How long it lasts",
     "These promises last for two years after our work for the Business ends."),
    ("Nothing else is implied",
     "This agreement does not transfer ownership of any information, does not oblige either side to do further "
     "business, and is not an engagement letter. Tieout is not a CPA firm and gives no assurance on financial statements."),
    ("Signing electronically",
     "By typing your name and selecting “I agree and sign”, you agree that this is your electronic signature, "
     "that you are authorized to sign for the Business, and that it has the same effect as a signature on paper. "
     "We record the date, your account, and the version of this text."),
]


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _routine_provider() -> str | None:
    from . import ai_assist
    ai_assist._load_env()
    if not _flag("ROUTINE_MODEL_REAL_UPLOADS_ENABLED"):
        return None
    return (os.environ.get("ROUTINE_MODEL_PROVIDER") or "").strip() or None


def clauses() -> list[tuple[str, str]]:
    out = list(_BASE_CLAUSES)
    provider = _routine_provider()
    if provider:
        heading, body = out[5]
        out[5] = (heading, body + f" The named routine-model provider for this version is {provider}.")
    return out


def text() -> str:
    """The exact wording, as one string, for hashing and for the record."""
    body = "\n\n".join(f"{h}\n{p}" if h else p for h, p in clauses())
    return f"{TITLE} (version {VERSION})\n\n{body}"


def text_hash() -> str:
    return hashlib.sha256(text().encode("utf-8")).hexdigest()


CLAUSES = clauses()
