"""
corpus.py — CorpusStore: everything the editor serves, loaded once.

The AMR corpus, the CoNLL-U parse, the meta file and the anchor dict are all
parsed at startup and held in memory; requests never touch the disk. The
anchor dict is the only mutable piece, and every read-modify-write goes
through one lock, so concurrent browser tabs cannot interleave a patch.

The store is also where input inconsistencies are caught rather than papered
over: sentences with no UD parse, and meta whose token count no longer matches
the CoNLL-U (a stale meta file silently shifts every token id). Both surface
in the startup banner and in ``GET /status``.
"""

from __future__ import annotations

import json
import threading

from . import core
from .amr_io import AMRRecord, load_conllu, read_amr_corpus
from .config import EditorConfig


class CorpusStore:
    """In-memory corpus + live anchor state."""

    def __init__(self, config: EditorConfig):
        if config.ud is None or config.meta is None or config.anchor is None:
            raise ValueError(
                "CorpusStore requires resolved ud/meta/anchor paths — run the "
                "generation pass (generate.prepare_data_dir) first."
            )
        self.config = config
        self._lock = threading.Lock()

        records: list[AMRRecord] = read_amr_corpus(config.amr)
        self.records: dict[str, AMRRecord] = {r.sent_id: r for r in records}
        self.amr: dict[str, str] = {r.sent_id: r.penman_str for r in records}
        self.ud: dict[str, dict] = load_conllu(config.ud)
        self.meta: dict[str, dict] = json.loads(config.meta.read_text(encoding="utf-8"))
        self.anchors: dict[str, dict[str, str]] = json.loads(
            config.anchor.read_text(encoding="utf-8"))

        self.warnings: list[str] = self._check_consistency()

    def _check_consistency(self) -> list[str]:
        warnings: list[str] = []
        no_ud = [sid for sid in self.amr if sid not in self.ud]
        if no_ud:
            warnings.append(
                f"{len(no_ud)} sentence(s) have no CoNLL-U parse: {no_ud[:5]} ...")
        unknown = [sid for sid in self.anchors if sid not in self.meta]
        if unknown:
            warnings.append(
                f"{len(unknown)} sentence id(s) in the anchor dict are not in this "
                f"corpus: {unknown[:5]} ... (wrong --anchor file?)")
        for sid, m in self.meta.items():
            udg = self.ud.get(sid)
            if udg is None:
                continue
            n_meta = len(m.get("ud_tokens", {}))
            n_ud = len(udg["nodes"]) - 1  # minus the "0" root sentinel
            if n_meta != n_ud:
                warnings.append(
                    f"meta/conllu token-count mismatch for {sid}: "
                    f"meta={n_meta} conllu={n_ud} — stale meta? "
                    f"(delete {self.config.meta.name} to regenerate)")
        return warnings

    # ── read side ───────────────────────────────────────────────────────

    @property
    def sent_ids(self) -> list[str]:
        return list(self.meta.keys())

    def sentence_payload(self, sid: str) -> dict | None:
        """The ``GET /sentence/<id>`` response, or None for an unknown id.

        The per-variable view itself is :func:`core.sentence_view`, shared with
        the web app; this method only supplies it with what the store holds.
        """
        m = self.meta.get(sid)
        if m is None:
            return None
        with self._lock:
            sent_anchors = dict(self.anchors.get(sid, {}))
        ud_tokens = m.get("ud_tokens", {})
        return {
            "sentence": m.get("sentence", ""),
            "ud_tokens": ud_tokens,
            # Meta concepts are only a fallback: live Penman wins, so editing
            # the AMR file and restarting does not require deleting the meta.
            "vars": core.sentence_view(
                self.amr.get(sid, ""), ud_tokens, sent_anchors,
                fallback_vars={v: i.get("concept", "")
                               for v, i in m.get("vars", {}).items()}),
            "penman": self.amr.get(sid, ""),
        }

    def status(self) -> dict:
        """Per-sentence anchoring progress + corpus totals."""
        sentences: dict[str, dict] = {}
        totals = {"total_vars": 0, "excluded": 0, "anchored": 0, "unanchored": 0}
        with self._lock:
            anchors = {sid: dict(v) for sid, v in self.anchors.items()}
        for sid in self.sent_ids:
            row = core.sentence_counts(self.amr.get(sid, ""), anchors.get(sid, {}))
            sentences[sid] = row
            for k in totals:
                totals[k] += row[k]
        return {"sentences": sentences, "totals": totals}

    def snapshot(self) -> dict[str, dict[str, str]]:
        with self._lock:
            return {sid: dict(v) for sid, v in self.anchors.items()}

    # ── write side ──────────────────────────────────────────────────────

    def apply_patch(self, patch: dict[str, dict]) -> None:
        """Merge-patch ``{sid: {var: token_id|null}}``; null/"" deletes an anchor.

        Only the variables named in the patch change, so two tabs editing
        different sentences — or different variables — never clobber each other.
        """
        with self._lock:
            for sid, updates in patch.items():
                entry = dict(self.anchors.get(sid, {}))
                for var, uid in updates.items():
                    if uid is None or uid == "":
                        entry.pop(var, None)
                    else:
                        entry[var] = str(uid)
                self.anchors[sid] = entry
