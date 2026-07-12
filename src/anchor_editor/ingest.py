"""
ingest.py — turn two uploaded files into something the browser can hold.

The web app has no filesystem and no memory of anyone: a visitor's corpus is
converted once, handed back in full, and forgotten. Everything the editor
needs about a sentence therefore has to be in the record — text, Penman,
tokens, the dependency graph and the variables — because there is no server
left to ask afterwards.

The other half of this module is telling people what is wrong with their
files. Sentence ids are the join between AMR and CoNLL-U, and when they do not
match there is nothing to align and nothing to show; a bare "0 sentences" is
useless, so :func:`diagnose` reports what each side actually looks like.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .amr_io import (
    amr_vars,
    is_excluded,
    load_conllu_text,
    make_ud_token_meta,
    read_amr_text,
)


class IngestError(ValueError):
    """Input the tool cannot use at all, with a message for the user."""


@dataclass(frozen=True)
class SentenceRecord:
    sent_id: str
    sentence: str
    penman: str
    ud_tokens: dict[str, dict]
    ud_graph: dict
    vars: dict[str, dict]

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class IngestResult:
    records: list[SentenceRecord] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)
    counts: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "sentences": [r.as_dict() for r in self.records],
            "diagnostics": self.diagnostics,
            "counts": self.counts,
        }


def diagnose(amr_ids: set[str], ud_ids: set[str]) -> list[str]:
    """Messages a user can act on, checked before anything is built.

    Adapted from ``alignment/align2anchor/viewer/corpora.py:diagnose``. The
    third case is deliberately *informational*: a CoNLL-U covering more
    sentences than the AMR file is the normal shape of a gold treebank
    (872 UD sentences for 111 AMRs), and reporting it as a problem teaches
    people to ignore the messages.
    """
    notes: list[str] = []
    missing = amr_ids - ud_ids
    extra = ud_ids - amr_ids

    if amr_ids and not (amr_ids & ud_ids):
        shapes = (next(iter(sorted(amr_ids)), "?"), next(iter(sorted(ud_ids)), "?"))
        notes.append(
            f"none of the {len(amr_ids)} AMR ids appear in the CoNLL-U: the files "
            f"do not describe the same sentences, or the ids are written "
            f"differently (AMR has '{shapes[0]}', CoNLL-U has '{shapes[1]}'). "
            f"Nothing can be anchored until they match.")
    elif missing:
        sample = ", ".join(sorted(missing)[:3])
        notes.append(
            f"{len(missing)} of {len(amr_ids)} sentences have no UD parse and "
            f"will be skipped (e.g. {sample})")

    if extra and not missing:
        notes.append(
            f"the CoNLL-U covers {len(extra)} sentences the AMR file does not; "
            f"they are ignored")
    return notes


def build_records(amr_text: str, conllu_text: str, *,
                  max_sentences: int | None = None) -> IngestResult:
    """Convert an uploaded pair into per-sentence records plus diagnostics.

    Raises :class:`IngestError` only when there is nothing to work with at all;
    everything survivable comes back as a diagnostic instead.
    """
    records_in = read_amr_text(amr_text)
    if not records_in:
        raise IngestError(
            "No AMR sentences found. Expected blocks separated by a blank line, "
            "each starting with '# ::id <id>' (or '# ::sent_id') followed by "
            "Penman notation.")

    ud_graphs = load_conllu_text(conllu_text)
    if not ud_graphs:
        raise IngestError(
            "No CoNLL-U sentences found. Expected '# sent_id = <id>' headers "
            "followed by tab-separated token rows.")

    amr_ids = {r.sent_id for r in records_in}
    diagnostics = diagnose(amr_ids, set(ud_graphs))
    if not (amr_ids & set(ud_graphs)):
        raise IngestError(diagnostics[0])

    if max_sentences is not None and len(records_in) > max_sentences:
        raise IngestError(
            f"This corpus has {len(records_in)} sentences; the limit here is "
            f"{max_sentences}. Split it, or run the editor locally where there "
            f"is no limit.")

    out: list[SentenceRecord] = []
    anchorable = 0
    for rec in records_in:
        ud_graph = ud_graphs.get(rec.sent_id)
        if ud_graph is None:
            continue                      # already reported by diagnose()
        concepts = amr_vars(rec.penman_str)
        if not concepts:
            diagnostics.append(f"{rec.sent_id}: could not parse the Penman; skipped")
            continue
        variables = {v: {"concept": c, "excluded": is_excluded(c)}
                     for v, c in concepts.items()}
        anchorable += sum(1 for i in variables.values() if not i["excluded"])
        out.append(SentenceRecord(
            sent_id=rec.sent_id,
            sentence=rec.sentence,
            penman=rec.penman_str,
            ud_tokens=make_ud_token_meta(ud_graph),
            ud_graph=ud_graph,
            vars=variables,
        ))

    if not out:
        raise IngestError(
            "No sentence could be built: every AMR block either had no UD parse "
            "or could not be parsed as Penman.")

    return IngestResult(
        records=out,
        diagnostics=diagnostics,
        counts={
            "sentences": len(out),
            "amr_blocks": len(records_in),
            "ud_sentences": len(ud_graphs),
            "variables": sum(len(r.vars) for r in out),
            "anchorable": anchorable,
        },
    )


def normalize_anchor_dict(raw: dict, known_ids: set[str] | None = None
                          ) -> tuple[dict[str, dict[str, str]], list[str]]:
    """Clean an anchor dict from anywhere into ``{sid: {var: token_id}}``.

    External aligners do not agree on a format, so this absorbs the three
    differences seen in practice: token *spans* rather than single tokens
    (LEAMR emits these — the head, i.e. first, token is kept, matching how the
    editor anchors), integer token ids, and sentence ids belonging to some
    other corpus. Anything dropped is reported rather than silently ignored.
    """
    out: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    if not isinstance(raw, dict):
        raise IngestError("An anchor dict must be a JSON object "
                          "{sentence_id: {variable: token_id}}.")

    spans = 0
    unknown: list[str] = []
    for sid, mapping in raw.items():
        if known_ids is not None and sid not in known_ids:
            unknown.append(sid)
            continue
        if not isinstance(mapping, dict):
            problems.append(f"{sid}: expected an object of variables, skipped")
            continue
        clean: dict[str, str] = {}
        for var, tid in mapping.items():
            if isinstance(tid, list):
                if not tid:
                    continue
                spans += 1
                tid = tid[0]
            if tid is None or tid == "":
                continue
            clean[str(var)] = str(tid)
        out[sid] = clean

    if spans:
        problems.append(f"{spans} anchor(s) gave a token span; kept the first token")
    if unknown:
        problems.append(
            f"{len(unknown)} sentence id(s) in the anchor dict are not in this "
            f"corpus and were dropped (e.g. {', '.join(sorted(unknown)[:3])})")
    return out, problems
