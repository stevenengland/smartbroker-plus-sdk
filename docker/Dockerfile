# Preferred — via Compose (builds automatically):
#   docker compose -f docker/compose.yaml up --build
#
# Manual build (context must be the project root):
#   docker build -f docker/Dockerfile -t smartbroker-plus-api .
FROM python:3.12-slim

ARG APP_VERSION=unknown
LABEL org.opencontainers.image.title="smartbroker-plus-api" \
      org.opencontainers.image.description="" \
      org.opencontainers.image.version="$APP_VERSION"

WORKDIR /app

# Dependencies first for layer caching (pyproject.toml declares them)
COPY pyproject.toml ./
COPY requirements/constraints.txt requirements/constraints.txt

# Stub package so pip resolves deps from pyproject.toml without source
RUN mkdir -p src/smartbroker_plus_api && \
    touch src/smartbroker_plus_api/__init__.py && \
    pip install --no-cache-dir -c requirements/constraints.txt .

COPY version.txt .

# Application source (changes most often → last for layer caching)
COPY setup.cfg ./
COPY src/ src/

RUN pip install --no-cache-dir --no-deps .

# Runtime dirs + non-root user
RUN mkdir -p data/config data/secrets data/state && \
    groupadd -g 10001 smartbroker && \
    useradd -u 10001 -g smartbroker -s /sbin/nologin smartbroker && \
    chown -R smartbroker:smartbroker data
# /app and /src stay root-owned: read-only for runtime user (security hardening)

USER smartbroker

# === Choose your entry point pattern ===

# CLI tool:
# ENTRYPOINT ["smartbroker-plus-api"]
# CMD ["--help"]

# Long-running service:
# CMD ["python", "-m", "smartbroker_plus_api"]

# One-shot script:
# CMD ["python", "-m", "my_project"]

#/
#└── app/                              ← WORKDIR (root-owned)
#    ├── src/                          ← package source (root-owned, read-only)
#    │   └── my_project/
#    ├── requirements/
#    │   └── constraints.txt           ← pinned versions (root-owned, read-only)
#    ├── data/                         ← runtime data (my_project-owned)
#    │   ├── config/                   ← mount config here
#    │   ├── secrets/                  ← writable
#    │   └── state/                    ← writable, optional
#    ├── pyproject.toml
#    ├── setup.cfg
#    └── version.txt
