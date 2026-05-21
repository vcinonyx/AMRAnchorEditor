"""
config.py — data-folder discovery and editor configuration.

Pure path logic: globbing and validation only, no file parsing and no heavy
imports. The rules below are the *data-folder contract* (docs/data-formats.md):

    *.amr.txt              exactly one required (else --amr)
    *.conllu               zero (generated) or one (else --ud)
    anchor_dict_meta.json  generated when missing
    anchor_dict*.json      the working dict; several candidates REFUSE and list
                           themselves rather than picking one — a silent pick
                           is how gold annotations get saved into an
                           auto-generated dict

Inputs are read-only. Saves go to ``--out-dir`` (the data folder by default)
as ``*.fixed.*.json``, which discovery explicitly excludes, so an output can
never be mistaken for an input on the next run.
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


def _pick_one(kind: str, found: list[Path], explicit: Path | None,
              flag: str, required: bool) -> Path | None:
    if explicit is not None:
        if not explicit.exists():
            raise ConfigError(f"{flag} does not exist: {explicit}")
        return explicit
    if len(found) == 1:
        return found[0]
    if not found:
        if required:
            raise ConfigError(f"No {kind} file found in the data folder; pass {flag} <path>.")
        return None
    listing = "\n".join(f"    {p}" for p in found)
    raise ConfigError(
        f"Ambiguous {kind}: {len(found)} candidates in the data folder — refusing to guess.\n"
        f"{listing}\n"
        f"Pass one explicitly, e.g.  {flag} {found[0]}"
    )


def resolve_config(
    data_dir: str | Path,
    *,
    out_dir: str | Path | None = None,
    amr: str | Path | None = None,
    ud: str | Path | None = None,
    meta: str | Path | None = None,
    anchor: str | Path | None = None,
    prefill: str = "none",
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    no_generate: bool = False,
    debug: bool = False,
) -> EditorConfig:
    """Resolve every path the editor needs, or raise :class:`ConfigError`.

    Explicit arguments always win over discovery. When no ``anchor`` is given
    and a previous session left a ``*.fixed.latest.json`` for the discovered
    dict, that file is loaded instead — restarting resumes the work in progress.
    """
    data_dir = Path(data_dir).expanduser().resolve()
    if not data_dir.is_dir():
        raise ConfigError(f"data dir does not exist or is not a directory: {data_dir}")
    out = Path(out_dir).expanduser().resolve() if out_dir else data_dir
    out.mkdir(parents=True, exist_ok=True)

    d = discover(data_dir, out)

    amr_path = _pick_one("AMR corpus (*.amr.txt)", d.amr, _opt_path(amr),
                         "--amr", required=True)
    ud_path = _pick_one("CoNLL-U (*.conllu)", d.ud, _opt_path(ud),
                        "--ud", required=False)
    anchor_path = _pick_one("anchor dict (anchor_dict*.json)", d.anchors,
                            _opt_path(anchor), "--anchor", required=False)

    if _opt_path(anchor) is None and anchor_path is not None:
        anchor_path = d.latest_fixed.get(anchor_path.stem, anchor_path)

    if prefill not in ("none", "levenshtein"):
        raise ConfigError(f"unknown prefill bootstrap {prefill!r} (none|levenshtein)")

    return EditorConfig(
        data_dir=data_dir, out_dir=out, amr=amr_path, ud=ud_path,
        meta=_opt_path(meta) or d.meta, anchor=anchor_path,
        prefill_bootstrap=prefill,
        host=host, port=port, no_generate=no_generate, debug=debug,
    )


def _opt_path(value) -> Path | None:
    return Path(value).expanduser().resolve() if value else None
