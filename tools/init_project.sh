#!/usr/bin/env bash
# ── Project Template Init Script ──
# Run once after cloning the template repo. Replaces placeholder names,
# configures platform-specific tooling, and prints a review checklist.
#
# Usage:
#   ./tools/init_project.sh
#
# This script will self-delete after successful execution.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# ── Colors ──
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

print_step() { echo -e "${CYAN}  ✓${NC} $1"; }
print_warn() { echo -e "${YELLOW}  !${NC} $1"; }

# ── Helpers ──
ask() {
    local prompt="$1" default="$2" varname="$3"
    if [ -n "$default" ]; then
        read -rp "$prompt [$default]: " input
        eval "$varname=\"\${input:-$default}\""
    else
        read -rp "$prompt: " input
        eval "$varname=\"$input\""
    fi
}

ask_yn() {
    local prompt="$1" default="$2" varname="$3"
    read -rp "$prompt [$default]: " input
    input="${input:-$default}"
    if [[ "$input" =~ ^[Yy] ]]; then
        eval "$varname=true"
    else
        eval "$varname=false"
    fi
}

# ── Gather Inputs ──
echo ""
echo -e "${GREEN}=== Python Project Template Setup ===${NC}"
echo ""

ask "Project name (snake_case, e.g. my_cool_tool)" "my_project" PROJECT_SLUG
ask "Description" "" DESCRIPTION
ask "Python version" "3.12" PYTHON_VERSION
ask "Git platform (gitlab/github)" "gitlab" GIT_PLATFORM
ask "Coverage threshold (%)" "90" COV_THRESHOLD
ask "Max McCabe complexity (wemake default: 10)" "10" MAX_COMPLEXITY
ask "Max cognitive complexity (wemake default: 12)" "12" MAX_COGNITIVE

echo ""
echo "Optional VS Code extensions:"
ask_yn "  Mermaid chart (mermaidchart.vscode-mermaid-chart)?" "y" EXT_MERMAID

echo ""
echo "Data directories to create:"
ask_yn "  data/config/?" "y" DIR_CONFIG
ask_yn "  data/secrets/?" "y" DIR_SECRETS
ask_yn "  data/logs/?" "n" DIR_LOGS

# ── Derive values ──
# Hyphenated form for pyproject.toml name, Docker image, CLI entry point
PROJECT_HYPHEN="${PROJECT_SLUG//_/-}"
# Python min version floor (e.g., 3.12 → >=3.12)
PYTHON_FLOOR=">=${PYTHON_VERSION}"

echo ""
echo -e "${GREEN}=== Patching files ===${NC}"
echo ""

# ── File patching helper ──
# Replaces all occurrences of a pattern in a file.
patch_file() {
    local file="$1" old="$2" new="$3"
    if [ -f "$file" ]; then
        sed -i "s|${old}|${new}|g" "$file"
    fi
}

# ── Rename source directory ──
if [ "$PROJECT_SLUG" != "my_project" ] && [ -d "$PROJECT_DIR/src/my_project" ]; then
    mv "$PROJECT_DIR/src/my_project" "$PROJECT_DIR/src/$PROJECT_SLUG"
    print_step "src/my_project/ → src/$PROJECT_SLUG/"
fi

# ── Patch all template files ──
FILES_TO_PATCH=(
    "pyproject.toml"
    "setup.cfg"
    "README.md"
    "CLAUDE.md"
    ".env.example"
    "docker/Dockerfile"
    "docker/compose.yaml"
    "tools/build_docker_container.sh"
    "tools/setup_bare_metal.sh"
    ".vscode/settings.json"
    ".vscode/launch.json"
    ".devcontainer/devcontainer.json"
    ".devcontainer/Dockerfile"
    ".devcontainer/post-create.sh"
    ".dockerignore"
    ".gitignore"
    "docs/development.md"
    "tests/conftest.py"
    "tests/e2e/conftest.py"
)

