"""Allow ``python -m anchor_editor`` alongside the ``anchor-editor`` script."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
