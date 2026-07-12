"""
cli.py — ``anchor-editor-web``, for running the stateless app locally.

Deliberately separate from the ``anchor-editor`` command: that one opens a
folder and writes files, this one opens a port and writes nothing. Sharing a
command would mean one set of flags that half apply.

In production this is not the entry point — ``deploy/wsgi.py`` builds the same
app for gunicorn. This exists so the web mode can be run and looked at without
a container.
"""

from __future__ import annotations

import argparse

from .. import __version__
from .app import create_web_app, demo_index
from .limits import Limits


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="anchor-editor-web",
        description="Anchor Editor (web mode) — stateless server, corpora live "
                    "in the visitor's browser.",
    )
    p.add_argument("--host", default="127.0.0.1",
                   help="Interface to bind (default: 127.0.0.1; 0.0.0.0 to expose).")
    p.add_argument("--port", type=int, default=5006, help="Port (default: 5006).")
    p.add_argument("--max-sentences", type=int,
                   help="Refuse corpora larger than this (default: 2000).")
    p.add_argument("--debug", action="store_true", help="Flask debug mode.")
    p.add_argument("--version", action="version", version=f"anchor-editor {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    limits = Limits.from_env()
    if args.max_sentences:
        limits = Limits(**{**limits.__dict__, "max_sentences": args.max_sentences})

    app = create_web_app(limits)
    demos = demo_index()

    print(f"Anchor Editor {__version__} (web mode) -> http://{args.host}:{args.port}")
    print("  storage:  the visitor's browser — this process writes nothing")
    print(f"  limits:   {limits.max_sentences} sentences, "
          f"{limits.max_content_length // (1024 * 1024)} MB upload, "
          f"{limits.max_nodes} nodes/graph, {limits.dot_timeout_s}s per render")
    if demos:
        for d in demos:
            print(f"  demo:     {d['key']} — {d['name']} ({d['sentences']} sentences)")
    else:
        print("  demo:     none installed (see tools/build_demo.py)")

    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0
