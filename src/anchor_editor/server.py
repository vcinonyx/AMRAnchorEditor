"""
server.py — Flask application factory. Thin routes; all behaviour lives in the
CorpusStore / Prefiller / SvgCache / SaveManager collaborators.

There is no module-level state and no argument parsing at import time:
``create_app(config)`` builds everything it needs, so the app is constructible
from tests, from a WSGI server, or from another tool that wants to mount the
editor. See docs/api.md for the endpoint reference.
"""

from __future__ import annotations

from flask import Flask, jsonify, render_template, request, send_file

from . import core
from .aligners import build_prefillers
from .config import EditorConfig
from .corpus import CorpusStore
from .render import SvgCache
from .saving import SaveManager


def create_app(config: EditorConfig, store: CorpusStore | None = None) -> Flask:
    store = store or CorpusStore(config)
    prefillers = build_prefillers()
    svg_cache = SvgCache()
    saver = SaveManager(config.out_dir, config.anchor)

    app = Flask(__name__)
    app.config["EDITOR"] = {"config": config, "store": store, "saver": saver}

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            sent_ids=store.sent_ids,
            dataset=config.label,
            prefill_sources=sorted(prefillers.keys()),
            loaded_anchor=config.anchor.name,
            save_target=saver.session_file.name,
        )

    @app.get("/sentence/<path:sent_id>")
    def sentence(sent_id: str):
        payload = store.sentence_payload(sent_id)
        if payload is None:
            return jsonify(error=f"unknown sentence id: {sent_id}"), 404
        return jsonify(payload)

    @app.get("/graphs/<path:sent_id>")
    def graphs(sent_id: str):
        if sent_id not in store.meta:
            return jsonify(error=f"unknown sentence id: {sent_id}"), 404
        return jsonify(svg_cache.graphs(
            sent_id, store.amr.get(sent_id, ""), store.ud.get(sent_id)))

    @app.post("/save")
    def save():
        patch = request.get_json(force=True)
        store.apply_patch(patch)
        saved_to = saver.save(store.snapshot())
        return jsonify(ok=True, saved_to=str(saved_to),
                       latest=str(saver.latest_file))

    @app.get("/export")
    def export():
        return jsonify(store.snapshot())

    @app.post("/prefill/<path:sent_id>")
    def prefill(sent_id: str):
        source = request.args.get("source", "levenshtein")
        include_all = request.args.get("all") == "1"
        provider = prefillers.get(source)
        if provider is None:
            known = ", ".join(sorted(prefillers))
            return jsonify(error=f"unknown prefill source {source!r} "
                                 f"(available: {known})"), 400
        if sent_id not in store.meta:
            return jsonify(error=f"unknown sentence id: {sent_id}"), 404
        penman_str = store.amr.get(sent_id, "")
        proposals = provider.propose(penman_str, store.ud.get(sent_id) or {})
        payload = store.sentence_payload(sent_id) or {}
        anchors = {v: i["anchor"] for v, i in payload.get("vars", {}).items()
                   if i.get("anchor")}
        return jsonify(source=source,
                       proposals=core.shape_proposals(
                           proposals, penman_str, payload.get("ud_tokens", {}),
                           anchors, include_all))

    @app.get("/status")
    def status():
        body = store.status()
        body["files"] = {
            "amr": str(config.amr),
            "ud": str(config.ud),
            "meta": str(config.meta),
            "anchor_loaded": str(config.anchor),
            "save_session": str(saver.session_file),
            "save_latest": str(saver.latest_file),
        }
        body["warnings"] = store.warnings
        return jsonify(body)

    @app.get("/download/<kind>")
    def download(kind: str):
        if kind == "anchors":
            saver.save(store.snapshot())   # flush current state first
            path = saver.latest_file
        elif kind == "meta":
            path = config.meta
        elif kind == "conllu":
            path = config.ud
        else:
            return jsonify(error=f"unknown download kind {kind!r} "
                                 "(anchors|meta|conllu)"), 400
        return send_file(path, as_attachment=True, download_name=path.name)

    return app
