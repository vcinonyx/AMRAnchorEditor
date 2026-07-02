# Workflow

What the tool is for, the three jobs it is normally used for, and what every
control in the interface does.

---

## 1. What an anchor is

An **anchor** links one AMR variable to one UD token:

```
(m / modest :domain (t / tenor ...))     m → 8    "modest"
                                         t → 5    "tenors"
```

The relation is many-to-one on purpose: several variables may point at the same
token (`person`, `name` and the literal all come from *Mary*), but a variable
never has two anchors. That is what makes an anchor dict usable as a lookup —
"where did this node come from" always has one answer.

Not every variable gets one. Structural concepts contribute no word of their
own, and by convention are left unanchored:

| Excluded | Why |
|---|---|
| `name` | the literal underneath it carries the surface form |
| `and`, `or`, `multi-sentence` | pure structure |
| `amr-unknown`, `truth-value` | question markers |
| `*-91` frames | reification, added by the annotation, not by a word |
| `"literals"`, `-` (polarity) | not instance nodes |

They render greyed out and refuse clicks. Two topbar checkboxes override this
when a project's conventions differ: **allow -91** unlocks just the reification
frames, **edit excluded** unlocks everything.

## 2. The three jobs

### Annotating a corpus from scratch

You have AMR graphs and sentences, and no alignment at all.

```bash
anchor-editor corpora/mycorpus
```

Everything missing is generated on that first run: the sentences are parsed
into `mycorpus.conllu`, the UI metadata into `anchor_dict_meta.json`, and a
blank `anchor_dict_template.json` to fill in. Then you work sentence by
sentence, saving as you go.

Starting blank is the default because a pre-filled template is harder to
proof-read than an empty one — a wrong anchor that is already *there* reads as
someone's decision. Use `--prefill levenshtein` if you would rather start from
the matcher's output and correct it; the effect is identical to opening a blank
template and pressing *Accept all* on every sentence, and it only applies when
the template is being created.

Progress at any point:

```bash
curl -s localhost:5006/status | python -m json.tool | head -20
```

`totals` gives anchored / unanchored / excluded across the corpus, and
`sentences` breaks it down per id — that is the queue of what is left.

### Correcting an automatic aligner

You ran a neural aligner (LEAMR, amrlib, your own) and want a human pass over
its output.

```bash
anchor-editor corpora/mycorpus --anchor corpora/mycorpus/anchor_dict_leamr.json
```

Any `{sent_id: {var: token_id}}` JSON can be loaded this way; span-valued dicts
work too, if you first reduce each span to its head token. The file is loaded
read-only, so the aligner's output survives the session intact and your
corrections land in `anchor_dict_leamr.fixed.latest.json` next to it. Then diff
the two files to get exactly the error list the aligner needs.

Tick **review conflicts** before pressing *Suggest* to see where the built-in
matcher disagrees with the loaded dict. Those proposals render amber, and
accepting one replaces the existing anchor. It is a second opinion, not a
verdict — the string matcher is wrong often enough that this is a way to find
suspicious cases, not to bulk-fix them.

### Adjudicating two annotators

Two people annotated the same corpus and you need one gold file.

```bash
anchor-editor corpora/mycorpus \
    --anchor annotations/annotator_a.json \
    --out-dir adjudication
```

The corpus folder stays untouched; every file the session writes lands in
`adjudication/`. Load A as the base, resolve the disagreements against B (which
you have open in an editor, or feed through `/prefill` as a source by adding a
`Prefiller` — see below), and what comes out is a third file, with A's and B's
originals both unmodified.

## 3. The interface

```
┌─────────────────────────────────────────────────────────────────────┐
│ Anchor Editor  corpus  ← [sent-id ▾] →  3/111  ☐-91 ☐excluded  Save │
├─────────────────────────────────────────────────────────────────────┤
│ There are really great tenors who are modest.                       │
│ Pre-fill [levenshtein ▾] (Suggest) ☐review conflicts  m → modest ✓  │
│ ▸ Penman                                                            │
├─────────────────────────────────────────────────────────────────────┤
│                          modest                                     │
│                            │ domain          ← click a node,        │
│                          tenor                 then a token         │
│                            │ mod                                    │
│                          great                                      │
├─────────────────────────────────────────────────────────────────────┤
│ UD Tokens          ☑ show links  ☐ labels                           │
│ [There][are][really][great][tenors][who][are][modest][.]            │
├─────────────────────────────────────────────────────────────────────┤
│ ▸ UD Dependency Tree                                                │
└─────────────────────────────────────────────────────────────────────┘
```

