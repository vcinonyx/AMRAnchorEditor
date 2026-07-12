"""
test_web_api.py — the public surface, including what it refuses.

The endpoints are easy; the refusals are the point. This app runs a Penman
parser and a Graphviz subprocess on input from anyone at all, so the tests that
matter are the ones showing that an oversized upload, an enormous graph or a
malformed request produces a bounded, explained failure rather than a worker
that never comes back.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from anchor_editor.web import Limits, create_web_app

FIXTURE = Path(__file__).parent / "fixtures" / "tiny"


def make_client(**limit_overrides):
    limits = Limits(**{**Limits().__dict__, **limit_overrides})
    app = create_web_app(limits)
    app.testing = True
    return app.test_client()


@pytest.fixture()
def client():
    return make_client()


def upload(client, amr=None, conllu=None, anchors=None):
    data = {
        "amr": (io.BytesIO((amr or (FIXTURE / "tiny.amr.txt").read_text()).encode()),
                "tiny.amr.txt"),
        "conllu": (io.BytesIO((conllu or (FIXTURE / "tiny.conllu").read_text()).encode()),
                   "tiny.conllu"),
    }
    if anchors is not None:
        data["anchors"] = (io.BytesIO(json.dumps(anchors).encode()), "a.json")
    return client.post("/api/corpus", data=data, content_type="multipart/form-data")


# ── the happy path ──────────────────────────────────────────────────────

def test_config_and_health(client):
    assert client.get("/healthz").get_json()["ok"] is True
    config = client.get("/api/config").get_json()
    assert config["prefill_sources"] == ["levenshtein"]
    assert config["limits"]["max_sentences"] > 0


def test_page_is_served_without_inline_script(client):
    """The CSP below is only meaningful if the page needs no inline script."""
    res = client.get("/")
    html = res.get_data(as_text=True)
    assert res.status_code == 200
    assert 'data-mode="local"' in html
    assert "<script>" not in html
    assert "script-src 'self'" in res.headers["Content-Security-Policy"]
    assert res.headers["X-Content-Type-Options"] == "nosniff"


def test_corpus_roundtrip(client):
    body = upload(client).get_json()
    assert body["counts"]["sentences"] == 2
    ids = [s["sent_id"] for s in body["sentences"]]
    assert ids == ["tiny-001", "tiny-002"]
    assert "anchors" not in body


def test_corpus_with_an_anchor_dict(client):
    body = upload(client, anchors={"tiny-001": {"d": [2, 3]}, "nope": {"x": "1"}}).get_json()
    assert body["anchors"] == {"tiny-001": {"d": "2"}}
    assert any("span" in d for d in body["diagnostics"])
    assert any("not in this corpus" in d for d in body["diagnostics"])


def test_graphs_are_clickable_and_cacheable(client):
    sentence = upload(client).get_json()["sentences"][0]
    payload = {"penman": sentence["penman"], "ud_graph": sentence["ud_graph"]}
    res = client.post("/api/graphs", json=payload)
    body = res.get_json()
    assert 'data-amr-var="d"' in body["amr_svg"]
    assert 'data-ud-id="2"' in body["ud_svg"]
    assert 'data-ud-id="0"' not in body["ud_svg"]     # root sentinel stays inert
    etag = res.headers["ETag"]
    assert client.post("/api/graphs", json=payload,
                       headers={"If-None-Match": etag}).status_code == 304


def test_prefill(client):
    sentence = upload(client).get_json()["sentences"][0]
    body = client.post("/api/prefill", json={
        "penman": sentence["penman"], "ud_graph": sentence["ud_graph"],
        "ud_tokens": sentence["ud_tokens"], "anchors": {},
    }).get_json()
    assert body["proposals"]["d"]["token_id"] == "2"

    # already anchored -> nothing proposed, unless conflicts are asked for
    quiet = client.post("/api/prefill", json={
        "penman": sentence["penman"], "ud_graph": sentence["ud_graph"],
        "ud_tokens": sentence["ud_tokens"], "anchors": {"d": "2", "r": "3"},
    }).get_json()
    assert quiet["proposals"] == {}
    conflicting = client.post("/api/prefill", json={
        "penman": sentence["penman"], "ud_graph": sentence["ud_graph"],
        "ud_tokens": sentence["ud_tokens"], "anchors": {"d": "1"}, "all": 1,
    }).get_json()
    assert conflicting["proposals"]["d"]["conflict"] is True


def test_demo_corpus_is_served_if_installed(client):
    listed = client.get("/api/config").get_json()["demos"]
    for demo in listed:
        body = client.get(f"/api/demo/{demo['key']}").get_json()
        assert len(body["sentences"]) == demo["sentences"]
        assert body["format"] == "anchor-editor-corpus"
    assert client.get("/api/demo/nope").status_code == 404


# ── refusals ────────────────────────────────────────────────────────────

def test_upload_over_the_size_cap_is_rejected_with_a_message():
    client = make_client(max_content_length=2048)
    res = upload(client, amr="# ::id x\n# ::snt y\n(a / a)\n" + "#" * 4096)
    assert res.status_code == 413
    assert "limit" in res.get_json()["error"]


def test_corpus_over_the_sentence_cap(client):
    client = make_client(max_sentences=1)
    res = upload(client)
    assert res.status_code == 400
    assert "limit here is 1" in res.get_json()["error"]


def test_missing_files(client):
    assert client.post("/api/corpus", data={}).status_code == 400


def test_enormous_graph_is_not_drawn(client):
    """A pathological graph must cost a placeholder, not a pinned worker."""
    huge = "(a / and " + " ".join(f":op{i} (x{i} / thing{i})" for i in range(1, 400)) + ")"
    body = client.post("/api/graphs", json={"penman": huge, "ud_graph": {}}).get_json()
    assert "over the 300-node display limit" in body["amr_svg"]


def test_bad_requests(client):
    assert client.post("/api/graphs", json={}).status_code == 400
    assert client.post("/api/prefill", json={"source": "nope"}).status_code == 400


def test_rate_limit_is_enforced_per_client():
    client = make_client(rate_per_minute=3)
    codes = [client.get("/api/config").status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200]
    assert codes[3:] == [429, 429]
    # the page itself is never rate limited, only the API
    assert client.get("/").status_code == 200
