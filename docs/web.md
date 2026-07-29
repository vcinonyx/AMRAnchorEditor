# Web mode

How the public deployment works, what it guarantees, and what it cannot do.

```bash
anchor-editor-web                  # locally
docker build -f deploy/Dockerfile -t anchor-editor . && docker run -p 8000:8000 anchor-editor
```

---

## The idea

A visitor's corpus never becomes the server's problem. It is uploaded once,
converted, handed back, and from then on it lives in that browser:

```
   ┌── browser ─────────────────────────────┐        ┌── server ──────────────┐
   │ IndexedDB                              │        │                        │
   │   corpora · sentences · anchor sets    │        │  no database           │
   │   rendered graphs (cache)              │        │  no session            │
   │                                        │        │  no files              │
   │ the editor reads and writes this       │        │                        │
   └───────────────┬────────────────────────┘        │  converts an upload    │
                   │  one sentence at a time         │  draws a graph         │
                   └────────────────────────────────►│  proposes anchors      │
                                                     └────────────────────────┘
```

Only two things genuinely need the server after ingest: Graphviz, which is a
binary, and the pre-fill matcher, which stays in Python so `is_excluded` and
the aligner keep exactly one definition — the one the local CLI uses. Both are
pure functions of one sentence, so each request carries that sentence and
nothing else.

**What that buys.** No sessions to isolate, no per-user quotas, no abandoned
data to expire, no backups, and nothing to leak if the box is compromised. A
container can be replaced mid-session without anyone losing work. It is the
main reason a public deployment of this is a small thing rather than a project.

**What it costs.** Three real things, below.

## What it cannot do

**Your work lives in one browser profile.** Clearing site data takes it;
another machine cannot see it; two people cannot share a corpus. Export is not
a convenience feature here, it is the only way work leaves. The tool asks the
browser for [persistent storage](https://developer.mozilla.org/docs/Web/API/StorageManager/persist)
on first use and says so in the library footer when the browser has not
promised to keep the data.

**A corpus without a CoNLL-U cannot be opened.** There is no parser in the
deployment — no Stanza, no PyTorch, no models. Generate the parse locally and
upload both files:

```bash
pip install 'anchor-editor[parse]'
anchor-editor my_corpus/          # writes my_corpus/my_corpus.conllu
```

**Every graph is a round trip.** Roughly 40–120 ms of Graphviz, plus the
network. Rendered graphs are cached per sentence in IndexedDB, so a corpus is
slow once and instant afterwards, including after a reload.

## Anchor sets: how "never overwrite the import" survives

Local mode guarantees that the dict you loaded is never written — saves go to
new `*.fixed.*` files. There is no filesystem here, so the same guarantee is
made with two stores:

```
  imported   written once when you upload an anchor dict, frozen thereafter
  working    your edits, as a patch: {var: token} — and `null` for "removed"

  in force   = imported, then working applied on top
```

That makes the two exports meaningful:

- **anchors (all)** — the merged result, what a pipeline consumes.
- **only my changes** — what differs from the imported dict, which is the
  error list you send back to whoever produced it.

Re-anchoring a variable to the value it already had is not a change, and a
removal shows up as `null` rather than a silent absence.

## Limits

Defaults, all overridable by environment variable (see `deploy/wsgi.py`):

| | Default | Env | Why |
|---|---|---|---|
| Upload size | 8 MB | `AE_MAX_UPLOAD_MB` | rejected before it is read into memory |
| Corpus size | 2000 sentences | `AE_MAX_SENTENCES` | ~1.1 KB/sentence in the browser |
| Graph size | 300 nodes | `AE_MAX_NODES` | past this a graph is unreadable anyway |
| `dot` runtime | 5 s | `AE_DOT_TIMEOUT` | a subprocess on stranger's input needs a ceiling |
| Rendered cache | 512 graphs | `AE_SVG_CACHE` | per worker; keyed by content hash |
| API rate | 120/min | `AE_RATE_PER_MINUTE` | per client **per worker** — see below |

The rate limiter is a fixed window in each worker's memory. With three workers
a client gets three times the stated allowance, and a restart forgets
everything. Real limiting belongs at the reverse proxy, which sees every
request:

```nginx
limit_req_zone $binary_remote_addr zone=anchor:10m rate=2r/s;
location /api/ { limit_req zone=anchor burst=20 nodelay; proxy_pass http://app; }
```

## Hardening notes

- **Graphviz runs on user-supplied Penman.** Node count is checked before `dot`
  is invoked, and `dot` is run through `subprocess` with a timeout —
  `graphviz.Digraph.pipe()` offers none, so a pathological layout would
  otherwise pin a worker indefinitely.
- **Node names reach the page as attributes.** They are escaped. Nothing today
  can get a quote that far (penman rejects them in concepts; literal quotes are
  stripped before naming), but that is two accidents away from an injection
  rather than a guarantee.
- **CSP** is `default-src 'self'; script-src 'self'; object-src 'none'` — the
  page carries no inline script, which is why the strict policy is possible.
- **No cookies, no session.** There is nothing to fixate, steal or forge.

## Demo corpora

`web/demo/*.json` are prebuilt bundles shipped as package data — already
converted, so opening one is a GET plus a write to IndexedDB, with no parsing
and no `dot` in the request path. Build another from any corpus folder:

```bash
python tools/build_demo.py \
    --amr corpus.amr.txt --ud corpus.conllu --anchors gold.json \
    --ids sent-1 sent-2 sent-3 \
    --out src/anchor_editor/web/demo/mine.json
```

They are opened as ordinary corpora — editable, deletable, and re-openable from
the library, with their shipped anchors as the frozen `imported` set. Keep them
small: a bundle is served to every first-time visitor, and it is data you are
publishing.
