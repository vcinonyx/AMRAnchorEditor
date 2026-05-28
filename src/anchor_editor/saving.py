"""
saving.py — SaveManager: versioned output files; inputs are never written.

Every save writes two files into the output folder:

    <stem>.fixed.<YYYYMMDD-HHMMSS>.json   one per editing session (the
                                          timestamp is fixed at server start,
                                          so repeated saves overwrite that
                                          session's file instead of
                                          proliferating hundreds of them)
    <stem>.fixed.latest.json              stable name for downstream tooling;
                                          a copy, not a symlink, so it
                                          survives being moved or archived

``<stem>`` is the loaded dict's name with any prior ``.fixed.*`` suffix
stripped, so resuming from a latest file keeps the original corpus stem rather
than growing ``.fixed.fixed.fixed``. The loaded dict itself is never written:
an annotation session cannot destroy the file it started from, and the
per-session files give a cheap undo history — earlier states stay on disk.

Writes are atomic (temp file in the same directory + ``os.replace``), so a
crash mid-save leaves the previous version intact rather than a truncated JSON.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path


class SaveManager:
    def __init__(self, out_dir: Path, anchor_path: Path,
                 session_ts: str | None = None):
        stem = anchor_path.name.split(".fixed.")[0]
        stem = stem[:-5] if stem.endswith(".json") else stem
        self.stem = stem
        self.out_dir = out_dir
        self.session_ts = session_ts or datetime.now().strftime("%Y%m%d-%H%M%S")
        self.session_file = out_dir / f"{stem}.fixed.{self.session_ts}.json"
        self.latest_file = out_dir / f"{stem}.fixed.latest.json"

    def save(self, anchors: dict) -> Path:
        payload = json.dumps(anchors, indent=2, ensure_ascii=False)
        for target in (self.session_file, self.latest_file):
            _atomic_write(target, payload)
        return self.session_file


def _atomic_write(target: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
