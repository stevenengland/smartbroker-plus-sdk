#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$SCRIPT_DIR/../docs/api_official/.env"
OUTPUT_MD="$SCRIPT_DIR/../docs/api_official/b2b_api_doc.md"
SWAGGER_DIR="$SCRIPT_DIR/../docs/api_official/swagger"
BASE_URL="https://api-docs.sand.paas.winning.wocio.de/b2b/"

# ── Load credentials ──────────────────────────────────────────────────────────
if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: .env file not found at $ENV_FILE" >&2
  exit 1
fi

# Source only USER and PASS; ignore any other vars to stay safe
USER=""
PASS=""
while IFS='=' read -r key value; do
  # Strip leading/trailing whitespace and inline comments
  key="${key#"${key%%[![:space:]]*}"}"
  key="${key%"${key##*[![:space:]]}"}"
  value="${value#"${value%%[![:space:]]*}"}"
  value="${value%"${value##*[![:space:]]}"}"
  value="${value%%#*}"          # strip inline comments
  value="${value%"${value##*[![:space:]]}"}"
  [[ "$key" == "USER" ]] && USER="$value"
  [[ "$key" == "PASS" ]] && PASS="$value"
done < <(grep -v '^[[:space:]]*#' "$ENV_FILE" | grep '=')

if [[ -z "$USER" || -z "$PASS" ]]; then
  echo "ERROR: USER or PASS not found in $ENV_FILE" >&2
  exit 1
fi

echo "Credentials loaded for user: $USER"

# ── Ensure output directories exist ──────────────────────────────────────────
mkdir -p "$SWAGGER_DIR"

# ── Fetch the HTML page ───────────────────────────────────────────────────────
echo "Fetching $BASE_URL ..."
HTML=$(curl -fsSL \
  --user "$USER:$PASS" \
  --compressed \
  -H "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8" \
  "$BASE_URL")

if [[ -z "$HTML" ]]; then
  echo "ERROR: Empty response from $BASE_URL" >&2
  exit 1
fi

# ── Convert HTML → Markdown ───────────────────────────────────────────────────
echo "Converting HTML to Markdown ..."

# Require pandoc — fail with install hint if missing
if ! command -v pandoc &>/dev/null; then
  echo "" >&2
  echo "ERROR: pandoc is not installed but is required to convert HTML to Markdown." >&2
  echo "" >&2
  echo "Install the pandoc binary ('pip install pandoc' does NOT work — it is a" >&2
  echo "Python wrapper only and does not provide the pandoc shell command):" >&2
  echo "" >&2
  echo "  Ubuntu/Debian : sudo apt-get install -y pandoc" >&2
  echo "  macOS         : brew install pandoc" >&2
  echo "  Fedora        : sudo dnf install pandoc" >&2
  echo "  Windows       : winget install --id JohnMacFarlane.Pandoc" >&2
  echo "  Any platform  : download installer from https://pandoc.org/installing.html" >&2
  echo "" >&2
  echo "After installation, re-run this script." >&2
  exit 1
fi

echo "$HTML" | pandoc -f html -t gfm --wrap=none -o "$OUTPUT_MD"
echo "Saved Markdown via pandoc → $OUTPUT_MD"


# ── Extract and download .yaml links ─────────────────────────────────────────
echo "Scanning for .yaml links ..."

# Collect all href values that end in .yaml (case-insensitive)
YAML_LINKS=$(echo "$HTML" \
  | grep -oiE 'href="[^"]*\.yaml[^"]*"' \
  | sed 's/href="//i; s/"$//')

if [[ -z "$YAML_LINKS" ]]; then
  echo "No .yaml links found on the page."
else
  echo "Found .yaml links:"
  echo "$YAML_LINKS"
  echo ""

  while IFS= read -r LINK; do
    [[ -z "$LINK" ]] && continue

    # Resolve relative URLs against the base URL
    if [[ "$LINK" == http* ]]; then
      FULL_URL="$LINK"
    else
      # Strip leading slash for urljoin-like behaviour
      BASE_NO_SLASH="${BASE_URL%/}"
      if [[ "$LINK" == /* ]]; then
        # Absolute path — prepend scheme+host
        SCHEME_HOST=$(echo "$BASE_URL" | grep -oE '^https?://[^/]+')
        FULL_URL="${SCHEME_HOST}${LINK}"
      else
        FULL_URL="${BASE_NO_SLASH}/${LINK}"
      fi
    fi

    # Derive filename from URL
    FILENAME=$(basename "$FULL_URL" | sed 's/[?#].*//')   # strip query/fragment
    DEST="$SWAGGER_DIR/$FILENAME"

    echo "Downloading $FULL_URL → $DEST"
    if curl -fsSL \
        --user "$USER:$PASS" \
        --compressed \
        -o "$DEST" \
        "$FULL_URL"; then
      echo "  ✓  Saved $FILENAME"
    else
      echo "  ✗  FAILED to download $FULL_URL" >&2
    fi
  done <<< "$YAML_LINKS"
fi

echo ""
echo "Done."
echo "  Markdown  : $OUTPUT_MD"
echo "  YAML files: $SWAGGER_DIR/"