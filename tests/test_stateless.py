"""
test_stateless.py — the deployed app holds nothing and writes nothing.

This is the architecture as an assertion. The web app is public and anonymous;
its safety story is not "the filesystem code is careful" but "the filesystem
code is not there". Two ways to check that:

  * by import graph — `saving`, `config` and `generate` must be unreachable
    from `anchor_editor.web`, including through the package root, which is why
    ``anchor_editor/__init__`` resolves its exports lazily;
  * by observation — exercise every endpoint and show that not one file
    anywhere under the package or the working directory changed.

If either fails, the deployment is no longer the thing this was designed to be.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from anchor_editor.web import create_web_app

FIXTURE = Path(__file__).parent / "fixtures" / "tiny"
PACKAGE = Path(__file__).resolve().parents[1] / "src" / "anchor_editor"

FORBIDDEN = ["anchor_editor.saving", "anchor_editor.config",
             "anchor_editor.generate", "anchor_editor.corpus",
             "anchor_editor.server", "anchor_editor.cli"]


def test_filesystem_modules_are_not_importable_from_the_web_app():
    """A pristine interpreter, so nothing else in the suite can mask this."""
    probe = (
        "import sys;"
        "import anchor_editor.web;"
        "anchor_editor.web.create_web_app();"
        f"print(json.dumps([m for m in {FORBIDDEN!r} if m in sys.modules]))"
    )
    done = subprocess.run(
        [sys.executable, "-c", "import json;" + probe],
        capture_output=True, text=True, check=True,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert json.loads(done.stdout) == [], (
        "the web app pulled the filesystem half of the tool into its import "
        "graph; it is meant to be unable to touch the disk"
    )


def _snapshot(*roots: Path) -> dict[str, str]:
    out = {}
    for root in roots:
        for path in root.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                out[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


@pytest.fixture()
def client():
    app = create_web_app()
    app.testing = True
    return app.test_client()


def test_no_endpoint_writes_anything(client, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    before = _snapshot(PACKAGE, tmp_path)

    amr = (FIXTURE / "tiny.amr.txt").read_bytes()
    conllu = (FIXTURE / "tiny.conllu").read_bytes()
    body = client.post("/api/corpus", data={
        "amr": (__import__("io").BytesIO(amr), "tiny.amr.txt"),
        "conllu": (__import__("io").BytesIO(conllu), "tiny.conllu"),
    }, content_type="multipart/form-data").get_json()

    sentence = body["sentences"][0]
    client.get("/")
    client.get("/api/config")
    client.get("/healthz")
    client.post("/api/graphs", json={"penman": sentence["penman"],
                                     "ud_graph": sentence["ud_graph"]})
    client.post("/api/prefill", json={"penman": sentence["penman"],
                                      "ud_graph": sentence["ud_graph"],
                                      "ud_tokens": sentence["ud_tokens"],
                                      "anchors": {}})

    after = _snapshot(PACKAGE, tmp_path)
    assert after == before, "the stateless app touched the filesystem"


def test_no_cookies_or_session(client):
    """No session means no per-user state to isolate, and nothing to steal."""
    res = client.get("/")
    assert "Set-Cookie" not in res.headers
