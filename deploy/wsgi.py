"""WSGI entry point for gunicorn.

``anchor_editor.web.create_web_app`` is a factory, and the things that differ
between deployments — how big an upload to accept, how long `dot` may run —
are environment rather than code. This reads them once and hands gunicorn a
plain application object::

    gunicorn --workers 3 --bind 0.0.0.0:8000 wsgi:app

Unusually, the worker count here is a free choice. The app keeps no per-user
state of any kind: no session, no uploaded corpus, no file on disk. Every
request carries everything it needs, so any worker can answer any request. The
only per-worker state is a cache of rendered graphs keyed by a hash of their
input — more workers means a colder cache, never a wrong answer.

Environment (all optional, see anchor_editor.web.limits):

    AE_MAX_UPLOAD_MB     reject uploads larger than this          (8)
    AE_MAX_SENTENCES     reject corpora larger than this          (2000)
    AE_MAX_NODES         graphs bigger than this are not drawn    (300)
    AE_DOT_TIMEOUT       seconds one `dot` run may take           (5)
    AE_SVG_CACHE         rendered graphs kept per worker          (512)
    AE_RATE_PER_MINUTE   API requests per client per worker       (120)
"""

from anchor_editor.web import Limits, create_web_app

app = create_web_app(Limits.from_env())
