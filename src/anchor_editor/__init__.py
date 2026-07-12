"""
Anchor Editor — a browser tool for anchoring AMR variables to UD tokens.

Given a folder with an AMR corpus, it produces (and lets a human correct) an
anchor dict::

    {sent_id: {amr_variable: ud_token_id}}

Everything else is derived: a missing UD parse is produced with Stanza, the UI
metadata is built from that parse, and a blank or pre-filled anchor template is
created to start from. Inputs are never written; saves land in versioned
``*.fixed.*.json`` files.

Command line::

    anchor-editor path/to/corpus            # or: python -m anchor_editor ...

Library::

    from anchor_editor import resolve_config, prepare_data_dir, create_app

    config = prepare_data_dir(resolve_config("path/to/corpus"))
    app = create_app(config)                # a plain Flask app

The pieces are usable on their own as well: ``anchor_editor.amr_io`` reads AMR
and CoNLL-U into plain dicts, ``anchor_editor.core`` computes everything the
editor knows about one sentence, and
``anchor_editor.levenshtein.levenshtein_anchor`` anchors a sentence headlessly,
with no Flask involved.

The public names below are resolved lazily, on attribute access, and that is
load-bearing rather than an optimisation: ``anchor_editor.web`` is deployed as
a stateless service that must not be able to touch the filesystem, and eager
imports here would pull ``saving``, ``config`` and ``generate`` into its import
graph through the package root. See ``tests/test_stateless.py``.

See README.md for the workflow and docs/ for the file formats and HTTP API.
"""

from __future__ import annotations

import importlib

__version__ = "1.1.0"

#: public name -> the module that defines it
_EXPORTS = {
    "ConfigError": "config",
    "EditorConfig": "config",
    "resolve_config": "config",
    "CorpusStore": "corpus",
    "prepare_data_dir": "generate",
    "levenshtein_anchor": "levenshtein",
    "SaveManager": "saving",
    "create_app": "server",
}

__all__ = [*sorted(_EXPORTS), "__version__"]


def __getattr__(name: str):
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(f".{module}", __name__), name)


def __dir__() -> list[str]:
    return sorted([*globals(), *_EXPORTS])
