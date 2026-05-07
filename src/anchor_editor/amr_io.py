"""
amr_io.py — reading AMR corpora and CoNLL-U files, and converting them to the
plain-dict graph shape the rest of the tool works with.

Everything downstream (the aligners, the renderer, the store) speaks two dicts:

    AMR graph   {"nodes": {var: {"concept"|"pred", "type", "var"}},
                 "edges": [{"src", "label", "tar"}],
                 "meta":  {...}}

    UD graph    {"nodes": {token_id: {"form", "lemma", "upos", ...FEATS}},
                 "edges": [{"src", "label", "tar"}]}

Token ids are strings, matching the CoNLL-U ID column. UD graphs carry a
sentinel node ``"0"`` standing for the dependency root; it is not a token and
is skipped by every consumer (meta building, alignment, rendering).

This module is the tool's single source for the *anchorability* convention
(:func:`is_excluded`): structural AMR concepts that annotators never anchor.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import penman

#: AMR concepts that carry no surface form of their own. ``and``/``or`` and
#: ``multi-sentence`` are pure structure; ``name`` heads a literal chain whose
#: parent is anchored instead; ``amr-unknown``/``truth-value`` mark questions.
SKIP_CONCEPTS = frozenset({
    "name", "and", "or", "multi-sentence", "amr-unknown", "truth-value",
})


@dataclass(frozen=True)
class AMRRecord:
    sent_id: str
    sentence: str
    penman_str: str


def is_excluded(concept: str) -> bool:
    """True for concepts the editor greys out (not normally anchorable).

    Covers the reification frames (``-91``), the structural concepts above,
    string literals, and polarity/negation markers (``-``). The UI can unlock
    these per session with the "allow -91" / "edit excluded" toggles.
    """
    return (
        concept.endswith("-91")
        or concept in SKIP_CONCEPTS
        or concept.startswith('"')
        or concept.startswith("-")
    )


# ── corpus reading ──────────────────────────────────────────────────────────

def read_amr_corpus(path: Path) -> list[AMRRecord]:
    """Read AMR blocks with ``# ::id`` and optional ``# ::snt`` / ``# ::tok``.

    Blocks are separated by blank lines. A block without ``::id``, or with no
    Penman body, is skipped — comment-only preambles are therefore harmless.
    """
    records: list[AMRRecord] = []

    for block in path.read_text(encoding="utf-8").split("\n\n"):
        block = block.strip()
        if not block:
            continue

        id_match = re.search(r"^#\s*::id\s+(\S+)", block, flags=re.MULTILINE)
        if not id_match:
            continue

        sent_match = re.search(r"^#\s*::(?:snt|tok)\s+(.+)$", block, flags=re.MULTILINE)
        penman_lines = [line for line in block.splitlines() if not line.startswith("#")]
        penman_str = "\n".join(penman_lines).strip()
        if not penman_str:
            continue

        records.append(
            AMRRecord(
                sent_id=id_match.group(1),
                sentence=sent_match.group(1).strip() if sent_match else "",
                penman_str=penman_str,
            )
        )

    return records


def load_conllu(path: Path) -> dict[str, dict]:
    """CoNLL-U → ``{sent_id: ud_graph}``, keeping morphological FEATS.

    Multi-word-token ranges (``1-2``) and empty nodes (``1.1``) are skipped:
    the editor anchors to real token ids only. FEATS are flattened into the
    node dict (``Number=Sing`` → ``{"Number": "Sing"}``) so downstream tools
    can reuse the same parse without re-reading the file.
    """
    graphs: dict[str, dict] = {}
    sid: str | None = None
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def flush() -> None:
        nonlocal sid, nodes, edges
        if sid is not None and nodes:
            graphs[sid] = {"nodes": {"0": _ROOT_NODE.copy(), **nodes}, "edges": edges}
        sid, nodes, edges = None, {}, []

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# sent_id"):
            flush()
            sid = line.split("=", 1)[1].strip()
        elif not line.strip():
            flush()
        elif sid is not None and not line.startswith("#"):
            cols = line.split("\t")
            if len(cols) < 8 or not cols[0].isdigit():
                continue  # MWT ranges (1-2) and empty nodes (1.1)
            tid, form, lemma, upos, xpos, feats, head, deprel = cols[:8]
            node = {"id": tid, "form": form, "lemma": lemma, "upos": upos}
            if xpos and xpos != "_":
                node["xpos"] = xpos
            if feats and feats != "_":
                for fv in feats.split("|"):
                    if "=" in fv:
                        k, v = fv.split("=", 1)
                        node[k] = v
            nodes[tid] = node
            edges.append({"src": head, "label": deprel, "tar": tid})
    flush()
    return graphs


#: Sentinel for the dependency root. Deliberately has no "lemma": that is what
#: keeps it out of alignment scoring.
_ROOT_NODE = {"id": "0", "form": "_0_"}


