# Data formats

Every file the editor reads or writes, and the rules it uses to find them.

---

## The corpus folder

```
corpora/mycorpus/
├── mycorpus.amr.txt              input   required
├── mycorpus.conllu               input   generated when absent
├── anchor_dict_meta.json         derived generated when absent
├── anchor_dict_template.json     working generated when absent
├── anchor_dict.fixed.20260815-113200.json   output  one per session
└── anchor_dict.fixed.latest.json            output  stable name
```

| Pattern | Role | If missing |
|---|---|---|
| `*.amr.txt` (exactly one) | the corpus: AMR with `::id` and `::snt` | error — pass `--amr` |
| `*.conllu` (at most one) | UD parses keyed by `# sent_id` | Stanza parses the sentences |
| `anchor_dict_meta.json` | sentence / token / variable metadata for the UI | built from the CoNLL-U |
| `anchor_dict*.json` | the working anchor dict | blank template (`--prefill levenshtein` to bootstrap) |
| `*.fixed.*.json` | outputs — never read back as inputs | — |

Discovery rules worth knowing:

- **Exactly one match, or say so.** Two files matching `anchor_dict*.json` is an
  error listing both, not a guess. The same holds for `*.amr.txt` and `*.conllu`.
  Any of them can be named explicitly with `--amr` / `--ud` / `--meta` /
  `--anchor`, which always wins.
- **`*.txt` is sniffed.** A corpus not named `*.amr.txt` is still recognised if
  `::id` or `::snt` appears in its first 2 KB.
- **`.fixed.` is excluded** from the anchor-dict glob, so outputs never become
  inputs — except deliberately: with no `--anchor`, a `*.fixed.latest.json`
  matching the discovered dict's name is loaded in its place, which is how
  restarting resumes.
- **`--out-dir` is searched too.** Derived files generated into a separate output
  folder on an earlier run are found there on the next one, so a read-only
  corpus folder works.

## `*.amr.txt` — the corpus

Blank-line-separated blocks. `# ::id` is required, `# ::snt` (or `# ::tok`)
supplies the sentence text, everything else beginning with `#` is ignored:

```
# ::id fracas-006.hypothesis_no
# ::snt There are really great tenors who are modest.
(m / modest
   :domain (t / tenor
      :mod (g / great
         :degree (r / really))))
```

Blocks without `::id`, or with no Penman body, are skipped — a header preamble
is harmless. Sentence ids are the join key for every other file; they must be
unique.

## `*.conllu` — the parses

Standard CoNLL-U. Only `# sent_id` is used from the comments, and it **must
match the AMR `::id`** — that join is the whole integration:

```
# sent_id = fracas-006.hypothesis_no
# text = There are really great tenors who are modest.
1	There	there	PRON	EX	_	2	expl	_	_
2	are	be	VERB	VBP	Mood=Ind|Tense=Pres	0	root	_	_
...
```

Columns 1–8 (ID, FORM, LEMMA, UPOS, XPOS, FEATS, HEAD, DEPREL) are read; 9–10
are ignored. Multi-word-token ranges (`1-2`) and empty nodes (`1.1`) are skipped
— anchors point at real token ids only.

**Token ids are the anchor values.** Re-parsing a corpus with different
tokenization invalidates an existing anchor dict. This is also why generation
uses `tokenize_no_ssplit`: one AMR record must stay one CoNLL-U sentence, or ids
restart in the middle of it.

A sentence in the AMR file with no matching parse is reported as a startup
warning and served without tokens.

## `anchor_dict_meta.json` — UI metadata

Derived, regenerable: delete it and it is rebuilt from the current CoNLL-U.

```json
{
  "fracas-006.hypothesis_no": {
    "sentence": "There are really great tenors who are modest.",
    "ud_tokens": {
      "1": {"form": "There", "lemma": "there", "upos": "PRON"},
      "2": {"form": "are",   "lemma": "be",    "upos": "VERB"}
    },
    "vars": {
      "m": {"concept": "modest", "excluded": false},
      "t": {"concept": "tenor",  "excluded": false}
    }
  }
}
```

Its sentence ids define the corpus the UI shows and the order it walks. If its
token count disagrees with the CoNLL-U, the editor warns at startup: the two
were built from different parses, so the ids in the UI may not mean what the
ids in the anchor dict mean.

## `anchor_dict*.json` — the anchors

The point of the whole tool. Both keys and values are strings; the token id is
the CoNLL-U ID column:

```json
{
  "fracas-006.hypothesis_no": { "m": "8", "t": "5", "g": "4", "r": "3" },
  "fracas-007.premise":       { }
}
```

An unanchored variable is **absent**, not null. A sentence with no anchors is an
empty object. Several variables may share a token id; a variable has at most one.

Any file of this shape can be loaded with `--anchor`, whatever produced it.

## `*.fixed.*.json` — the outputs

Same format. Two files per session, identical in content:

```
<stem>.fixed.<YYYYMMDD-HHMMSS>.json    the session's file, rewritten on every save
<stem>.fixed.latest.json               stable name for downstream tooling
```

`<stem>` comes from the loaded dict with any previous `.fixed.*` suffix stripped,
so resuming does not produce `anchor_dict.fixed.fixed.latest.json`. Writes are
atomic — a crash mid-save leaves the previous content, never a truncated file.

## The in-memory graph shapes

What `amr_io` hands to the aligners and the renderer, if you are extending
either.

**UD graph** — `load_conllu` returns `{sent_id: graph}`:

```python
{"nodes": {"0": {"id": "0", "form": "_0_"},                   # root sentinel
           "2": {"id": "2", "form": "dog", "lemma": "dog",
                 "upos": "NOUN", "xpos": "NN", "Number": "Sing"}},
 "edges": [{"src": "3", "label": "nsubj", "tar": "2"}]}
```

FEATS are flattened into the node dict. Node `"0"` stands for the dependency
root: it is not a token, has no lemma (which is what keeps it out of alignment
scoring), and is not drawn.

**AMR graph** — `alignment_graph(penman_str)`:

```python
{"nodes": {"r": {"pred": "run-01", "type": "V", "var": "r"},   # -NN sense → pred
           "d": {"concept": "dog", "type": "V", "var": "d"}},
 "edges": [{"src": "r", "label": "ARG0", "tar": "d"}],
 "meta":  {}}
```

Attributes become synthetic nodes named `{src}_{role}_{value}`, so literals can
take part in matching. Name chains are folded first: `name -op1-> "John"
-op2-> "Smith"` becomes a single `name -[]-> "John Smith"` node, which is what
lets the *parent* of a name chain (`person`) match the surface string rather
than its own generic concept.
