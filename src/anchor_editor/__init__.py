"""
Anchor Editor — a browser tool for anchoring AMR variables to UD tokens.

Given a folder with an AMR corpus, it produces (and lets a human correct) an
anchor dict::

    {sent_id: {amr_variable: ud_token_id}}

Everything else is derived: a missing UD parse is produced with Stanza, the UI
metadata is built from that parse, and a blank or pre-filled anchor template is
created to start from. Inputs are never written; saves land in versioned
``*.fixed.*.json`` files.

Nothing runs at import, so the app is constructible from tests or from another
tool::

    from anchor_editor import resolve_config, prepare_data_dir, create_app

    config = prepare_data_dir(resolve_config("path/to/corpus"))
    app = create_app(config)                # a plain Flask app
"""

__version__ = "0.1.0"

from .config import ConfigError, EditorConfig, resolve_config
from .corpus import CorpusStore
from .generate import prepare_data_dir
from .levenshtein import levenshtein_anchor
from .saving import SaveManager
from .server import create_app

__all__ = [
    "ConfigError",
    "CorpusStore",
    "EditorConfig",
    "SaveManager",
    "__version__",
    "create_app",
    "levenshtein_anchor",
    "prepare_data_dir",
    "resolve_config",
]
