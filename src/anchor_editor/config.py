"""
config.py — data-folder discovery.

Pure path logic: globbing only, no file parsing and no heavy imports. Given a
folder the tool works out which file is the corpus, which is the CoNLL-U parse,
and which JSON files are anchor dicts, so that the common case is

    anchor-editor path/to/corpus

with no flags at all.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

META_NAME = "anchor_dict_meta.json"
TEMPLATE_NAME = "anchor_dict_template.json"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5006


class ConfigError(Exception):
    """Raised with an actionable, user-facing message."""


@dataclass(frozen=True)
class EditorConfig:
    data_dir: Path
    out_dir: Path
    amr: Path
    ud: Path | None            # None -> generate.ensure_conllu will create it
    meta: Path | None          # None -> generate.ensure_meta will create it
    anchor: Path | None        # None -> generate.ensure_template will create it
    prefill_bootstrap: str = "none"   # "none" | "levenshtein" (fresh template only)
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    no_generate: bool = False
    debug: bool = False

    @property
    def label(self) -> str:
        """Short name for the corpus, shown in the UI title bar."""
        return self.data_dir.name


@dataclass(frozen=True)
class DiscoveryResult:
    amr: list[Path]
    ud: list[Path]
    meta: Path | None
    anchors: list[Path]
    latest_fixed: dict[str, Path]   # anchor stem -> its .fixed.latest.json


def discover(data_dir: Path, out_dir: Path | None = None) -> DiscoveryResult:
    """Glob the folders per the contract. Never raises; resolve_config judges.

    The AMR corpus is an input and is looked up in ``data_dir`` only. Derived
    artifacts (CoNLL-U, meta, anchor dicts) are looked up in both folders,
    because a previous run with the same ``--out-dir`` may have generated them
    there instead of next to a read-only corpus.
    """
    dirs = _unique_dirs(data_dir, out_dir)
    amr = sorted(data_dir.glob("*.amr.txt")) or sorted(
        p for p in data_dir.glob("*.txt") if _looks_like_amr(p))
    ud = _glob_all(dirs, "*.conllu")
    meta = next((d / META_NAME for d in dirs if (d / META_NAME).exists()), None)
    anchors = [
        p for p in _glob_all(dirs, "anchor_dict*.json")
        if not p.name.endswith("_meta.json")
        and ".fixed." not in p.name
    ]
    latest_fixed = {
        p.name.split(".fixed.")[0]: p
        for p in _glob_all(dirs, "*.fixed.latest.json")
    }
    return DiscoveryResult(amr=amr, ud=ud, meta=meta, anchors=anchors,
                           latest_fixed=latest_fixed)


def _unique_dirs(*dirs: Path | None) -> list[Path]:
    seen: dict[Path, None] = {}
    for d in dirs:
        if d is not None:
            seen.setdefault(d.resolve(), None)
    return list(seen)


def _glob_all(dirs: list[Path], pattern: str) -> list[Path]:
    """Sorted matches across dirs, first occurrence of each filename wins."""
    by_name: dict[str, Path] = {}
    for d in dirs:
        for p in sorted(d.glob(pattern)):
            by_name.setdefault(p.name, p)
    return [by_name[n] for n in sorted(by_name)]


def _looks_like_amr(path: Path) -> bool:
    """Cheap sniff for corpora named ``*.txt`` (e.g. pud_100_gold.txt)."""
    try:
        head = path.read_text(encoding="utf-8", errors="ignore")[:2000]
    except OSError:
        return False
    return "::snt" in head or "::id" in head


def _opt_path(value) -> Path | None:
    return Path(value).expanduser().resolve() if value else None
