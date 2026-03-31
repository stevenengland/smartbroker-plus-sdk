#!/usr/bin/env bash
set -euo pipefail

python -m pip install -r requirements/dev.txt
python -m pip install -e . --no-deps
python -m pre_commit install

# ── Platform-specific (init_project.sh keeps only the relevant one) ──
# GitLab:
.devcontainer/install-glab.sh
# GitHub: gh is installed via devcontainer feature

.devcontainer/install-skills.sh
