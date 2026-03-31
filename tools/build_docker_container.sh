#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
DOCKER_DIR="$PROJECT_ROOT/docker"

VERSION="$(cat "$PROJECT_ROOT/version.txt" | tr -d '[:space:]')"
TAG="smartbroker-plus-api"

# ── Parse flags ─────────────────────────────────────────────
NO_TAR=false
for arg in "$@"; do
  case "$arg" in
    --no-tar) NO_TAR=true ;;
    *) echo "Unknown flag: $arg" >&2; exit 1 ;;
  esac
done

# ── Build ───────────────────────────────────────────────────
echo "Building $TAG:$VERSION ..."
docker build \
  --build-arg http_proxy="${http_proxy:-}" \
  --build-arg https_proxy="${https_proxy:-}" \
  --build-arg no_proxy="${no_proxy:-}" \
  --build-arg APP_VERSION="$VERSION" \
  -t "$TAG:$VERSION" \
  -t "$TAG:latest" \
  -f "$DOCKER_DIR/Dockerfile" \
  "$PROJECT_ROOT"

# ── Export ──────────────────────────────────────────────────
if [ "$NO_TAR" = true ]; then
  echo "Done – $TAG:$VERSION (tar skipped)"
else
  echo "Saving $TAG:latest to $DOCKER_DIR/${TAG}.tar.gz ..."
  docker save "$TAG:latest" | gzip > "$DOCKER_DIR/${TAG}.tar.gz"
  echo "Done – $DOCKER_DIR/${TAG}.tar.gz (version $VERSION)"
fi
