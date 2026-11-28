#!/usr/bin/env bash
set -euo pipefail

# chowns the entire home directory recursively. Catches everything including future volumes
# Needed to ensure that vscode user has permissions to write to mounts from the compose files
sudo chown -R vscode:vscode /home/vscode/

# System packages that help agent tooling keep tool output small.
# ripgrep (rg) respects .gitignore by default; the `grep` tool in Copilot
# CLI / Claude Code uses it under the hood — installing it keeps `rg`
# available for direct shell use as well.
if ! command -v rg >/dev/null 2>&1; then
  sudo apt-get update -qq
  sudo apt-get install -y --no-install-recommends ripgrep
fi

python -m pip install -r requirements/dev.txt -c requirements/constraints.txt
python -m pip install -e . --no-deps
python -m pre_commit install

echo "Setup complete. To require a password for sudo, run:" .devcontainer/harden-sudo.sh
echo "Docker then needs a manual step after every container restart; see" .devcontainer/README.md
