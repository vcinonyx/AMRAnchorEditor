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

from .levenshtein import levenshtein_anchor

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
    """:func:`read_amr_text` for a file on disk."""
    return read_amr_text(path.read_text(encoding="utf-8"))


def read_amr_text(text: str) -> list[AMRRecord]:
    """Read AMR blocks with ``# ::id`` and optional ``# ::snt`` / ``# ::tok``.

    Blocks are separated by blank lines. A block without an id, or with no
    Penman body, is skipped — comment-only preambles are therefore harmless.

    ``# ::sent_id`` is accepted as a spelling of ``# ::id``: the AMR 3.0
    release files (Little Prince among them) use it, and rejecting them means
    silently reading zero sentences from a perfectly good corpus. Trailing
    fields on the same line (``::date``, ``::annotator``) are ignored.
    """
    records: list[AMRRecord] = []

    for block in text.split("\n\n"):
        block = block.strip()
        if not block:
            continue

        id_match = re.search(r"^#\s*::(?:sent_)?id\s+(\S+)", block, flags=re.MULTILINE)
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
    """:func:`load_conllu_text` for a file on disk."""
    return load_conllu_text(path.read_text(encoding="utf-8"))


def load_conllu_text(text: str) -> dict[str, dict]:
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

    for line in text.splitlines():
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


def write_conllu(records: list[AMRRecord], parses: dict[str, list[dict]],
                 out_path: Path) -> Path:
    """Write 10-column CoNLL-U with ``# sent_id`` / ``# text`` headers.

    ``parses`` maps sent_id to a list of token dicts with the keys
    ``id form lemma upos xpos feats head deprel``.
    """
    lines: list[str] = []
    for rec in records:
        lines += [f"# sent_id = {rec.sent_id}", f"# text = {rec.sentence}"]
        for tok in parses.get(rec.sent_id, []):
            lines.append("\t".join([
                str(tok["id"]), tok["form"], tok.get("lemma") or tok["form"],
                tok.get("upos") or "_", tok.get("xpos") or "_",
                tok.get("feats") or "_", str(tok.get("head", 0)),
                tok.get("deprel") or "_", "_", "_",
            ]))
        lines.append("")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


# ── AMR → graph dict ────────────────────────────────────────────────────────

def amr_vars(penman_str: str) -> dict[str, str]:
    """Return ``{var: concept}`` for AMR instance nodes only.

    These — and only these — are the anchorable units. Unparseable Penman
    yields an empty dict rather than raising: one broken sentence must not
    take down the corpus.
    """
    try:
        graph = penman.decode(penman_str)
    except Exception:
        return {}

    return {triple[0]: triple[2] for triple in graph.triples if triple[1] == ":instance"}


def penman_to_alignment_graph(penman_str: str) -> dict:
    """Convert Penman into the minimal graph dict used for alignment.

    Predicate concepts (``run-01``) land under the "pred" key, everything else
    under "concept" — the aligner strips the sense suffix from the former.
    Attributes (``:quant 3``, ``:op1 "Mary"``) become synthetic nodes named
    ``{src}_{role}_{value}`` so literals can participate in matching.
    """
    graph = penman.decode(penman_str)

    nodes: dict[str, dict] = {}
    for instance in graph.instances():
        concept = instance.target
        if re.search(r"-\d\d$", concept):
            nodes[instance.source] = {
                "pred": concept,
                "type": "V",
                "var": instance.source,
            }
        else:
            nodes[instance.source] = {
                "concept": concept,
                "type": "V",
                "var": instance.source,
            }

    edges: list[dict] = []
    for edge in graph.edges():
        edges.append({
            "src": edge.source,
            "label": edge.role[1:],
            "tar": edge.target,
        })

    for attr in graph.attributes():
        value = str(attr.target).replace('"', "")
        var = f"{attr.source}_{attr.role[1:]}_{value}"
        nodes[var] = {
            "concept": value,
            "type": "V",
            "var": var,
        }
        edges.append({
            "src": attr.source,
            "label": attr.role[1:],
            "tar": var,
        })

    return {"nodes": nodes, "edges": edges, "meta": dict(graph.metadata)}


