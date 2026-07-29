# Installing

## Requirements

- Python 3.10+
- **Graphviz** — the `dot` binary, a system package, not a Python one. Both
  graphs are rendered with it, so the editor is not usable without it.
- A browser. Nothing is installed there; the UI is plain ES modules.

## Install

```bash
git clone <this repo> anchor-editor
cd anchor-editor
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

Graphviz, per platform:

```bash
brew install graphviz                  # macOS
sudo apt install graphviz              # Debian / Ubuntu
conda install -c conda-forge graphviz  # conda
```

Check both halves:

```bash
dot -V                                 # graphviz version ...
anchor-editor --version                # anchor-editor 1.0.0
```

## Optional: Stanza

Only needed when your corpus folder has **no** `.conllu` file and you want the
editor to parse the sentences for you:

```bash
pip install -e '.[parse]'
python -c "import stanza; stanza.download('en')"
```

This pulls in PyTorch, so skip it if you already have dependency parses — supply
them with `--ud path/to/file.conllu`, or just drop the file in the corpus folder.
The requirement is only that its `# sent_id` values match the AMR `# ::id` values.

## Optional: development

```bash
pip install -e '.[dev]'
pytest
```

The suite runs on a two-sentence fixture with a checked-in CoNLL-U, so it needs
neither Stanza nor a model download. It does need Graphviz, since two of the
tests assert the rendered SVGs are clickable.

## Running: local mode

```bash
anchor-editor path/to/corpus            # http://127.0.0.1:5006
python -m anchor_editor path/to/corpus  # identical
```

Serving to other machines: `--host 0.0.0.0`. There is no authentication and no
access control — anyone who can reach the port can edit and save the files on
your disk. Use it on a trusted network, or don't expose it: for anything public,
use web mode below, which cannot write to disk at all.

For a long-lived local deployment, run the factory under a real WSGI server:

```python
# wsgi.py
from anchor_editor import create_app, prepare_data_dir, resolve_config
app = create_app(prepare_data_dir(resolve_config("/srv/corpora/fracas")))
```

```bash
gunicorn -w 1 wsgi:app
```

Keep it to **one worker**: the anchor state lives in that process's memory and is
flushed to disk on every save. Multiple workers would each hold their own copy
and overwrite each other's files.

## Running: web mode

```bash
anchor-editor-web                       # http://127.0.0.1:5006
anchor-editor-web --host 0.0.0.0 --max-sentences 500
```

The visitor's corpus lives in their browser; this process writes nothing. See
[docs/web.md](docs/web.md) for what that means in practice.

### Deploying it

```bash
docker build -f deploy/Dockerfile -t anchor-editor .
docker run --rm -p 8000:8000 anchor-editor
```

Two stages, `python:3.12-slim` plus the `graphviz` system package — no models,
no Stanza, no filesystem mode. There is no volume to mount and nothing to back
up. Configuration is environment only (`AE_MAX_UPLOAD_MB`, `AE_MAX_SENTENCES`,
`AE_MAX_NODES`, `AE_DOT_TIMEOUT`, `AE_SVG_CACHE`, `AE_RATE_PER_MINUTE`); the
list lives in `deploy/wsgi.py`.

Unlike local mode, **more than one worker is fine here** — the process holds no
per-user state, so requests are interchangeable. The image runs three.

Behind a proxy, do the rate limiting there: the built-in limiter counts per
worker, so N workers multiply the allowance.

```nginx
limit_req_zone $binary_remote_addr zone=anchor:10m rate=2r/s;
location /api/ { limit_req zone=anchor burst=20 nodelay; proxy_pass http://app; }
```

## Troubleshooting

**`AMR graph unavailable: failed to execute PosixPath('dot')`**
Graphviz is not installed, or `dot` is not on the PATH of the environment
running the server. The rest of the editor still works — the token strip is
fully usable for anchoring — but you lose the graph view.

**`error: No AMR corpus (*.amr.txt) file found in the data folder`**
The corpus is elsewhere or named differently. Pass `--amr path/to/file`. Files
named `*.txt` are also accepted if their first 2 KB contain `::id` or `::snt`.

**`error: Ambiguous anchor dict: 2 candidates ... refusing to guess`**
Working as intended: the folder holds more than one `anchor_dict*.json` and
picking wrong would save your edits into the wrong file. Name one with
`--anchor`.

**`Stanza is required to parse a corpus that has no CoNLL-U file`**
Either `pip install -e '.[parse]'`, or supply your own parse with `--ud`.

**`meta/conllu token-count mismatch for <sent_id>`** (a startup warning)
`anchor_dict_meta.json` was built from a different CoNLL-U than the one now
being served, so the token ids in the UI may not line up with the ids in the
anchor dict. Delete the meta file and restart to rebuild it from the current
parse. Any anchor saved while this warning is showing is suspect.

**Anchors seem to have vanished after a restart**
Look at the banner: it prints exactly which dict was loaded. Most likely a
`.fixed.latest.json` from a previous session was picked up (intended) or an
explicit `--anchor` overrode it (also intended). Nothing is deleted — every
session's file is still on disk under its own timestamp.

**Port 5006 already in use**
`--port 5007`. A stale editor from an earlier session is the usual cause.
