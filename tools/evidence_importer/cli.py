"""Market-evidence importer CLI.

    python3 -m evidence_importer import --url https://competitor.com/pricing --subject "Competitor"
    python3 -m evidence_importer import --file notes.txt --subject "Acme" --extractor heuristic
    python3 -m evidence_importer conversation --contact "Jane Doe" --org "Acme" \
        --date 2026-09-12 --notes notes/jane.md --outside
    python3 -m evidence_importer report
    python3 -m evidence_importer export
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import ingest
from .extract import heuristic_extract, llm_extract, DEFAULT_MODEL
from .store import Store

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "evidence" / "evidence.db"
DEFAULT_CSV = ROOT / "evidence" / "evidence.csv"
SNAPSHOT_DIR = ROOT / "evidence" / "sources"


def _load_dotenv():
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def cmd_import(args) -> int:
    _load_dotenv()

    if args.url:
        # A fetch failure is an ordinary outcome (bad link, offline, site refuses the
        # user agent), not a crash. Print what went wrong and exit non-zero instead of
        # dumping a traceback.
        try:
            src = ingest.from_url(args.url, snapshot_dir=SNAPSHOT_DIR)
        except Exception as exc:
            print(f"Could not fetch {args.url}", file=sys.stderr)
            print(f"  {type(exc).__name__}: {exc}", file=sys.stderr)
            print("  Save the page and re-run with --file, or use --text.", file=sys.stderr)
            return 2
    elif args.file:
        try:
            src = ingest.from_file(args.file)
        except FileNotFoundError:
            print(f"No such file: {args.file}", file=sys.stderr)
            return 2
    elif args.text:
        src = ingest.from_text(args.text, label=args.label or "pasted-text")
    else:
        src = ingest.from_text(sys.stdin.read(), label=args.label or "stdin")

    if not src["text"]:
        print("No text extracted from source.", file=sys.stderr)
        return 2

    subject = args.subject or src.get("title") or "unknown"

    # Safety rail. Test/demo material must never enter the store labelled as real
    # evidence. Anything flagged --synthetic, or whose filename is marked SYNTHETIC,
    # is forced to evidence_class="synthetic" no matter what the extractor said.
    origin_name = Path(src["source_file"] or src["source_url"] or "").name.upper()
    force_synthetic = args.synthetic or origin_name.startswith("SYNTHETIC")
    if force_synthetic:
        print("  NOTE: source marked synthetic - all rows stored as evidence_class='synthetic'")

    if args.extractor == "llm":
        records, dropped = llm_extract(src["text"], subject, args.kind, model=args.model)
        extractor = f"llm:{args.model}"
        if dropped:
            print(f"  dropped {dropped} record(s): quote not found verbatim in source")
    else:
        records = heuristic_extract(src["text"], subject, args.kind)
        extractor = "heuristic:v1"

    with Store(args.db) as store:
        source_id = store.upsert_source(
            sha256=src["sha256"], source_url=src["source_url"], source_file=src["source_file"],
            title=src["title"], retrieved_at=src["retrieved_at"],
            snapshot_path=src["snapshot_path"], nbytes=src["bytes"],
        )
        inserted = skipped = rejected = 0
        for rec in records:
            try:
                _, was_new = store.add_evidence(
                    kind=rec.get("kind") or args.kind,
                    subject=rec.get("subject") or subject,
                    claim=rec["claim"],
                    value_num=rec.get("value_num"),
                    value_unit=rec.get("value_unit"),
                    evidence_class=("synthetic" if force_synthetic
                                    else rec.get("evidence_class", "stated")),
                    confidence=rec.get("confidence"),
                    derivation=rec.get("derivation"),
                    verbatim=rec["verbatim"],
                    source_id=source_id,
                    source_sha=src["sha256"],
                    extractor=extractor,
                )
                inserted += was_new
                skipped += (not was_new)
            except (ValueError, KeyError) as exc:
                rejected += 1
                print(f"  rejected: {exc}", file=sys.stderr)

        counts = store.counts()
        n = store.export_csv(args.csv)

    origin = src["source_url"] or src["source_file"]
    print(f"source     : {origin}")
    print(f"extractor  : {extractor}")
    print(f"inserted   : {inserted}   duplicate: {skipped}   rejected: {rejected}")
    print(f"store total: {counts['evidence']} evidence rows from {counts['sources']} sources")
    print(f"exported   : {n} rows -> {args.csv}")
    return 0


def cmd_conversation(args) -> int:
    with Store(args.db) as store:
        source_id = None
        if args.notes and Path(args.notes).exists():
            src = ingest.from_file(args.notes)
            source_id = store.upsert_source(
                sha256=src["sha256"], source_file=src["source_file"], title=src["title"],
                retrieved_at=src["retrieved_at"], nbytes=src["bytes"],
            )
        store.add_conversation(
            contact=args.contact, org=args.org, role=args.role,
            inside_circle=not args.outside, spoke_on=args.date,
            channel=args.channel, notes_file=args.notes, source_id=source_id,
        )
        c = store.counts()
    print(f"logged. conversations: {c['conversations']} "
          f"({c['outside_circle']} outside close circle)")
    print("Sept 17 target: 8 conversations, at least 4 outside the close circle.")
    return 0


def cmd_report(args) -> int:
    with Store(args.db) as store:
        c = store.counts()
        rows = store.rows()
    print(f"sources        : {c['sources']}")
    print(f"evidence rows  : {c['evidence']}")
    print(f"conversations  : {c['conversations']} ({c['outside_circle']} outside close circle)")
    by_class: dict[str, int] = {}
    by_kind: dict[str, int] = {}
    for r in rows:
        by_class[r["evidence_class"]] = by_class.get(r["evidence_class"], 0) + 1
        by_kind[r["kind"]] = by_kind.get(r["kind"], 0) + 1
    if by_kind:
        print("\nby kind :", ", ".join(f"{k}={v}" for k, v in sorted(by_kind.items())))
        print("by class:", ", ".join(f"{k}={v}" for k, v in sorted(by_class.items())))
    unsourced = [r for r in rows if not (r["source_url"] or r["source_file"])]
    print(f"\nprovenance check: {len(unsourced)} rows without a source "
          f"({'PASS' if not unsourced else 'FAIL'})")
    return 0


def cmd_export(args) -> int:
    with Store(args.db) as store:
        n = store.export_csv(args.csv)
    print(f"exported {n} rows -> {args.csv}")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="evidence_importer",
                                description="Import market evidence with provenance.")
    p.add_argument("--db", default=str(DEFAULT_DB))
    p.add_argument("--csv", default=str(DEFAULT_CSV))
    sub = p.add_subparsers(dest="cmd", required=True)

    imp = sub.add_parser("import", help="import evidence from a URL, file, text, or stdin")
    grp = imp.add_mutually_exclusive_group()
    grp.add_argument("--url")
    grp.add_argument("--file")
    grp.add_argument("--text")
    imp.add_argument("--label", help="label for text/stdin sources")
    imp.add_argument("--subject", help="who or what the evidence is about")
    imp.add_argument("--kind", default="market",
                     choices=["competitor", "price", "offer", "customer", "market", "feedback"])
    imp.add_argument("--extractor", default="heuristic", choices=["heuristic", "llm"])
    imp.add_argument("--model", default=DEFAULT_MODEL)
    imp.add_argument("--synthetic", action="store_true",
                     help="source is test/demo material; store every row as synthetic")
    imp.set_defaults(func=cmd_import)

    conv = sub.add_parser("conversation", help="log a customer conversation")
    conv.add_argument("--contact", required=True)
    conv.add_argument("--date", required=True, help="YYYY-MM-DD")
    conv.add_argument("--org")
    conv.add_argument("--role")
    conv.add_argument("--channel", default="in person")
    conv.add_argument("--notes", help="path to notes file")
    conv.add_argument("--outside", action="store_true",
                      help="contact is OUTSIDE our close circle")
    conv.set_defaults(func=cmd_conversation)

    rep = sub.add_parser("report", help="status of the evidence store")
    rep.set_defaults(func=cmd_report)

    exp = sub.add_parser("export", help="re-export the CSV view")
    exp.set_defaults(func=cmd_export)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
