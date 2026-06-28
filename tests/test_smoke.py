"""
test_smoke.py — end-to-end test of the editor on the two-sentence fixture.

Covers the guarantees the tool makes to an annotator:
  - discovery + generation: meta and template are created, an existing
    CoNLL-U is reused (so Stanza is never needed to run the suite);
  - /status, /sentence, /export response shapes;
  - /prefill proposes only unanchored, non-excluded variables;
  - /save is a merge-patch that writes NEW .fixed files and never touches the
    loaded dict, and null clears an anchor;
  - --out-dir keeps the corpus folder untouched;
  - /download serves attachments.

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


def _client(config):
    app = create_app(config, CorpusStore(config))
    app.testing = True
    return app.test_client()


@pytest.fixture()
def client(workdir):
    return _client(prepare_data_dir(resolve_config(workdir)))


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


def test_generation_into_out_dir(workdir, tmp_path):
    """--out-dir keeps derived files (and saves) out of the corpus folder."""
    out = tmp_path / "session"
    config = prepare_data_dir(resolve_config(workdir, out_dir=out))
    assert config.meta == out / "anchor_dict_meta.json"
    assert config.anchor == out / "anchor_dict_template.json"
    assert not (workdir / "anchor_dict_meta.json").exists()

    client = _client(config)
    res = client.post("/save", json={"tiny-001": {"d": "2"}}).get_json()
    assert Path(res["latest"]).parent == out
    assert list(workdir.glob("*.fixed.*")) == []

    # A second run against the same out-dir resumes from what was saved.
    resumed = prepare_data_dir(resolve_config(workdir, out_dir=out))
    assert resumed.anchor.name == "anchor_dict_template.fixed.latest.json"
    assert CorpusStore(resumed).anchors["tiny-001"] == {"d": "2"}


def test_no_generate_refuses(workdir):
    from anchor_editor.config import resolve_config as rc
    (workdir / "tiny.conllu").unlink()
    with pytest.raises(FileNotFoundError):
        prepare_data_dir(rc(workdir, no_generate=True))


def test_ambiguous_anchor_dict_refuses(workdir):
    from anchor_editor.config import ConfigError
    for name in ("anchor_dict_a.json", "anchor_dict_b.json"):
        (workdir / name).write_text("{}")
    with pytest.raises(ConfigError, match="refusing to guess"):
        resolve_config(workdir)
    # naming one explicitly resolves it
    config = resolve_config(workdir, anchor=workdir / "anchor_dict_a.json")
    assert config.anchor.name == "anchor_dict_a.json"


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


def test_prefill_levenshtein(client):
    body = client.post("/prefill/tiny-001?source=levenshtein").get_json()
    assert body["source"] == "levenshtein"
    props = body["proposals"]
    assert props["d"]["token_id"] == "2"
    assert props["d"]["form"] == "dog"
    assert props["r"]["token_id"] == "3"
    assert client.post("/prefill/tiny-001?source=bogus").status_code == 400
    assert client.post("/prefill/nope").status_code == 404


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

    # prefill now proposes nothing for anchored vars
    props = client.post("/prefill/tiny-001?source=levenshtein").get_json()["proposals"]
    assert "d" not in props and "r" not in props
    # ...unless conflicts are explicitly requested
    conflicts = client.post(
        "/prefill/tiny-001?source=levenshtein&all=1").get_json()["proposals"]
    assert conflicts == {}          # the matcher agrees with what was saved

    # null clears
    client.post("/save", json={"tiny-001": {"d": None}})
    data = json.loads(latest.read_text())
    assert data["tiny-001"] == {"r": "3"}
    assert _sha(template) == before


def test_export_and_download(client):
    client.post("/save", json={"tiny-002": {"p": "1"}})
    exported = client.get("/export").get_json()
    assert exported["tiny-002"]["p"] == "1"

    for kind in ("anchors", "meta", "conllu"):
        res = client.get(f"/download/{kind}")
        assert res.status_code == 200
        assert "attachment" in res.headers.get("Content-Disposition", "")
    assert client.get("/download/bogus").status_code == 400


def test_graphs_are_clickable(client):
    """The SVGs must carry the data attributes the UI binds its clicks to."""
    body = client.get("/graphs/tiny-001").get_json()
    assert 'data-amr-var="d"' in body["amr_svg"]
    assert 'data-ud-id="2"' in body["ud_svg"]
    assert 'data-ud-id="0"' not in body["ud_svg"], "root sentinel must not be clickable"


def test_index_renders(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "Anchor Editor" in html
    assert "tiny-001" in html


def test_cli_parser():
    from anchor_editor.cli import build_parser
    args = build_parser().parse_args(["corpora/x", "--port", "9000"])
    assert args.data_dir == "corpora/x" and args.port == 9000
