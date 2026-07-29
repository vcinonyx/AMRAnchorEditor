# Anchor Editor

A browser tool for **anchoring**: deciding which word in a sentence each node of
its meaning representation came from.

Give it a folder with an AMR corpus. It parses the sentences, draws each graph
next to its dependency tree, and lets you link them by clicking. What comes out
is one JSON file:

```json
{
  "fracas-006": { "m": "8", "t": "5", "g": "4", "r": "3" }
}
```

`{sentence id: {AMR variable: UD token id}}` — the alignment that graph-rewriting,
evaluation, and error analysis all need, and that neither an AMR parser nor a
dependency parser gives you on its own.

```
  (m / modest                       1 There   2 are      3 really
     :domain (t / tenor             4 great   5 tenors   6 who
        :mod (g / great             7 are     8 modest   9 .
           :degree (r / really))))

              m → 8 modest          g → 4 great
              t → 5 tenors          r → 3 really
```

---

## Two modes

The same editor, over two different ideas of where a corpus lives.

|  | **local** `anchor-editor DATA_DIR` | **web** `anchor-editor-web` |
|---|---|---|
| The corpus is | a folder on your machine | uploaded, and kept in your browser |
| Anchors are saved to | versioned `*.fixed.*.json` files | IndexedDB, automatically, then exported |
| A missing UD parse is | generated with Stanza | your job — upload a CoNLL-U |
| The server holds | the corpus, in memory | **nothing at all** |
| Suits | your own annotation work | a public deployment, or a colleague trying it |

Both run the same pure core, so the exclusion convention, the matcher and the
graphs are identical; only where the data lives differs.

## Install

```bash
pip install -e .          # plus Graphviz: brew install graphviz
```

`dot` must be on your PATH — the graphs are rendered with it. Corpora without a
CoNLL-U file also need `pip install -e '.[parse]'` for Stanza. Full details and
troubleshooting: [INSTALL.md](INSTALL.md).

## Run

```bash
anchor-editor path/to/corpus
```

```
Anchor Editor 1.0.0 -> http://127.0.0.1:5006
Corpus:  fracas_gold_111  (111 sentences)
  AMR:     .../fracas_gold_subset.amr.txt
  UD:      .../fracas_ud.conllu
  Meta:    .../anchor_dict_meta.json
  Anchors: .../anchor_dict_gold.json  (loaded, never written)
  Save ->  .../anchor_dict_gold.fixed.20260815-1132.json
           .../anchor_dict_gold.fixed.latest.json
```

The banner is the contract: one file loaded, two files written, nothing else
touched. Open the URL and start clicking.

The smallest possible input is a single `*.amr.txt` file in a folder — everything
else in that listing is generated on the first run.

## Web mode

```bash
anchor-editor-web                       # http://127.0.0.1:5006
```

A landing page with a library, an upload wizard and the same editor. Nothing a
visitor does touches the server's disk: the uploaded corpus is converted once,
handed back, and held in the browser's IndexedDB. After that only a single
sentence is ever sent anywhere — to be drawn, or to be pre-filled.

```
   upload  ──►  POST /api/corpus  ──►  records + diagnostics  ──►  IndexedDB
                (once)                                              │
                                                                    ▼
   edit    ◄──  the editor, reading and writing the browser store
                       │
                       └──►  POST /api/graphs   one sentence, drawn
                             POST /api/prefill  one sentence, matched
```

What that buys, for a deployment anyone can reach: no sessions to isolate, no
per-user quotas, no abandoned data to expire, and nothing to leak. It costs the
things a server would have given you — your work lives in one browser profile,
so **export is the only way to keep it**, and a corpus without a CoNLL-U cannot
be opened at all (run the local mode to generate one, then upload both).

The deployed image contains only this half: `deploy/Dockerfile` installs no
Stanza and reaches no filesystem code. `tests/test_stateless.py` asserts both.

## What you do in it

Click an AMR node, then a token — or a token, then a node. The link appears as a
curved line and the pair turns green. That is the whole core interaction; the
rest is speed.

| | |
|---|---|
| **One token, many nodes** | Click the token first: it stays selected, so `person`, `name`, and the name literal can all be anchored to *Mary* in three clicks. |
| **Undo a link** | Click the same pair again. |
| **Pre-fill** | *Suggest* proposes anchors from string similarity; accept them per variable or all at once. Proposals are never saved on your behalf. |
| **Greyed-out nodes** | Structural concepts (`name`, `and`, `-91` frames, literals) are not anchorable by convention. `edit excluded` unlocks them when your project disagrees. |
| **Navigate** | `←` / `→`, or the dropdown. Edits are held until you save, across sentences. |
| **Save** | `Ctrl/⌘+S`. Writes both output files; the loaded dict is never modified. |

Step-by-step walkthroughs for the three common jobs — annotating from scratch,
correcting an automatic aligner, adjudicating two annotators — are in
[docs/workflow.md](docs/workflow.md).

## Flow

```
   corpus folder                      out dir (default: same folder)
   ─────────────                      ──────────────────────────────
   corpus.amr.txt ──┐
                    │  discover ─── config.py ─── refuses to guess when
   corpus.conllu ───┤                             two anchor dicts match
   anchor_dict.json ┘
        │
        │  whatever is missing:
        ├─ no .conllu?     Stanza parse ──────────────► corpus.conllu
        ├─ no meta?        built from that parse ─────► anchor_dict_meta.json
        └─ no anchors?     blank or Levenshtein ──────► anchor_dict_template.json
        │
        ▼
   CorpusStore ── loaded once, cross-checked, lock-guarded
        │
        ├──────── Flask ────────►  browser: click / suggest / accept
        │                                        │
        │                                        ▼  merge-patch {sid: {var: tid}}
        └──────── SaveManager ─────────────►  anchor_dict.fixed.<timestamp>.json
                                              anchor_dict.fixed.latest.json
```

