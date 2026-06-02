"""
test_smoke.py — end-to-end test of the JSON API on the two-sentence fixture.

Covers the guarantees the tool makes to an annotator: the generation pass fills
in what is missing, /save is a merge-patch, and a session writes NEW files
rather than the dict it loaded.

Run:  pytest
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from anchor_editor import CorpusStore, create_app, prepare_data_dir, resolve_config

FIXTURE = Path(__file__).parent / "fixtures" / "tiny"


@pytest.fixture()
def workdir(tmp_path):
    """Fresh copy of the fixture folder so generation never dirties the repo."""
    dst = tmp_path / "tiny"
    shutil.copytree(FIXTURE, dst)
    return dst


@pytest.fixture()
def client(workdir):
    config = prepare_data_dir(resolve_config(workdir))
    app = create_app(config, CorpusStore(config))
    app.testing = True
    return app.test_client()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_generation_pass(workdir):
    config = prepare_data_dir(resolve_config(workdir))
    assert (workdir / "anchor_dict_meta.json").exists()
    assert (workdir / "anchor_dict_template.json").exists()
    assert config.ud == workdir / "tiny.conllu"       # existing conllu reused
    meta = json.loads((workdir / "anchor_dict_meta.json").read_text())
    assert set(meta) == {"tiny-001", "tiny-002"}
    assert meta["tiny-001"]["ud_tokens"]["2"]["form"] == "dog"


def test_status_and_sentence(client):
    status = client.get("/status").get_json()
    assert status["totals"]["total_vars"] > 0
    assert set(status["sentences"]) == {"tiny-001", "tiny-002"}

    body = client.get("/sentence/tiny-001").get_json()
    assert body["sentence"] == "The dog runs."
    assert body["vars"]["d"]["concept"] == "dog"
    assert body["vars"]["d"]["anchor"] is None
    # name node is excluded from anchoring
    s2 = client.get("/sentence/tiny-002").get_json()
    assert s2["vars"]["n"]["excluded"] is True

    assert client.get("/sentence/nope").status_code == 404


def test_save_creates_new_files_only(client, workdir):
    template = workdir / "anchor_dict_template.json"
    before = _sha(template)

    res = client.post("/save", json={"tiny-001": {"d": "2", "r": "3"}}).get_json()
    assert res["ok"] is True
    saved = Path(res["saved_to"])
    latest = Path(res["latest"])
    assert saved.exists() and latest.exists()
    assert ".fixed." in saved.name and latest.name.endswith(".fixed.latest.json")
    assert _sha(template) == before, "loaded dict must never be written"

    data = json.loads(latest.read_text())
    assert data["tiny-001"] == {"d": "2", "r": "3"}

    # null clears
    client.post("/save", json={"tiny-001": {"d": None}})
    data = json.loads(latest.read_text())
    assert data["tiny-001"] == {"r": "3"}
    assert _sha(template) == before


def test_export(client):
    client.post("/save", json={"tiny-002": {"p": "1"}})
    exported = client.get("/export").get_json()
    assert exported["tiny-002"]["p"] == "1"
