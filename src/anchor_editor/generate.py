"""
generate.py — self-bootstrapping: create the files the editor needs.

:func:`prepare_data_dir` is the explicit generation pass run once before the
server starts. Given only an AMR corpus it fills in, in order:

    CoNLL-U   a Stanza parse of the ``# ::snt`` sentences, one CoNLL-U
              sentence per AMR record (``tokenize_no_ssplit``, so a
              multi-clause sentence stays one record and its token ids stay
              contiguous — anchor ids would otherwise restart mid-sentence).
    meta      anchor_dict_meta.json, always built from the SAME CoNLL-U the
              app will serve, so token ids in the UI cannot drift from the
              ones stored in the anchor dict.
    anchors   anchor_dict_template.json — blank per-sentence dicts, or a
              Levenshtein-prefilled template with ``--prefill levenshtein``.

Nothing is ever overwritten: each ``ensure_*`` returns early if its file
exists, and generated files land in ``out_dir`` so a read-only corpus folder
stays untouched. Stanza is imported lazily inside :func:`ensure_conllu` — it is
an optional dependency (``pip install 'anchor-editor[parse]'``) and costs
seconds plus hundreds of MB to import, which corpora that ship their own
CoNLL-U should never pay.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from .amr_io import AMRRecord, load_conllu, make_templates, read_amr_corpus, write_conllu
from .config import META_NAME, TEMPLATE_NAME, EditorConfig

STANZA_HINT = (
    "Stanza is required to parse a corpus that has no CoNLL-U file.\n"
    "  install it:  pip install 'anchor-editor[parse]'\n"
    "  or supply your own parse:  --ud <file.conllu>  (sent_id must match "
    "the AMR ::id values)"
)


def ensure_conllu(amr_path: Path, out_path: Path, lang: str = "en") -> Path:
    """Parse the corpus sentences with Stanza and write a CoNLL-U file."""
    if out_path.exists():
        return out_path
    try:
        import stanza  # lazy + optional: only when generation is actually needed
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(STANZA_HINT) from exc

    records = read_amr_corpus(amr_path)
    nlp = stanza.Pipeline(
        lang, processors="tokenize,mwt,pos,lemma,depparse",
        tokenize_no_ssplit=True, verbose=False,
    )
    parses: dict[str, list[dict]] = {}
    for rec in records:
        doc = nlp(rec.sentence)
        parses[rec.sent_id] = [
            {"id": w.id, "form": w.text, "lemma": w.lemma, "upos": w.upos,
             "xpos": w.xpos, "feats": w.feats, "head": w.head, "deprel": w.deprel}
            for sent in doc.sentences for w in sent.words
        ]
    return write_conllu(records, parses, out_path)


def ensure_meta(records: list[AMRRecord], ud_path: Path, meta_path: Path) -> Path:
    """Write the UI metadata (sentence text, tokens, variables) if absent."""
    if meta_path.exists():
        return meta_path
    _template, meta, warnings = make_templates(records, load_conllu(ud_path))
    for w in warnings:
        print(f"  [meta] {w}")
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False),
                         encoding="utf-8")
    return meta_path


def ensure_template(records: list[AMRRecord], ud_path: Path,
                    template_path: Path, prefill: str) -> Path:
    """Write the starting anchor dict if absent: blank, or Levenshtein-filled."""
    if template_path.exists():
        return template_path
    if prefill == "levenshtein":
        template, _meta, warnings = make_templates(records, load_conllu(ud_path))
        for w in warnings:
            print(f"  [template] {w}")
    else:
        template = {r.sent_id: {} for r in records}
    template_path.write_text(json.dumps(template, indent=2, ensure_ascii=False),
                             encoding="utf-8")
    return template_path


def prepare_data_dir(config: EditorConfig) -> EditorConfig:
    """Run the generation pass; return a config with every path resolved.

    Honors ``no_generate``: a missing file then raises instead of being created.
    """
    generated: list[str] = []

    ud = config.ud
    if ud is None:
        stem = config.amr.name.removesuffix(".amr.txt").removesuffix(".txt")
        ud = config.out_dir / f"{stem}.conllu"
        _refuse_if_no_generate(config, f"No CoNLL-U file (would write {ud.name})")
        ensure_conllu(config.amr, ud)
        generated.append(ud.name)

    records = read_amr_corpus(config.amr)
    if not records:
        raise ValueError(
            f"No AMR records in {config.amr} — expected blocks with a "
            f"'# ::id' line followed by Penman.")

    meta = config.meta
    if meta is None:
        meta = config.out_dir / META_NAME
        _refuse_if_no_generate(config, f"No {META_NAME}")
        ensure_meta(records, ud, meta)
        generated.append(meta.name)

    anchor = config.anchor
    if anchor is None:
        anchor = config.out_dir / TEMPLATE_NAME
        _refuse_if_no_generate(config, "No anchor dict")
        ensure_template(records, ud, anchor, config.prefill_bootstrap)
        generated.append(anchor.name)

    if generated:
        print(f"generated: {', '.join(generated)}")
    return replace(config, ud=ud, meta=meta, anchor=anchor)


def _refuse_if_no_generate(config: EditorConfig, what: str) -> None:
    if config.no_generate:
        raise FileNotFoundError(f"{what} in {config.data_dir} and --no-generate was given.")
