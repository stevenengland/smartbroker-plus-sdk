#!/usr/bin/env bash
# Runs on the host before Docker Compose resolves the devcontainer stack.
#
# devcontainer.json lists docker-compose.override.yml, which is git-ignored so
# that personal volume mounts never reach a commit. On a fresh clone that file
# does not exist and Compose refuses to resolve the stack, so seed a neutral
# copy from the tracked example. This hook also fires on every subsequent
# start, so an existing override is left exactly as its owner wrote it.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
override="$SCRIPT_DIR/docker-compose.override.yml"

if [ ! -f "$override" ]; then
  cp "$SCRIPT_DIR/docker-compose.override.yml.example" "$override"
  echo "Seeded $(basename "$override") from the tracked example."
fi
