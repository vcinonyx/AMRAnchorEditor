"""
aligners.py — pre-fill providers behind one small interface.

A :class:`Prefiller` proposes anchors for one sentence and never writes
anything. The proposals are returned to the annotator, who accepts them per
variable, and accepted anchors then travel the ordinary save path. Automatic
and manual anchoring therefore share exactly one write path, which is what
keeps "what the matcher suggested" and "what the annotator approved" from ever
diverging in the saved file.

A provider sees one sentence as plain values — a Penman string and a UD graph
— and nothing else. No corpus, no store, no filesystem: that is what lets the
same provider run inside the local CLI and inside the stateless web app.

One provider ships: :class:`LevenshteinPrefiller`, the built-in string matcher,
run live per sentence. Adding another source (a neural aligner, a lexicon, a
second annotator's dict) is a new class with ``name`` and ``propose``,
registered in :func:`build_prefillers`; the UI picks up the extra entry in its
source dropdown automatically and nothing else in the tool changes.
"""

from __future__ import annotations

from typing import Protocol

from .core import propose as _levenshtein_propose


class Prefiller(Protocol):
    name: str

    def propose(self, penman_str: str, ud_graph: dict) -> dict[str, str]:
        """Return ``{var: token_id}`` proposals for one sentence (may be empty)."""
        ...


class LevenshteinPrefiller:
    """Live string-similarity matching against the UD lemmas."""

    name = "levenshtein"

    def propose(self, penman_str: str, ud_graph: dict) -> dict[str, str]:
        return _levenshtein_propose(penman_str, ud_graph)


def build_prefillers() -> dict[str, Prefiller]:
    return {p.name: p for p in (LevenshteinPrefiller(),)}
