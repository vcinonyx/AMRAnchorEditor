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

## Status

Early. The plan, roughly in order:

- [ ] read AMR corpora and CoNLL-U parses into plain graph dicts
- [ ] a string-similarity anchorer to pre-fill from
- [ ] discovery: point it at a folder, no flags
- [ ] generate whatever is missing (parse, metadata, blank template)
- [ ] a JSON API over an in-memory corpus
- [ ] clickable SVG graphs
- [ ] the editing UI
- [ ] docs
