"""
The stateless web application — the half of the tool that gets deployed.

    from anchor_editor.web import create_web_app, Limits
    app = create_web_app(Limits.from_env())

It shares the pure core (`amr_io`, `levenshtein`, `render`, `core`) with the
local CLI and shares nothing else: no config, no generation, no saving. The
visitor's corpus lives in their browser.
"""

from .app import create_web_app
from .limits import Limits

__all__ = ["Limits", "create_web_app"]