for relpath in "${FILES_TO_PATCH[@]}"; do
    filepath="$PROJECT_DIR/$relpath"
    if [ -f "$filepath" ]; then
        # Replace slug (underscore form) — used in Python imports, dir names
        patch_file "$filepath" "my_project" "$PROJECT_SLUG"
        # Replace hyphenated form — used in pyproject name, Docker tags, CLI
        patch_file "$filepath" "my-project" "$PROJECT_HYPHEN"
        print_step "$relpath"
    fi
done

# ── Update __main__.py after rename ──
MAIN_PY="$PROJECT_DIR/src/$PROJECT_SLUG/__main__.py"
if [ -f "$MAIN_PY" ]; then
    patch_file "$MAIN_PY" "my_project" "$PROJECT_SLUG"
    patch_file "$MAIN_PY" "my-project" "$PROJECT_HYPHEN"
    print_step "src/$PROJECT_SLUG/__main__.py"
fi

# ── Python version patches ──
if [ "$PYTHON_VERSION" != "3.12" ]; then
    # Devcontainer Dockerfile
    patch_file "$PROJECT_DIR/.devcontainer/Dockerfile" \
        "python:3.12-bookworm" "python:${PYTHON_VERSION}-bookworm"
    # Production Dockerfile
    patch_file "$PROJECT_DIR/docker/Dockerfile" \
        "python:3.12-slim" "python:${PYTHON_VERSION}-slim"
    # pyproject.toml
    patch_file "$PROJECT_DIR/pyproject.toml" \
        '>=3.11' "$PYTHON_FLOOR"
    print_step "Python version → $PYTHON_VERSION"
fi

# ── Description ──
if [ -n "$DESCRIPTION" ]; then
    sed -i "s|^description = \"\"$|description = \"${DESCRIPTION}\"|" "$PROJECT_DIR/pyproject.toml"
    # Docker label
    sed -i "s|org.opencontainers.image.description=\"\"|org.opencontainers.image.description=\"${DESCRIPTION}\"|" \
        "$PROJECT_DIR/docker/Dockerfile"
    print_step "Description set"
fi

# ── Coverage threshold ──
if [ "$COV_THRESHOLD" != "90" ]; then
    patch_file "$PROJECT_DIR/setup.cfg" \
        "--cov-fail-under=90" "--cov-fail-under=$COV_THRESHOLD"
    print_step "Coverage threshold → ${COV_THRESHOLD}%"
fi

# ── Complexity limits ──
if [ "$MAX_COMPLEXITY" != "10" ]; then
    sed -i "s|^max-complexity = 10$|max-complexity = $MAX_COMPLEXITY|" "$PROJECT_DIR/setup.cfg"
    print_step "Max McCabe complexity → $MAX_COMPLEXITY"
fi
if [ "$MAX_COGNITIVE" != "12" ]; then
    sed -i "s|^max-cognitive-complexity = 12$|max-cognitive-complexity = $MAX_COGNITIVE|" "$PROJECT_DIR/setup.cfg"
    print_step "Max cognitive complexity → $MAX_COGNITIVE"
fi

# ── Git platform ──
if [ "$GIT_PLATFORM" = "github" ]; then
    # Swap extension in devcontainer.json
    sed -i '/"gitlab.gitlab-workflow"/d' "$PROJECT_DIR/.devcontainer/devcontainer.json"
    sed -i 's|// "github.vscode-pull-request-github"|"github.vscode-pull-request-github"|' \
        "$PROJECT_DIR/.devcontainer/devcontainer.json"

    # Remove glab install from post-create
    sed -i '/install-glab.sh/d' "$PROJECT_DIR/.devcontainer/post-create.sh"
    rm -f "$PROJECT_DIR/.devcontainer/install-glab.sh"

    # Swap CLI reference in CLAUDE.md
    sed -i 's|glab.*# GitLab CLI (or: gh for GitHub)|gh                                    # GitHub CLI|' \
        "$PROJECT_DIR/CLAUDE.md"
    sed -i 's|glab.*# GitLab CLI (or: gh for GitHub)|gh                                    # GitHub CLI|' \
        "$PROJECT_DIR/README.md"

    # Swap auto-approve in settings.json
    sed -i 's|"glab": true|"gh": true|' "$PROJECT_DIR/.vscode/settings.json"

    print_step "Git platform → GitHub"
