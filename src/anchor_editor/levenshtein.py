"""
levenshtein.py — string-similarity anchoring of AMR variables to UD tokens.

This is the default pre-fill provider (see ``aligners.py``). It takes the two
graph dicts produced by :mod:`anchor_editor.amr_io` and returns a
``{amr_var: ud_token_id}`` mapping.

Named-entity handling: a node that owns a ``:name`` chain

    person -[name]-> name -[]-> "John Smith"

is matched against the combined literal ``"John Smith"``, so it anchors to the
correct UD surface token rather than failing on the generic concept ``person``.

Public API
----------
    from anchor_editor.levenshtein import levenshtein_anchor

    anchors = levenshtein_anchor(amr_graph, ud_graph)   # {var: token_id}
"""

from __future__ import annotations

import re

from Levenshtein import ratio as _lev_ratio

THRESHOLD = 0.7

_SKIP_CONCEPTS = frozenset({
    "name", "and", "or", "multi-sentence", "amr-unknown", "truth-value",
})


def _match_score(amr_str: str, ud_lemma: str) -> float:
    """
    Normalized Levenshtein similarity, case-insensitive.
    Uses Levenshtein.ratio: (len_a + len_b - edit_distance) / (len_a + len_b).
    Exact match short-circuits to 1.0.
    """
    a, b = amr_str.lower(), ud_lemma.lower()
    return 1.0 if a == b else _lev_ratio(a, b)


def levenshtein_anchor(amr_graph_grew: dict, ud_graph_grew: dict) -> dict[str, str]:
    """
    Compute ``{amr_var: ud_node_id}`` anchoring via Levenshtein similarity.

    Name nodes (concept="name") and their combined literal children are skipped.
    Parent nodes of name chains (e.g. person -[name]-> name -[]-> "Jones") are
    matched against the combined literal so they anchor to the right UD token
    rather than trying to match the generic concept "person".

    All (amr_var, ud_node_id) pairs that score >= THRESHOLD (0.7) are collected
    first, then assigned greedily highest-score-first so that no UD token is
    stolen by a weaker match before a stronger one is processed.

    Parameters
    ----------
    amr_graph_grew : dict
        AMR graph as built by ``amr_io.combine_name_literals(
        amr_io.penman_to_alignment_graph(penman_str))``.
        Expected keys: "nodes" ({var: feats}), "edges" ([{src, label, tar}]).
    ud_graph_grew : dict
        UD graph as built by ``amr_io.load_conllu``.
        Expected keys: "nodes" ({id_str: feats with "lemma"}).

    Returns
    -------
    dict[str, str]
        {amr_var: ud_node_id}
    """

    amr_nodes: dict = amr_graph_grew["nodes"]
    amr_edges: list = amr_graph_grew["edges"]
    ud_nodes:  dict = ud_graph_grew["nodes"]

    # Structural name intermediate nodes (concept == "name")
    name_vars: set[str] = {
        var for var, feats in amr_nodes.items()
        if feats.get("concept") == "name"
    }

    # Combined literal nodes: unlabeled ({}) children of name nodes,
    # produced by combine_name_literals  e.g.  name -[]-> "John Smith"
    literal_vars: set[str] = {
        e["tar"]
        for e in amr_edges
        if e["src"] in name_vars and e["label"] == {}
    }

    # name_var → combined literal string (the concept of its unlabeled child)
    name_to_literal: dict[str, str] = {
        e["src"]: amr_nodes[e["tar"]].get("concept", "")
        for e in amr_edges
        if e["src"] in name_vars and e["label"] == {} and e["tar"] in amr_nodes
    }

    # parent_var → combined literal (via :name edge to a name_var)
    # e.g.  person -[name]-> n,  n -[]-> "Jones"  =>  person -> "Jones"
    parent_to_literal: dict[str, str] = {}
    for e in amr_edges:
        if e["label"] == "name" and e["tar"] in name_to_literal:
            parent_to_literal[e["src"]] = name_to_literal[e["tar"]]

    # Wiki literal nodes (targets of "wiki" edges) are structural — skip them
    wiki_vars: set[str] = {
        e["tar"] for e in amr_edges if e["label"] == "wiki"
    }

    skip_vars: set[str] = name_vars | literal_vars | wiki_vars
    candidates: list[tuple[float, str, str]] = []

    for var, feats in amr_nodes.items():
        if var in skip_vars:
            continue

        concept = feats.get("concept", "")
        if concept in _SKIP_CONCEPTS:
            continue

        # Build match strings with per-string thresholds:
        #   pred/concept  — fuzzy, threshold THRESHOLD (0.7)
        #   name literal  — exact only (threshold 1.0) to avoid false positives
        #                   like "Sweden" fuzzy-matching "Swede" for country
        # Each entry: (match_string, required_threshold)
        match_specs: list[tuple[str, float]] = []

        if "pred" in feats:
            match_specs.append((re.sub(r"-\d+$", "", feats["pred"]), THRESHOLD))
        elif concept and not concept.startswith('"'):
            match_specs.append((concept, THRESHOLD))

        if var in parent_to_literal and parent_to_literal[var]:
            # For multi-word names ("John Smith") try each word individually
            # so individual tokens can match exactly.
            for part in parent_to_literal[var].split():
                match_specs.append((part, 1.0))

        if not match_specs:
            continue

        # Score against every UD token; track which UD ids already have a
        # candidate for this var so the same (var, uid) isn't added twice.
        scored_for_var: set[str] = set()
        for match_str, min_score in match_specs:
            for uid, ud_feats in ud_nodes.items():
                if uid in scored_for_var or "lemma" not in ud_feats:
                    continue
                score = _match_score(match_str, ud_feats["lemma"])
                if score >= min_score:
                    candidates.append((score, var, uid))
                    scored_for_var.add(uid)

    candidates.sort(key=lambda x: -x[0])

    anchor_dict: dict[str, str] = {}
    used_ud: set[str] = set()

    for score, var, uid in candidates:
        if var not in anchor_dict and uid not in used_ud:
            anchor_dict[var] = uid
            used_ud.add(uid)

    return anchor_dict
