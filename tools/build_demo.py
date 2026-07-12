#!/usr/bin/env python3
"""
build_demo.py — bake a small corpus into a demo bundle for the web app.

A first-time visitor needs something to open, and the public deployment cannot
parse anything for them. So a handful of sentences are converted once, here,
and shipped as package data: opening the demo is then a GET and a write to
IndexedDB, with no `dot` and no Penman parsing in the request path.

Ten sentences, not a hundred: enough to show every interaction (a name chain,
a quantifier, a passive, a copula) and small enough that publishing it does
not mean publishing a gold standard.

Usage::

    python tools/build_demo.py \\
        --amr  ../alignment/data/fracas_gold_111/fracas_gold_subset.amr.txt \\
        --ud   ../alignment/data/fracas_gold_111/fracas_ud.conllu \\
        --anchors ../alignment/data/fracas_gold_111/anchor_dict_gold_complete.json \\
        --out  src/anchor_editor/web/demo/fracas.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from anchor_editor.ingest import build_records, normalize_anchor_dict  # noqa: E402

#: Chosen for phenomenon coverage, not at random: a name chain, a possessive
#: and its passive counterpart, three quantifier shapes, a copula, a degree
#: chain. Every one of them is fully anchored in the gold data, so the demo
#: shows what a finished sentence looks like as well as an empty one.
DEFAULT_IDS = [
    "fracas-081.hypothesis_yes",   # Jones signed the contract.
    "fracas-197.premise_0",        # John has a genuine diamond.
    "fracas-114.premise_0",        # Mary used her workstation.
    "fracas-114.hypothesis_yes",   # Mary's workstation was used.
    "fracas-085.hypothesis_no",    # Six lawyers signed the contract.
    "fracas-105.hypothesis_no",    # No accountants attended the meeting.
    "fracas-109.hypothesis_no",    # Some accountants attended the meeting.
    "fracas-202.premise_0",        # Every mammal is an animal.
    "fracas-007.premise_0",        # Some great tenors are Swedish.
    "fracas-006.premise_0",        # No really great tenors are modest.
]

DESCRIPTION = ("Ten sentences from the FraCaS textual-inference suite, with "
               "gold anchors already in place — open it to see what a finished "
               "corpus looks like, or clear an anchor and put it back.")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--amr", type=Path, required=True)
    p.add_argument("--ud", type=Path, required=True)
    p.add_argument("--anchors", type=Path, help="Anchor dict to ship as the baseline.")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--name", default="FraCaS (10 sentences)")
    p.add_argument("--ids", nargs="*", default=DEFAULT_IDS,
                   help="Sentence ids to keep (default: the curated ten).")
    args = p.parse_args()

    result = build_records(args.amr.read_text(encoding="utf-8"),
                           args.ud.read_text(encoding="utf-8"))
    wanted = list(args.ids)
    by_id = {r.sent_id: r for r in result.records}
    missing = [sid for sid in wanted if sid not in by_id]
    if missing:
        p.error(f"not in the corpus: {', '.join(missing)}")

    records = [by_id[sid].as_dict() for sid in wanted]

    anchors: dict = {}
    if args.anchors:
        raw = json.loads(args.anchors.read_text(encoding="utf-8"))
        anchors, problems = normalize_anchor_dict(raw, set(wanted))
        anchors = {sid: a for sid, a in anchors.items() if a}
        for note in problems:
            print(f"  note: {note}", file=sys.stderr)

    bundle = {
        "format": "anchor-editor-corpus",
        "version": 1,
        "name": args.name,
        "description": DESCRIPTION,
        "sentences": records,
        "anchors": anchors,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(bundle, ensure_ascii=False, indent=1),
                        encoding="utf-8")

    anchored = sum(len(a) for a in anchors.values())
    size = args.out.stat().st_size / 1024
    print(f"{args.out}: {len(records)} sentences, {anchored} anchors, {size:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
