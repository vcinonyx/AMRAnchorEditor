"""
test_ingest.py — the shapes real corpora actually arrive in.

Every case here is something that exists in a corpus on disk somewhere, not an
invented edge case: AMR 3.0 release files head their blocks with `::sent_id`;
gold treebanks routinely cover ten times the sentences an AMR subset does; and
external aligners emit token spans where this tool wants one token.

A web uploader meets all of them from strangers, so each either works or
produces a message that says what to do about it.
"""

from __future__ import annotations

import pytest

from anchor_editor.ingest import (
    IngestError,
    build_records,
    diagnose,
    normalize_anchor_dict,
)

AMR = """\
# ::id s1
# ::snt The dog runs.
(r / run-01
   :ARG0 (d / dog))

# ::id s2
# ::snt Mary sleeps.
(s / sleep-01
   :ARG0 (p / person :name (n / name :op1 "Mary")))
"""

CONLLU = """\
# sent_id = s1
# text = The dog runs.
1\tThe\tthe\tDET\tDT\t_\t2\tdet\t_\t_
2\tdog\tdog\tNOUN\tNN\t_\t3\tnsubj\t_\t_
3\truns\trun\tVERB\tVBZ\t_\t0\troot\t_\t_

# sent_id = s2
# text = Mary sleeps.
1\tMary\tMary\tPROPN\tNNP\t_\t2\tnsubj\t_\t_
2\tsleeps\tsleep\tVERB\tVBZ\t_\t0\troot\t_\t_
"""


def test_builds_records():
    result = build_records(AMR, CONLLU)
    assert result.counts["sentences"] == 2
    first = result.records[0]
    assert first.sent_id == "s1"
    assert first.sentence == "The dog runs."
    assert first.ud_tokens["2"]["form"] == "dog"
    assert first.vars["d"] == {"concept": "dog", "excluded": False}
    # the ud_graph travels with the record: the browser needs it to ask for a
    # drawing or a pre-fill without the server remembering anything
    assert first.ud_graph["nodes"]["2"]["lemma"] == "dog"
    assert result.records[1].vars["n"]["excluded"] is True   # the name node


def test_sent_id_header_variant():
    """AMR 3.0 release files use '# ::sent_id'; reading zero sentences is worse."""
    result = build_records(AMR.replace("::id", "::sent_id"), CONLLU)
    assert [r.sent_id for r in result.records] == ["s1", "s2"]


def test_conllu_superset_is_information_not_a_warning():
    """A gold treebank covering more sentences than the AMR subset is normal."""
    extra = CONLLU + "\n# sent_id = s3\n# text = Other.\n1\tOther\tother\tADJ\tJJ\t_\t0\troot\t_\t_\n"
    result = build_records(AMR, extra)
    assert result.counts["sentences"] == 2
    assert any("1 sentences the AMR file does not" in d for d in result.diagnostics)


def test_missing_parse_is_reported_and_skipped():
    only_first = CONLLU.split("\n\n")[0]
    result = build_records(AMR, only_first)
    assert [r.sent_id for r in result.records] == ["s1"]
    assert any("no UD parse" in d and "s2" in d for d in result.diagnostics)


def test_completely_mismatched_ids_say_what_each_side_looks_like():
    with pytest.raises(IngestError) as exc:
        build_records(AMR, CONLLU.replace("sent_id = s", "sent_id = x"))
    message = str(exc.value)
    assert "none of the 2 AMR ids" in message
    assert "'s1'" in message and "'x1'" in message


def test_not_an_amr_file():
    with pytest.raises(IngestError, match="No AMR sentences found"):
        build_records("just some prose, no graphs here", CONLLU)


def test_not_a_conllu_file():
    with pytest.raises(IngestError, match="No CoNLL-U sentences found"):
        build_records(AMR, "1\tThe\tthe\tDET\t_\t_\t0\troot\t_\t_")


def test_sentence_cap():
    with pytest.raises(IngestError, match="the limit here is 1"):
        build_records(AMR, CONLLU, max_sentences=1)


def test_unparseable_penman_is_skipped_not_fatal():
    broken = AMR + "\n# ::id s3\n# ::snt Broken.\n(x / \n"
    result = build_records(broken, CONLLU + "\n# sent_id = s3\n# text = Broken.\n"
                           "1\tBroken\tbreak\tVERB\tVB\t_\t0\troot\t_\t_\n")
    assert [r.sent_id for r in result.records] == ["s1", "s2"]
    assert any("s3" in d and "Penman" in d for d in result.diagnostics)


# ── anchor dicts from elsewhere ─────────────────────────────────────────

def test_span_valued_anchors_keep_the_head_token():
    anchors, problems = normalize_anchor_dict({"s1": {"d": [2, 3], "r": 3}})
    assert anchors == {"s1": {"d": "2", "r": "3"}}
    assert any("span" in p for p in problems)


def test_unknown_sentence_ids_are_dropped_with_a_count():
    anchors, problems = normalize_anchor_dict(
        {"s1": {"d": "2"}, "other-corpus-1": {"x": "1"}}, known_ids={"s1"})
    assert set(anchors) == {"s1"}
    assert any("not in this corpus" in p for p in problems)


def test_empty_and_null_anchors_are_dropped():
    anchors, _ = normalize_anchor_dict({"s1": {"a": None, "b": "", "c": "4"}})
    assert anchors == {"s1": {"c": "4"}}


def test_anchor_dict_must_be_an_object():
    with pytest.raises(IngestError, match="must be a JSON object"):
        normalize_anchor_dict([1, 2, 3])


def test_diagnose_stays_quiet_when_everything_matches():
    assert diagnose({"a", "b"}, {"a", "b"}) == []
