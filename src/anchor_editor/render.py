"""
render.py — AMR and UD graphs as clickable SVG.

Both graphs are drawn with Graphviz (the ``dot`` binary must be on PATH). The
load-bearing trick is :func:`annotate_svg_nodes`: Graphviz writes every node's
name into a ``<title>`` element, so injecting that name back onto the enclosing
``<g>`` as ``data-amr-var`` / ``data-ud-id`` makes a static SVG clickable from
plain JS, with no graph-layout knowledge on the client. ``static/js/graph.js``
binds the click handlers off those two attributes and nothing else.

Node names are therefore an API, not a detail:

    AMR   the Penman variable (``d``, ``r``), so it matches the keys in the
          anchor dict. Constants get a synthetic ``{src}_{role}_{value}`` name
          that deliberately matches no variable, leaving them inert.
    UD    the CoNLL-U token id (``"3"``). The root sentinel ``"0"`` is not
          drawn — clicking it would anchor a variable to a non-token.

Rendering is pure with respect to the corpus, so results are memoised per
sentence in :class:`SvgCache`; Graphviz is by far the slowest request path.
Any failure degrades to a placeholder paragraph, never a 500.
"""

from __future__ import annotations

import re

import penman

_AMR_NODE_STYLE = dict(shape="ellipse", style="filled", fillcolor="#eef2ff",
                       color="#6366f1", fontname="Helvetica", fontsize="12")
_AMR_CONST_STYLE = dict(shape="box", style="filled", fillcolor="#f8fafc",
                        color="#94a3b8", fontname="Helvetica", fontsize="11")
_UD_NODE_STYLE = dict(shape="box", style="rounded,filled", fillcolor="#f0fdf4",
                      color="#16a34a", fontname="Helvetica", fontsize="11")


def strip_svg(svg: str) -> str:
    """Drop the XML prolog and DOCTYPE so the SVG can be inlined into HTML."""
    svg = re.sub(r'<\?xml[^>]*\?>', '', svg)
    svg = re.sub(r'<!DOCTYPE[^>]*>', '', svg)
    return svg.strip()


def annotate_svg_nodes(svg: str, attr: str) -> str:
    """Inject ``data-{attr}="{title}"`` onto every Graphviz ``<g class="node">``.

    Skips edge groups, whose ``<title>`` contains ``->``.
    """
    def annotate(m: re.Match) -> str:
        block = m.group(0)
        title_m = re.search(r'<title>([^<]+)</title>', block)
        if not title_m:
            return block
        value = title_m.group(1).strip()
        if '->' in value:
            return block
        return re.sub(r'<g\b', f'<g {attr}="{value}"', block, count=1)
    return re.sub(r'<g[^>]*class="node"[^>]*>.*?</g>', annotate, svg, flags=re.DOTALL)


def _digraph(**attrs):
    from graphviz import Digraph  # lazy: keeps import cost off the hot path
    dot = Digraph()
    dot.attr(**attrs)
    return dot


def amr_dot(penman_str: str):
    """Build the Graphviz object for one AMR, node names = Penman variables."""
    graph = penman.decode(penman_str)
    dot = _digraph(rankdir="TB", ranksep="0.55", nodesep="1.0")

    concepts = {t[0]: t[2] for t in graph.triples if t[1] == ":instance"}
    for var, concept in concepts.items():
        dot.node(var, concept, **_AMR_NODE_STYLE)

    for edge in graph.edges():
        dot.edge(edge.source, edge.target, edge.role[1:],
                 fontname="Helvetica", fontsize="10", color="#475569")

    # Constants (:quant 3, :op1 "Mary", :polarity -) are drawn but not
    # anchorable: their synthetic names never collide with a real variable.
    for attr in graph.attributes():
        value = str(attr.target)
        bare = value.replace('"', "")
        name = f"{attr.source}_{attr.role[1:]}_{bare}"
        dot.node(name, value, **_AMR_CONST_STYLE)
        dot.edge(attr.source, name, attr.role[1:],
                 fontname="Helvetica", fontsize="10", color="#94a3b8")

    return dot


def amr_svg(penman_str: str) -> str:
    """Clickable AMR SVG; a placeholder paragraph if it cannot be drawn."""
    try:
        return annotate_svg_nodes(strip_svg(amr_dot(penman_str).pipe(format="svg")
                                            .decode("utf-8")), "data-amr-var")
    except Exception as exc:
        return f'<p class="graph-err">AMR graph unavailable: {exc}</p>'


def ud_dot(ud_graph: dict):
    """Build the Graphviz object for one UD tree, node names = token ids."""
    dot = _digraph(rankdir="TB", ranksep="0.4", nodesep="0.3", ordering="out")

    for tid, feats in ud_graph["nodes"].items():
        if tid == "0":
            continue  # root sentinel: not a token, must not be clickable
        label = f"{feats.get('form', '')}\\n{tid} · {feats.get('upos', '')}"
        dot.node(tid, label, **_UD_NODE_STYLE)

    for edge in ud_graph["edges"]:
        if edge["src"] == "0":
            continue  # the root's incoming edge has no source node to draw
        dot.edge(edge["src"], edge["tar"], str(edge["label"]),
                 fontname="Helvetica", fontsize="9", color="#475569")

    return dot


def ud_svg(ud_graph: dict) -> str:
    """Clickable UD dependency-tree SVG."""
    try:
        return annotate_svg_nodes(strip_svg(ud_dot(ud_graph).pipe(format="svg")
                                            .decode("utf-8")), "data-ud-id")
    except Exception as exc:
        return f'<p class="graph-err">UD graph unavailable: {exc}</p>'


class SvgCache:
    """Per-sentence memo for the ``/graphs`` endpoint (the corpus is immutable)."""

    def __init__(self) -> None:
        self._cache: dict[str, dict] = {}

    def graphs(self, sid: str, penman_str: str, ud_graph: dict | None) -> dict:
        hit = self._cache.get(sid)
        if hit is None:
            hit = {
                "amr_svg": amr_svg(penman_str),
                "ud_svg": (ud_svg(ud_graph) if ud_graph
                           else '<p class="graph-err">No UD parse for this sentence.</p>'),
            }
            self._cache[sid] = hit
        return hit
