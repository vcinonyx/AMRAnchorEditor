# HTTP API

The browser UI is one client of these endpoints; scripts are another. Everything
is JSON except `/` and `/download/*`. All state lives in the server process, so
`/export` and `/status` always reflect unsaved work already sent by `/save`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | the editor UI |
| `GET` | `/sentence/<sent_id>` | sentence text, tokens, variables, Penman |
| `GET` | `/graphs/<sent_id>` | clickable AMR + UD SVGs (cached per sentence) |
| `POST` | `/save` | merge-patch the anchors; write both output files |
| `POST` | `/prefill/<sent_id>` | anchor proposals; never writes |
| `GET` | `/export` | the full anchor dict as JSON |
| `GET` | `/status` | progress counts, resolved file paths, warnings |
| `GET` | `/download/<kind>` | `anchors` \| `meta` \| `conllu` as attachments |

---

### `GET /sentence/<sent_id>`

```json
{
  "sentence": "The dog runs.",
  "ud_tokens": {"1": {"form": "The", "lemma": "the", "upos": "DET"},
                "2": {"form": "dog", "lemma": "dog", "upos": "NOUN"}},
  "vars": {
    "d": {"concept": "dog", "excluded": false, "anchor": "2", "anchor_form": "dog"},
    "r": {"concept": "run-01", "excluded": false, "anchor": null, "anchor_form": null}
  },
  "penman": "(r / run-01\n   :ARG0 (d / dog))"
}
```

`anchor` is the current token id or `null`; `anchor_form` is that token's surface
form, denormalized so the UI need not look it up. `excluded` marks concepts that
are not anchorable by convention (see [workflow.md](workflow.md)).

`404` for an unknown sentence id.

### `GET /graphs/<sent_id>`

```json
{"amr_svg": "<svg ...>", "ud_svg": "<svg ...>"}
```

Inline SVG, ready to inject. Every AMR node group carries
`data-amr-var="<variable>"` and every UD node group `data-ud-id="<token id>"` —
that is how a static image becomes clickable. A graph that cannot be rendered
(no Graphviz, unparseable Penman) comes back as `<p class="graph-err">…</p>`
rather than an error status: a broken picture must not block annotation.

Cached per sentence for the life of the process; this is the slow path.

### `POST /save`

Body is a merge-patch — only what changed:

```json
{"fracas-006": {"m": "8", "t": null}}
```

A token id sets the anchor; `null` or `""` removes it. Variables not mentioned
are untouched, which is what lets two browser tabs work on different parts of
the corpus without clobbering each other.

```json
{"ok": true,
 "saved_to": "/…/anchor_dict.fixed.20260815-113200.json",
 "latest":   "/…/anchor_dict.fixed.latest.json"}
```

Both files are rewritten atomically on every call. The loaded dict is never
written.

### `POST /prefill/<sent_id>`

Query: `source` (default `levenshtein`), `all=1` to include conflicts.

```json
{"source": "levenshtein",
 "proposals": {"d": {"token_id": "2", "form": "dog", "conflict": false}}}
```

Proposals only — nothing is saved. By default the response contains just
currently-unanchored, non-excluded variables. With `all=1` it also contains
anchored variables whose proposal *differs* from the saved anchor, flagged
`"conflict": true` — the review mode.

`400` for an unknown source (the message lists the available ones), `404` for an
unknown sentence id.

### `GET /status`

```json
{
  "totals": {"total_vars": 709, "excluded": 168, "anchored": 473, "unanchored": 68},
  "sentences": {"fracas-006": {"total_vars": 4, "excluded": 0,
                               "anchored": 4, "unanchored": 0}},
  "files": {"amr": "…", "ud": "…", "meta": "…", "anchor_loaded": "…",
            "save_session": "…", "save_latest": "…"},
  "warnings": []
}
```

The progress queue and the audit trail in one response: which files this process
is actually using, and every inconsistency it found at startup (sentences with no
parse, sentence ids in the anchor dict that are not in the corpus, meta that
disagrees with the CoNLL-U).

### `GET /export`

The whole anchor dict, current state included:
`{sent_id: {var: token_id}}`. The scriptable equivalent of the anchors download.

### `GET /download/<kind>`

`anchors` (flushes state to disk first, then serves `.fixed.latest.json`),
`meta`, or `conllu`, as attachments. `400` for anything else.

---

## Scripting example

```python
import requests

BASE = "http://127.0.0.1:5006"

todo = [sid for sid, s in requests.get(f"{BASE}/status").json()["sentences"].items()
        if s["unanchored"]]

for sid in todo:                      # accept every proposal, unattended
    props = requests.post(f"{BASE}/prefill/{sid}").json()["proposals"]
    if props:
        requests.post(f"{BASE}/save",
                      json={sid: {v: p["token_id"] for v, p in props.items()}})
```

That is `--prefill levenshtein` after the fact, and the same caveat applies:
what it writes is a machine's guess, sitting in a file whose whole purpose is to
record a human's decision. Review it.