else
    # Remove the commented GitHub extension line
    sed -i '/github.vscode-pull-request-github/d' "$PROJECT_DIR/.devcontainer/devcontainer.json"

    # Remove the "GitHub:" comment line
    sed -i '/# GitHub: gh is installed/d' "$PROJECT_DIR/.devcontainer/post-create.sh"

    print_step "Git platform → GitLab"
fi

# ── Optional extensions ──
if [ "$EXT_MERMAID" = "true" ]; then
    sed -i 's|// "mermaidchart.vscode-mermaid-chart"|"mermaidchart.vscode-mermaid-chart"|' \
        "$PROJECT_DIR/.devcontainer/devcontainer.json"
    print_step "Extension: Mermaid chart → enabled"
fi

# ── Data directories ──
if [ "$DIR_CONFIG" = "true" ]; then
    mkdir -p "$PROJECT_DIR/data/config"
    touch "$PROJECT_DIR/data/config/.gitkeep"
    print_step "data/config/ created"
else
    rm -rf "$PROJECT_DIR/data/config"
fi

if [ "$DIR_SECRETS" = "true" ]; then
    mkdir -p "$PROJECT_DIR/data/secrets"
    touch "$PROJECT_DIR/data/secrets/.gitkeep"
    print_step "data/secrets/ created"
else
    rm -rf "$PROJECT_DIR/data/secrets"
fi

if [ "$DIR_LOGS" = "true" ]; then
    mkdir -p "$PROJECT_DIR/data/logs"
    touch "$PROJECT_DIR/data/logs/.gitkeep"
    print_step "data/logs/ created"
fi

# Remove data/ entirely if nothing was selected
if [ "$DIR_CONFIG" = "false" ] && [ "$DIR_SECRETS" = "false" ] && [ "$DIR_LOGS" = "false" ]; then
    rm -rf "$PROJECT_DIR/data"
    print_warn "data/ directory removed (nothing selected)"
fi

# ── Recreate AGENTS.md symlink (in case CLAUDE.md was patched) ──
rm -f "$PROJECT_DIR/AGENTS.md"
ln -sf CLAUDE.md "$PROJECT_DIR/AGENTS.md"
print_step "AGENTS.md → CLAUDE.md (symlink)"

# ── Checklist ──
echo ""
echo -e "${GREEN}=== Review these files ===${NC}"
echo ""
echo "  [ ] CLAUDE.md           — Fill in Project Intention, Audience, Scope"
echo "  [ ] pyproject.toml      — Add dependencies; uncomment [project.scripts] if CLI"
echo "  [ ] setup.cfg           — Add per-file-ignores for your module names as needed"
echo "  [ ]                     — Uncomment Pydantic mypy plugin if using Pydantic"
echo "  [ ] .env.example        — Define your project's secrets"
echo "  [ ] docker/Dockerfile   — Uncomment your entrypoint pattern (CLI / service / script)"
echo "  [ ] docker/compose.yaml — Uncomment volume mounts and command"
echo "  [ ] .vscode/launch.json — Uncomment/add debug configurations"
echo "  [ ] tools/setup_bare_metal.sh — Uncomment .env templating if using secrets"
echo "  [ ] requirements/constraints.txt — Pin versions for your runtime dependencies"
echo ""

# ── Self-delete ──
read -rp "Remove this init script? [Y/n]: " REMOVE_SELF
REMOVE_SELF="${REMOVE_SELF:-Y}"
if [[ "$REMOVE_SELF" =~ ^[Yy] ]]; then
    rm -f "$0"
    print_step "Init script removed"
fi

echo ""
echo -e "${GREEN}=== Done. Happy coding! ===${NC}"
echo ""
