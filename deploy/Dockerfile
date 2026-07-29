# Anchor Editor, web mode — the public, stateless half of the tool.
#
# Two stages and a short list of dependencies, because of what is deliberately
# absent: no Stanza (the visitor uploads a CoNLL-U), no AMR parser, no models,
# and no filesystem mode. The image needs Python, Flask, penman, Levenshtein
# and the `dot` binary. That is the whole runtime.
#
# Build and run from the repository root:
#
#   docker build -f deploy/Dockerfile -t anchor-editor .
#   docker run --rm -p 8000:8000 anchor-editor
#
# There is no volume, and nothing to back up: corpora and anchors live in the
# visitor's browser. A container can be replaced at any moment without losing
# anyone's work.

# ── build ──────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS build

WORKDIR /src
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install ".[deploy]"

# ── runtime ────────────────────────────────────────────────────────────────
FROM python:3.12-slim

# graphviz is a system package, not a Python one: the `dot` binary lays out
# both graphs. Without it the editor still works from the token strip, but
# every graph is a placeholder, so it is a hard dependency here.
RUN apt-get update \
 && apt-get install -y --no-install-recommends graphviz \
 && rm -rf /var/lib/apt/lists/*

COPY --from=build /install /usr/local
COPY deploy/wsgi.py /opt/anchor-editor/wsgi.py

# Nothing is ever written, so the process has no reason to own anything.
RUN useradd --create-home --uid 1000 anchor
USER anchor
WORKDIR /opt/anchor-editor
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
  CMD python -c "import urllib.request,sys; \
      sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz').status==200 else 1)"

# --workers is a real choice here, unlike in most of this family of apps: the
# process holds no per-user state, so requests are interchangeable. --timeout
# only has to cover one `dot` run (AE_DOT_TIMEOUT, 5s) plus an ingest.
# --max-requests recycles workers so the SVG cache cannot grow without bound.
CMD ["gunicorn", "--workers", "3", "--threads", "2", "--timeout", "30", \
     "--max-requests", "1000", "--max-requests-jitter", "100", \
     "--access-logfile", "-", "--bind", "0.0.0.0:8000", "wsgi:app"]
