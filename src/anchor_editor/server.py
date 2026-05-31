"""
server.py — Flask application factory. Thin routes; all behaviour lives in the
CorpusStore / SaveManager collaborators.

There is no module-level state and no argument parsing at import time:
``create_app(config)`` builds everything it needs, so the app is constructible
from tests, from a WSGI server, or from another tool that wants to mount the
editor.
"""

from __future__ import annotations

from flask import Flask, jsonify, request

from .config import EditorConfig
from .corpus import CorpusStore
from .saving import SaveManager


def create_app(config: EditorConfig, store: CorpusStore | None = None) -> Flask:
    store = store or CorpusStore(config)
    saver = SaveManager(config.out_dir, config.anchor)

    app = Flask(__name__)
    app.config["EDITOR"] = {"config": config, "store": store, "saver": saver}

    @app.get("/sentence/<path:sent_id>")
    def sentence(sent_id: str):
        payload = store.sentence_payload(sent_id)
        if payload is None:
            return jsonify(error=f"unknown sentence id: {sent_id}"), 404
        return jsonify(payload)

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

    return app