**Linking.** Click an AMR node then a token, or a token then a node — either
order. A curved line is drawn between them and both ends turn green. Clicking
an existing pair again removes the link.

Which one you click first matters for what happens next:

- *node first* — the node waits for exactly one token, then clears. One
  variable, one anchor.
- *token first* — the token **stays selected** so you can attach several nodes
  to it in a row. This is how a name chain gets anchored: click *Mary*, then
  `person`, then `name`, then the literal.

`Esc` clears whatever is pending. Clicking the same pending endpoint twice also
clears it.

**Where to click.** Tokens are clickable in two places — the token strip and the
dependency tree — and AMR nodes in the graph. The strip is the fast path; the
tree is for when the sentence is long enough that you need the syntax to decide
which of two candidate tokens is the right one.

**Pre-fill.** *Suggest* asks the server for proposals for the current sentence.
Each arrives as a chip: `d → dog (2) ✓`. Press ✓ to accept one, *Accept all*
for the lot. Nothing is written until you save, and by default only currently
unanchored variables are proposed — accepting everything can never silently
overwrite a decision you already made.

**Navigation.** `←` / `→` or the dropdown. Edits are kept in the browser across
sentences, so you can move freely and save once; the counter shows your position
in the corpus.

**Saving.** *Save* or `Ctrl/⌘+S` sends only the variables you touched, as a
merge-patch. The server applies it, writes both output files, and reports
`Saved ✓`. Nothing autosaves — an unsaved session lost to a closed tab is lost.
Save at the end of each sentence and it never matters.

**Reading the graph.** Green nodes and tokens are anchored; amber is the current
selection and its target. Toggle the connector lines with **show links**, and
**labels** puts the variable name on each line, which is worth turning on when
several nodes converge on one token. The AMR panel zooms with the `−`/`+`
buttons or `Ctrl/⌘`+scroll; the percentage button resets it.

**Copy Dict** puts the current sentence's anchors on the clipboard as JSON —
useful for pasting into a bug report or a test case.

**Downloads** serves the three artifacts of the session: the anchors (flushed
first, so the download is always current), the meta file, and the CoNLL-U.

## 4. Saving, resuming, recovering

Every save writes two files:

```
anchor_dict_gold.fixed.20260815-113200.json    this session
anchor_dict_gold.fixed.latest.json             stable name, same content
```

The timestamp is fixed when the server starts, so a session accumulates saves
into one file rather than hundreds. The loaded dict is never written.

Point downstream tooling at `.fixed.latest.json`. Keep the timestamped files as
history: they are the only undo across restarts, and reverting is a copy.

Restart the editor the same way and it picks up `.fixed.latest.json` on its own.
To deliberately start over from the original, name it: `--anchor <original>`.

## 5. Extending

**A new pre-fill source.** Implement `name` and `propose(penman_str, ud_graph)`
and register it in `build_prefillers()`; the dropdown and the accept/conflict
machinery pick it up unchanged:

```python
class MyPrefiller:
    name = "mymodel"

    def propose(self, penman_str, ud_graph):
        return {"d": "2"}          # {var: token_id}
```

A provider sees one sentence as plain values and nothing else — no corpus, no
store, no filesystem. That is what lets the same provider run in this CLI and
in the stateless web app. Return whatever you can; `core.shape_proposals`
filters out excluded and already-anchored variables before the UI sees them.

**A different exclusion convention.** `amr_io.is_excluded` is the single
definition — the UI's greying, the proposal filter, and the `/status` counts all
consult it.

**A different corpus format.** `amr_io.read_amr_corpus` and `amr_io.load_conllu`
are the only readers; both return plain dicts, documented in
[data-formats.md](data-formats.md).
