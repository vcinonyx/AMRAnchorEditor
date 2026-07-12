"""
app.py — the stateless web application.

The contract this module keeps: **nothing about a visitor is stored here.**
No files are written, no session is kept, no corpus outlives the request that
carried it. A visitor's corpus lives in their browser; the server converts
uploads, draws graphs and proposes anchors, and forgets.

That is visible in the imports. `saving`, `config` and `generate` — the whole
filesystem half of the tool — are not imported, directly or transitively, and
`tests/test_stateless.py` asserts it. Nothing here can write to disk because
nothing here knows how.

What the server does keep is a cache of rendered SVGs keyed by a hash of their
input. Rendering is a pure function, so one visitor's cache entry is a correct
answer for the next visitor asking about the same graph — which is exactly
what makes the shared demo corpus free after its first viewer.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory

from .. import __version__, core, render
from ..aligners import build_prefillers
from ..ingest import IngestError, build_records, normalize_anchor_dict
from .limits import Limits, RateLimiter

_PACKAGE = Path(__file__).resolve().parent.parent
STATIC_DIR = _PACKAGE / "static"
TEMPLATE_DIR = _PACKAGE / "templates"
DEMO_DIR = Path(__file__).resolve().parent / "demo"

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; "
       "img-src 'self' data:; object-src 'none'; base-uri 'none'; "
       "frame-ancestors 'none'")


class SvgCache:
    """Bounded LRU of rendered graphs, keyed by a hash of the input."""

    def __init__(self, capacity: int):
        self.capacity = capacity
        self._lock = threading.Lock()
        self._items: OrderedDict[str, dict] = OrderedDict()

    def get_or_render(self, key: str, render_fn) -> dict:
        with self._lock:
            hit = self._items.get(key)
            if hit is not None:
                self._items.move_to_end(key)
                return hit
        value = render_fn()                     # outside the lock: dot is slow
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self.capacity:
                self._items.popitem(last=False)
        return value


def _hash(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()


def demo_index() -> list[dict]:
    """The demo corpora shipped with the package (may be empty)."""
    out = []
    for path in sorted(DEMO_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        out.append({"key": path.stem,
                    "name": data.get("name", path.stem),
                    "description": data.get("description", ""),
                    "sentences": len(data.get("sentences", []))})
    return out


def create_web_app(limits: Limits | None = None) -> Flask:
    limits = limits or Limits()
    prefillers = build_prefillers()
    svg_cache = SvgCache(limits.svg_cache_entries)
    limiter = RateLimiter(limits.rate_per_minute)

    # The page is rendered from a template only to share the editor markup
    # with the CLI page ({% include "_editor.html" %}); it carries no data
    # about anyone, and no inline script, so a strict CSP holds.
    app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static",
                template_folder=str(TEMPLATE_DIR))
    app.config["MAX_CONTENT_LENGTH"] = limits.max_content_length
    app.config["LIMITS"] = limits

    @app.before_request
    def _rate_limit():
        if request.path.startswith("/api/") and not limiter.allow(
                request.headers.get("X-Forwarded-For", request.remote_addr or "-")
                .split(",")[0].strip()):
            return jsonify(error="Too many requests; slow down a little."), 429
        return None

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("Content-Security-Policy", CSP)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        return resp

    @app.errorhandler(413)
    def _too_large(_exc):
        mb = limits.max_content_length // (1024 * 1024)
        return jsonify(error=f"That upload is larger than the {mb} MB limit. "
                             f"Split the corpus, or run the editor locally where "
                             f"there is no limit."), 413

    # ── the page ────────────────────────────────────────────────────────

    @app.get("/")
    def index():
        return render_template("app.html")

    @app.get("/healthz")
    def healthz():
        return jsonify(ok=True, version=__version__)

    @app.get("/api/config")
    def config():
        return jsonify(
            version=__version__,
            prefill_sources=sorted(prefillers),
            demos=demo_index(),
            limits={"max_sentences": limits.max_sentences,
                    "max_upload_bytes": limits.max_content_length,
                    "max_nodes": limits.max_nodes},
        )

    # ── the three compute endpoints ─────────────────────────────────────

    @app.post("/api/corpus")
    def corpus():
        """Convert an uploaded AMR + CoNLL-U pair into per-sentence records."""
        amr = _read_upload("amr")
        conllu = _read_upload("conllu")
        if amr is None or conllu is None:
            return jsonify(error="Both an AMR file and a CoNLL-U file are "
                                 "required."), 400
        try:
            result = build_records(amr, conllu, max_sentences=limits.max_sentences)
        except IngestError as exc:
            return jsonify(error=str(exc)), 400

        body = result.as_dict()
        raw = request.files.get("anchors")
        if raw is not None:
            try:
                loaded = json.loads(raw.read().decode("utf-8"))
                anchors, problems = normalize_anchor_dict(
                    loaded, {r.sent_id for r in result.records})
            except (UnicodeDecodeError, json.JSONDecodeError):
                return jsonify(error="The anchor dict is not valid UTF-8 JSON."), 400
            except IngestError as exc:
                return jsonify(error=str(exc)), 400
            body["anchors"] = anchors
            body["diagnostics"] = body["diagnostics"] + problems
        return jsonify(body)

    @app.post("/api/graphs")
    def graphs():
        payload = request.get_json(silent=True) or {}
        penman_str = payload.get("penman") or ""
        ud_graph = payload.get("ud_graph") or {}
        if not penman_str:
            return jsonify(error="penman is required"), 400
        key = _hash(penman_str, json.dumps(ud_graph, sort_keys=True))
        if request.headers.get("If-None-Match") == key:
            return "", 304
        body = svg_cache.get_or_render(key, lambda: {
            "amr_svg": render.amr_svg(penman_str, max_nodes=limits.max_nodes,
                                      timeout=limits.dot_timeout_s),
            "ud_svg": (render.ud_svg(ud_graph, max_nodes=limits.max_nodes,
                                     timeout=limits.dot_timeout_s) if ud_graph
                       else '<p class="graph-err">No UD parse for this sentence.</p>'),
        })
        resp = jsonify(body)
        resp.headers["ETag"] = key
        return resp

    @app.post("/api/prefill")
    def prefill():
        payload = request.get_json(silent=True) or {}
        source = payload.get("source", "levenshtein")
        provider = prefillers.get(source)
        if provider is None:
            return jsonify(error=f"unknown prefill source {source!r} "
                                 f"(available: {', '.join(sorted(prefillers))})"), 400
        penman_str = payload.get("penman") or ""
        ud_graph = payload.get("ud_graph") or {}
        anchors = {k: str(v) for k, v in (payload.get("anchors") or {}).items() if v}
        proposals = provider.propose(penman_str, ud_graph)
        return jsonify(source=source, proposals=core.shape_proposals(
            proposals, penman_str, payload.get("ud_tokens") or {}, anchors,
            bool(payload.get("all"))))

    @app.get("/api/demo/<key>")
    def demo(key: str):
        path = DEMO_DIR / f"{key}.json"
        if not path.is_file() or path.parent != DEMO_DIR:
            return jsonify(error=f"unknown demo corpus {key!r}"), 404
        resp = send_from_directory(DEMO_DIR, path.name)
        resp.headers["Cache-Control"] = "public, max-age=86400"
        return resp

    return app


def _read_upload(field: str) -> str | None:
    """A form field that may arrive as a file or as pasted text."""
    file = request.files.get(field)
    if file is not None:
        try:
            return file.read().decode("utf-8")
        except UnicodeDecodeError:
            return None
    return request.form.get(field)