def combine_name_literals(amr_graph: dict) -> dict:
    """Fold ``:op`` literals under each name node into one combined literal.

    ``name -op1-> "John" -op2-> "Smith"`` becomes ``name -[]-> "John Smith"``,
    the shape :func:`~anchor_editor.levenshtein.levenshtein_anchor` expects
    when it matches a named entity's parent against the surface string.
    """
    nodes = dict(amr_graph["nodes"])
    edges = list(amr_graph["edges"])

    name_vars = [
        var for var, feats in nodes.items()
        if feats.get("concept") == "name"
    ]

    for name_var in name_vars:
        op_edges = [
            edge for edge in edges
            if edge["src"] == name_var and isinstance(edge["label"], str)
            and edge["label"].startswith("op")
        ]
        if not op_edges:
            continue

        def op_index(edge: dict) -> int:
            match = re.search(r"\d+$", edge["label"])
            return int(match.group(0)) if match else 0

        op_edges.sort(key=op_index)
        literal_vars = [edge["tar"] for edge in op_edges]
        literal_parts = [
            nodes[var].get("concept", "")
            for var in literal_vars
            if var in nodes
        ]
        literal = " ".join(part for part in literal_parts if part)
        if not literal:
            continue

        for var in literal_vars:
            nodes.pop(var, None)

        edges = [edge for edge in edges if edge not in op_edges]
        combined_var = f"{name_var}_{literal}"
        nodes[combined_var] = {"concept": literal, "type": "V", "var": combined_var}
        edges.append({"src": name_var, "label": {}, "tar": combined_var})

    return {"nodes": nodes, "edges": edges, "meta": dict(amr_graph.get("meta", {}))}


def alignment_graph(penman_str: str) -> dict:
    """Penman → the alignment-ready AMR graph (the two steps above, composed)."""
    return combine_name_literals(penman_to_alignment_graph(penman_str))


# ── template + meta building ────────────────────────────────────────────────

def make_ud_token_meta(ud_graph: dict) -> dict[str, dict]:
    """The per-token payload the UI shows in the token strip."""
    return {
        tok_id: {
            "form": feats.get("form", ""),
            "lemma": feats.get("lemma", ""),
            "upos": feats.get("upos", ""),
        }
        for tok_id, feats in ud_graph["nodes"].items()
        if tok_id != "0"
    }


def make_templates(
    records: list[AMRRecord],
    ud_graphs: dict[str, dict],
    *,
    keep_excluded_anchors: bool = False,
    include_missing_ud: bool = False,
) -> tuple[dict[str, dict[str, str]], dict[str, dict], list[str]]:
    """Build the anchor template and the UI metadata from a corpus.

    Returns ``(template, meta, warnings)`` where template is
    ``{sent_id: {var: token_id}}`` pre-filled by Levenshtein, and meta is
    ``{sent_id: {"sentence", "ud_tokens", "vars"}}``. Sentences without a UD
    parse are reported in warnings and skipped unless ``include_missing_ud``.
    """
    template: dict[str, dict[str, str]] = {}
    meta: dict[str, dict] = {}
    warnings: list[str] = []

    for record in records:
        ud_graph = ud_graphs.get(record.sent_id)
        if ud_graph is None:
            warnings.append(f"{record.sent_id}: no matching UD parse")
            if not include_missing_ud:
                continue
            ud_graph = {"nodes": {"0": _ROOT_NODE.copy()}, "edges": []}

        labels = amr_vars(record.penman_str)
        try:
            anchors = levenshtein_anchor(alignment_graph(record.penman_str), ud_graph)
        except Exception as exc:
            warnings.append(f"{record.sent_id}: Levenshtein prefill failed: {exc}")
            anchors = {}

        if not keep_excluded_anchors:
            anchors = {
                var: uid for var, uid in anchors.items()
                if not is_excluded(labels.get(var, ""))
            }

        # Keep only real AMR variables in the editable template.
        anchors = {var: uid for var, uid in anchors.items() if var in labels}

        template[record.sent_id] = anchors
        meta[record.sent_id] = {
            "sentence": record.sentence,
            "ud_tokens": make_ud_token_meta(ud_graph),
            "vars": {
                var: {"concept": concept, "excluded": is_excluded(concept)}
                for var, concept in labels.items()
            },
        }

    return template, meta, warnings
