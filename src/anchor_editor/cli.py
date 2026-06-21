"""
cli.py — command line entry point (``anchor-editor``).

Flow, in order, each step failing loudly rather than guessing:

    resolve_config     discover the corpus files, refuse ambiguity
    prepare_data_dir   generate whatever is missing (CoNLL-U, meta, template)
    CorpusStore        load and cross-check everything once
    create_app         build the Flask app
    banner + run       print every path in play, then serve

The banner is not decoration. It names the file that was *loaded* and the two
files that will be *written*, so an annotator can see before typing a single
anchor that the session will not overwrite the dict it started from.
"""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .config import DEFAULT_HOST, DEFAULT_PORT, ConfigError, resolve_config
from .corpus import CorpusStore
from .generate import prepare_data_dir
from .saving import SaveManager
from .server import create_app


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="anchor-editor",
        description="Anchor Editor — align AMR variables to UD tokens in a browser.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  anchor-editor corpora/fracas\n"
            "      open the folder; generate anything missing; resume where the\n"
            "      last session left off\n"
            "  anchor-editor corpora/fracas --anchor corpora/fracas/anchor_dict_gold.json\n"
            "      edit one specific dict (required when the folder holds several)\n"
            "  anchor-editor corpora/fracas --out-dir work/session1 --prefill levenshtein\n"
            "      keep the corpus folder read-only; bootstrap a fresh template\n"
        ),
    )
    p.add_argument("data_dir", metavar="DATA_DIR",
                   help="Folder holding the corpus (*.amr.txt) and its artifacts.")
    p.add_argument("--out-dir", metavar="DIR",
                   help="Where generated files and saves go (default: DATA_DIR).")
    p.add_argument("--amr", metavar="PATH", help="Explicit AMR corpus (overrides discovery).")
    p.add_argument("--ud", metavar="PATH", help="Explicit CoNLL-U file (overrides discovery).")
    p.add_argument("--meta", metavar="PATH", help="Explicit meta file (overrides discovery).")
    p.add_argument("--anchor", metavar="PATH",
                   help="Explicit anchor dict to load. Required when discovery "
                        "finds more than one candidate; also skips resuming from "
                        "a previous session's .fixed.latest.json.")
    p.add_argument("--prefill", choices=["none", "levenshtein"], default="none",
                   help="Bootstrap a freshly generated anchor template with "
                        "Levenshtein anchors (default: none — start blank). "
                        "Only applies when no dict exists yet.")
    p.add_argument("--no-generate", action="store_true",
                   help="Fail instead of generating a missing CoNLL-U / meta / template.")
    p.add_argument("--host", default=DEFAULT_HOST,
                   help=f"Interface to bind (default: {DEFAULT_HOST}).")
    p.add_argument("--port", type=int, default=DEFAULT_PORT,
                   help=f"Port to serve on (default: {DEFAULT_PORT}).")
    p.add_argument("--debug", action="store_true", help="Flask debug mode (auto-reload).")
    p.add_argument("--version", action="version", version=f"anchor-editor {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = resolve_config(
            args.data_dir, out_dir=args.out_dir, amr=args.amr, ud=args.ud,
            meta=args.meta, anchor=args.anchor, prefill=args.prefill,
            host=args.host, port=args.port, no_generate=args.no_generate,
            debug=args.debug,
        )
        config = prepare_data_dir(config)
        store = CorpusStore(config)
    except (ConfigError, FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    app = create_app(config, store)
    saver: SaveManager = app.config["EDITOR"]["saver"]

    print(f"Anchor Editor {__version__} -> http://{config.host}:{config.port}")
    print(f"Corpus:  {config.label}  ({len(store.sent_ids)} sentences)")
    print(f"  AMR:     {config.amr}")
    print(f"  UD:      {config.ud}")
    print(f"  Meta:    {config.meta}")
    print(f"  Anchors: {config.anchor}  (loaded, never written)")
    print(f"  Save ->  {saver.session_file}")
    print(f"           {saver.latest_file}")
    for w in store.warnings:
        print(f"  warning: {w}")

    app.run(host=config.host, port=config.port, debug=config.debug)
    return 0
