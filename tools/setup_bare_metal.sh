#!/usr/bin/env bash
# smartbroker-plus-api — bare-metal setup script
# Creates a virtual environment, installs the package, and templates secrets.
#
# Usage:
#   ./tools/setup_bare_metal.sh     # venv created at <repo>/.venv
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

VENV_DIR="$PROJECT_DIR/.venv"
SECRETS_DIR="$PROJECT_DIR/data/secrets"
ENV_FILE="$PROJECT_DIR/.env"

echo "=== smartbroker-plus-api setup ==="
echo "  Project  : $PROJECT_DIR"
echo "  Venv     : $VENV_DIR"
echo "  Secrets  : $ENV_FILE"
echo "  Cache    : $SECRETS_DIR"
echo ""

# --- Virtual environment ------------------------------------------------------
if [ -d "$VENV_DIR" ]; then
    echo "[ok] Virtual environment already exists at $VENV_DIR"
else
    echo "[..] Creating virtual environment at $VENV_DIR ..."
    python3 -m venv "$VENV_DIR"
    echo "[ok] Virtual environment created."
fi

# --- Install package ----------------------------------------------------------
echo "[..] Installing smartbroker-plus-api into venv ..."
"$VENV_DIR/bin/pip" install --upgrade pip --quiet
"$VENV_DIR/bin/pip" install "$PROJECT_DIR" \
    -c "$PROJECT_DIR/requirements/constraints.txt" --quiet
echo "[ok] Package installed."

# --- Secrets template ---------------------------------------------------------
mkdir -p "$SECRETS_DIR"

# ── Uncomment if your project uses a .env file for secrets ──
# if [ -f "$ENV_FILE" ]; then
#     echo "[ok] Secrets file already exists at $ENV_FILE — skipping."
# else
#     cp "$PROJECT_DIR/.env.example" "$ENV_FILE"
#     chmod 600 "$ENV_FILE"
#     echo "[ok] Secrets template copied to $ENV_FILE"
#     echo "     >>> Fill in secrets before first use. <<<"
# fi

# --- Summary ------------------------------------------------------------------
BIN="$VENV_DIR/bin/smartbroker-plus-api"
echo ""
echo "=== Setup complete ==="
echo ""
echo "Binary location:"
echo "  $BIN"
echo ""
echo "Verify with:"
echo "  $BIN --help"
echo ""
echo "Cron example (every 5 minutes):"
echo "  */5 * * * * $BIN run >> /var/log/smartbroker-plus-api.log 2>&1"
