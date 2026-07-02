"""
core.py — what the editor computes about one sentence, with no I/O at all.

Everything here takes plain values (a Penman string, a token dict, an anchor
mapping) and returns plain values. No paths, no config, no store, no Flask.

That constraint is what lets the same code serve two very different
front-ends: the local CLI, where a ``CorpusStore`` holds the corpus in server
memory and writes files, and the web app, where the corpus lives in the
browser and the server is stateless. Both call these four functions, so
"which variables are anchorable", "what counts as anchored" and "what does the
matcher propose" cannot drift apart between them.
"""

from __future__ import annotations

from .amr_io import alignment_graph, amr_vars, is_excluded
from .levenshtein import levenshtein_anchor


def sentence_view(penman_str: str, ud_tokens: dict[str, dict],
                  anchors: dict[str, str],
                  fallback_vars: dict[str, str] | None = None) -> dict:
    """The per-variable view the editor renders for one sentence.

    ``fallback_vars`` supplies concepts for variables the Penman no longer
    has (a stale metadata file, say); live concepts always win, so editing the
    corpus and reloading does not require rebuilding the metadata.
    """
    concepts = amr_vars(penman_str)
    merged = {**(fallback_vars or {}), **concepts}
    variables: dict[str, dict] = {}
    for var, concept in merged.items():
        uid = anchors.get(var)
        variables[var] = {
            "concept": concept,
            "excluded": is_excluded(concept),
            "anchor": uid,
            "anchor_form": ud_tokens.get(str(uid), {}).get("form") if uid else None,
        }
    return variables


def sentence_counts(penman_str: str, anchors: dict[str, str]) -> dict:
    """Anchoring progress for one sentence.

    Excluded variables are counted but never wanted, so ``unanchored`` reaching
    zero means the sentence is genuinely finished.
    """
    concepts = amr_vars(penman_str)
    excluded = sum(1 for c in concepts.values() if is_excluded(c))
    anchorable = [v for v, c in concepts.items() if not is_excluded(c)]
    anchored = sum(1 for v in anchorable if v in anchors)
    return {
        "total_vars": len(concepts),
        "excluded": excluded,
        "anchored": anchored,
        "unanchored": len(anchorable) - anchored,
    }


def propose(penman_str: str, ud_graph: dict) -> dict[str, str]:
    """Run the built-in matcher over one sentence. Empty on missing input."""
    if not penman_str or not ud_graph:
        return {}
    return dict(levenshtein_anchor(alignment_graph(penman_str), ud_graph))


def shape_proposals(proposals: dict[str, str], penman_str: str,
                    ud_tokens: dict[str, dict], anchors: dict[str, str],
                    include_all: bool = False) -> dict[str, dict]:
    """Annotate proposals with form/conflict and drop the ones not wanted.

    Default: only currently-unanchored, non-excluded variables, so accepting
    everything can never overwrite a decision the annotator already made. With
    ``include_all``, anchored variables whose proposal *differs* are included
    too and flagged ``conflict`` — the review mode for auditing an existing
    dict against the matcher.
    """
    concepts = amr_vars(penman_str)
    out: dict[str, dict] = {}
    for var, tid in proposals.items():
        concept = concepts.get(var)
        if concept is None or is_excluded(concept):
            continue
        current = anchors.get(var)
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
