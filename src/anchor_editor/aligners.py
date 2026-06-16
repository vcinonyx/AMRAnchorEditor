"""
aligners.py — pre-fill providers behind one small interface.

A :class:`Prefiller` proposes anchors for one sentence and never writes
anything. ``POST /prefill/<sid>`` returns the proposals; the annotator accepts
them per variable in the UI, and accepted anchors then travel the ordinary
``/save`` path. Automatic and manual anchoring therefore share exactly one
write path, which is what keeps "what the matcher suggested" and "what the
annotator approved" from ever diverging in the saved file.

One provider ships: :class:`LevenshteinPrefiller`, the built-in string matcher,
run live per sentence — cheap enough to call on every navigation. Adding
another source (a neural aligner, a lexicon, a second annotator's dict) is a
new class with ``name`` and ``propose``, registered in :func:`build_prefillers`;
the UI picks up the extra entry in its source dropdown automatically and
nothing else in the tool changes.
"""

from __future__ import annotations

from typing import Protocol

from .amr_io import alignment_graph, amr_vars, is_excluded
from .corpus import CorpusStore
from .levenshtein import levenshtein_anchor


class Prefiller(Protocol):
    name: str

    def propose(self, sid: str, store: CorpusStore) -> dict[str, str]:
        """Return ``{var: token_id}`` proposals for one sentence (may be empty)."""
        ...


class LevenshteinPrefiller:
    """Live string-similarity matching against the UD lemmas."""

    name = "levenshtein"

    def propose(self, sid: str, store: CorpusStore) -> dict[str, str]:
        penman_str = store.amr.get(sid)
        ud_graph = store.ud.get(sid)
        if not penman_str or not ud_graph:
            return {}
        return dict(levenshtein_anchor(alignment_graph(penman_str), ud_graph))


def build_prefillers() -> dict[str, Prefiller]:
    return {p.name: p for p in (LevenshteinPrefiller(),)}


def filter_proposals(proposals: dict[str, str], sid: str, store: CorpusStore,
                     include_all: bool) -> dict[str, dict]:
    """Shape proposals for the API: annotate form/conflict, drop excluded vars.

    Default: only currently-unanchored variables, so accepting everything can
    never overwrite an annotator's decision. With ``include_all``, anchored
    variables whose proposal *differs* are included as well and flagged
    ``conflict`` — that is the review mode for auditing an existing dict
    against the matcher.
    """
    payload = store.sentence_payload(sid) or {}
    variables = payload.get("vars", {})
    ud_tokens = payload.get("ud_tokens", {})
    concepts = amr_vars(store.amr.get(sid, ""))
    out: dict[str, dict] = {}
    for var, tid in proposals.items():
        info = variables.get(var)
        if info is None or is_excluded(concepts.get(var, "")):
            continue
        current = info.get("anchor")
        if current is not None:
            if not include_all or str(current) == str(tid):
                continue
            conflict = True
        else:
            conflict = False
        out[var] = {
            "token_id": str(tid),
            "form": ud_tokens.get(str(tid), {}).get("form", ""),
            "conflict": conflict,
        }
    return out