Three properties hold at every step, and the code is arranged around them:

**Inputs are read-only.** Saves only ever go to `*.fixed.*` files. Discovery
skips those names, so an output can never be re-read as an input by accident.

**Restarting resumes.** With no `--anchor` given, a `*.fixed.latest.json` from a
previous session is loaded in preference to the dict it came from. Close the
browser, come back tomorrow, keep going.

**Ambiguity is an error.** Two candidate anchor dicts in one folder stops the
tool with both paths printed rather than picking one. Guessing here means gold
annotations quietly landing in an auto-generated file.

## Use it as a library

The tool is a package, not a script. Nothing runs at import, so you can build the
app yourself, or skip the app entirely:

```python
from anchor_editor import resolve_config, prepare_data_dir, create_app

config = prepare_data_dir(resolve_config("corpora/fracas", out_dir="work/run1"))
app = create_app(config)                   # a plain Flask app; serve it anywhere
```

```python
# no server involved: anchor a corpus headlessly
from pathlib import Path
from anchor_editor.amr_io import read_amr_corpus, load_conllu, alignment_graph
from anchor_editor.levenshtein import levenshtein_anchor

uds = load_conllu(Path("corpora/fracas/fracas.conllu"))
for rec in read_amr_corpus(Path("corpora/fracas/fracas.amr.txt")):
    anchors = levenshtein_anchor(alignment_graph(rec.penman_str), uds[rec.sent_id])
```

## CLI

```
anchor-editor DATA_DIR [options]

  --out-dir DIR     where generated files and saves go (default: DATA_DIR)
  --amr PATH        explicit AMR corpus, overriding discovery
  --ud PATH         explicit CoNLL-U file
  --meta PATH       explicit meta file
  --anchor PATH     explicit anchor dict to load; required when the folder
                    holds several, and skips resuming from .fixed.latest.json
  --prefill {none,levenshtein}
                    bootstrap a freshly generated template (default: none)
  --no-generate     fail instead of generating a missing conllu/meta/template
  --host HOST       interface to bind (default: 127.0.0.1)
  --port N          port (default: 5006)
  --debug           Flask debug mode
```

## Layout

Shared core — used by both modes, no I/O:

| Module | Responsibility |
|---|---|
| `amr_io.py` | AMR and CoNLL-U readers, graph conversion, the exclusion convention |
| `levenshtein.py` | the built-in string matcher |
| `core.py` | what the editor knows about one sentence: view, counts, proposals |
| `render.py` | Graphviz SVGs, made clickable by node-name injection |
| `aligners.py` | the `Prefiller` protocol |

Local mode — the filesystem half, absent from the deployment:

| Module | Responsibility |
|---|---|
| `config.py` | discovery and validation; `EditorConfig`; refuses ambiguity |
| `generate.py` | `prepare_data_dir`: Stanza CoNLL-U, meta, starting template |
| `corpus.py` | `CorpusStore`: everything in memory, merge-patch, status, checks |
| `saving.py` | `SaveManager`: versioned atomic writes |
| `server.py` | `create_app(config)` Flask factory; thin routes |
| `cli.py` | argument parsing, startup banner |

Web mode — stateless:

| Module | Responsibility |
|---|---|
| `ingest.py` | uploads → per-sentence records; the diagnostics for mismatched files |
| `web/app.py` | `create_web_app(limits)`; three compute endpoints; CSP; no disk |
| `web/limits.py` | upload, sentence, graph-size, timeout and rate caps |
| `web/demo/` | prebuilt example corpora, shipped as package data |

Frontend — one editor, two data sources:

| Module | Responsibility |
|---|---|
| `static/js/{state,graph,overlay,prefill,main}.js` | the editor; identical in both modes |
| `static/js/api.js` | the seam: picks a backend from `<html data-mode>` |
| `static/js/api/{file,local}.js` | fetch-the-server, or read-the-browser |
| `static/js/db.js` | IndexedDB: corpora, sentences, anchor sets, graph cache |
| `static/js/views/{library,wizard}.js`, `web.js` | library, upload flow, routing |

## Docs

- [INSTALL.md](INSTALL.md) — installation, Graphviz, Stanza, deployment, troubleshooting
- [docs/workflow.md](docs/workflow.md) — use cases and the annotation workflow
- [docs/data-formats.md](docs/data-formats.md) — folder contract and every file format
- [docs/api.md](docs/api.md) — HTTP endpoints, both modes
- [docs/web.md](docs/web.md) — how the browser-storage mode works, and its limits

## Tests

```bash
pytest                                  # 41 tests, no Stanza needed

cd tests/js && npm install              # once
node --test --test-force-exit           # the browser store, headless
```

Python covers the local mode end to end over a two-sentence fixture (generation,
`--out-dir` isolation, refusal on ambiguity, merge-patch saves, clickable
graphs), the ingest hazards real corpora actually arrive with (`::sent_id`
headers, a CoNLL-U covering ten times the sentences, span-valued anchor dicts),
the web API including everything it refuses, and — the load-bearing one —
`test_stateless.py`, which asserts the deployed app can neither import the
filesystem modules nor write a byte.

JavaScript covers the browser store (`db.test.mjs`) and, with a server running,
the whole client flow against it in jsdom (`flow.test.mjs`): open the demo, move
an anchor, reload, and see it survive.

```bash
anchor-editor-web --port 5077 &         # flow.test.mjs skips itself without this
```
