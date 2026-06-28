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

## Running

```bash
anchor-editor path/to/corpus            # http://127.0.0.1:5006
python -m anchor_editor path/to/corpus  # identical
```

Serving to other machines: `--host 0.0.0.0`. There is no authentication and no
access control — anyone who can reach the port can edit and save. Use it on a
trusted network, or put it behind a reverse proxy.

For a long-lived deployment, run the factory under a real WSGI server rather
than Flask's development one:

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
