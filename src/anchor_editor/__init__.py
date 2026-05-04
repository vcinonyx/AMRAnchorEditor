"""
Anchor Editor — a browser tool for anchoring AMR variables to UD tokens.

Given a folder with an AMR corpus, it produces (and lets a human correct) an
anchor dict::

    {sent_id: {amr_variable: ud_token_id}}
"""

__version__ = "0.1.0"
