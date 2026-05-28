#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$SCRIPT_DIR/../docs/api_official/.env"
OUTPUT_MD="$SCRIPT_DIR/../docs/api_official/b2b_api_doc.md"
SWAGGER_DIR="$SCRIPT_DIR/../docs/api_official/swagger"
BASE_URL="https://api-docs.sand.paas.winning.wocio.de/b2b/"

# Same-host prefix every crawled page must live under.
SITE_ROOT="https://api-docs.sand.paas.winning.wocio.de"
SCHEME_HOST="$SITE_ROOT"
PATH_PREFIX="/b2b/"

# How deep to follow page → page links. 1 = index + the pages it links to.
MAX_DEPTH="${MAX_DEPTH:-1}"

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

# ── Require pandoc ────────────────────────────────────────────────────────────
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

mkdir -p "$SWAGGER_DIR"

# ── Helpers ───────────────────────────────────────────────────────────────────

# fetch_url <url> — authed GET, body to stdout. Returns curl's exit status so
# callers can warn-and-continue on a single failing page.
fetch_url() {
  curl -fsSL \
    --user "$USER:$PASS" \
    --compressed \
    -H "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8" \
    "$1"
}

# resolve_url <link> <page_url> — resolve a possibly-relative href against the
# page it was found on, echo an absolute URL.
resolve_url() {
  local link="$1" page="$2"
  case "$link" in
    http://*|https://*) echo "$link" ;;
    //*)                 echo "https:$link" ;;
    /*)                  echo "${SCHEME_HOST}${link}" ;;
    *)                   # relative to the page's directory
      local dir="${page%/*}"
      echo "${dir}/${link}" ;;
  esac
}

# strip_url_noise <url> — drop query/fragment.
strip_url_noise() { echo "${1%%[?#]*}"; }

# canonical_url <url> — drop query/fragment and map a directory URL ("…/b2b/")
# onto its index document so it dedupes against an explicit "…/index.html" link.
canonical_url() {
  local u
  u="$(strip_url_noise "$1")"
  [[ "$u" == */ ]] && u="${u}index.html"
  echo "$u"
}

# ── Crawl pages (BFS from index, bounded by MAX_DEPTH) ────────────────────────
echo "Crawling from $BASE_URL (max depth $MAX_DEPTH) ..."

declare -A VISITED=()       # url -> 1 once fetched
PAGES_ORDER=()              # discovered page URLs, in order
declare -A PAGE_HTML=()     # url -> fetched HTML (for md build + yaml scan)

frontier=("$BASE_URL")
depth=0

while ((${#frontier[@]} > 0)) && ((depth <= MAX_DEPTH)); do
  next_frontier=()
  for url in "${frontier[@]}"; do
    url="$(canonical_url "$url")"
    [[ -n "${VISITED[$url]:-}" ]] && continue

    if ! html="$(fetch_url "$url")"; then
      echo "  ✗  skip (fetch failed): $url" >&2
      VISITED[$url]=1
      continue
    fi

    VISITED[$url]=1
    PAGES_ORDER+=("$url")
    PAGE_HTML[$url]="$html"
    echo "  ✓  $url"

    # Extract same-host /b2b/ *.html links to feed the next level.
    while IFS= read -r link; do
      [[ -z "$link" ]] && continue
      abs="$(canonical_url "$(resolve_url "$link" "$url")")"
      # keep only pages under the docs root
      [[ "$abs" == "${SITE_ROOT}${PATH_PREFIX}"* ]] || continue
      [[ -n "${VISITED[$abs]:-}" ]] && continue
      next_frontier+=("$abs")
    done < <(
      printf '%s' "$html" \
        | grep -oiE 'href="[^"]*\.html[^"]*"' \
        | sed 's/href="//I; s/"$//'
    )
  done
  frontier=("${next_frontier[@]}")
  ((depth++)) || true
done

if ((${#PAGES_ORDER[@]} == 0)); then
  echo "ERROR: no pages fetched from $BASE_URL" >&2
  exit 1
fi

# ── Build the combined fat markdown page ──────────────────────────────────────
echo "Converting ${#PAGES_ORDER[@]} page(s) to Markdown ..."

TMP_MD="$(mktemp)"
trap 'rm -f "$TMP_MD"' EXIT

first=1
for url in "${PAGES_ORDER[@]}"; do
  md="$(printf '%s' "${PAGE_HTML[$url]}" | pandoc -f html -t gfm --wrap=none)"
  # Skip pages that render empty (e.g. JS-only Swagger UI shell); they are still
  # mined for yaml links below.
  if [[ -z "${md//[[:space:]]/}" ]]; then
    echo "  ·  (no textual content) $url"
    continue
  fi
  {
    # Section separator between pages, but not before the first one.
    ((first)) || printf '\n\n---\n\n'
    printf '<!-- source: %s -->\n\n' "$url"
    printf '%s\n' "$md"
  } >> "$TMP_MD"
  first=0
done

chmod 644 "$TMP_MD"
mv "$TMP_MD" "$OUTPUT_MD"
trap - EXIT
echo "Saved combined Markdown → $OUTPUT_MD"

# ── Scan ALL pages for .yaml documents and download them ──────────────────────
echo "Scanning all pages for .yaml documents ..."

# Match .yaml URLs in quoted contexts only — href="…" attributes and JS config
# strings (Swagger-UI lists specs as url:/urls:[{url:…}], not anchors). Anchoring
# on a leading quote deliberately excludes anchor *display text*: the vendor page
# labels its b2b-api-docs.yaml link "b2b-api-sandbox.yaml", and matching free text
# would invent a non-existent spec URL. Each token is resolved against the page it
# was found on, then deduped by full URL (order preserved).
declare -A YAML_SEEN=()
YAML_URLS=()
for url in "${PAGES_ORDER[@]}"; do
  while IFS= read -r raw; do
    [[ -z "$raw" ]] && continue
    abs="$(strip_url_noise "$(resolve_url "$raw" "$url")")"
    [[ -n "${YAML_SEEN[$abs]:-}" ]] && continue
    YAML_SEEN[$abs]=1
    YAML_URLS+=("$abs")
  done < <(
    printf '%s' "${PAGE_HTML[$url]}" \
      | grep -oE '["'"'"'][A-Za-z0-9._~:/?#@!$&+,;=%-]+\.yaml' \
      | sed -E 's/^.//'
  )
done

# Several candidate URLs can map to the same basename (e.g. an absolute
# attachment URL that works plus a bare relative reference that 404s). Download
# to a temp file and only move into place on success, so a later failing
# candidate never clobbers an already-saved file. First success per basename wins.
declare -A YAML_DONE=()
SAVED_YAML=()
FAILED_YAML=()
if ((${#YAML_URLS[@]} == 0)); then
  echo "No .yaml documents found across crawled pages."
else
  for full_url in "${YAML_URLS[@]}"; do
    filename="$(basename "$full_url")"
    [[ -n "${YAML_DONE[$filename]:-}" ]] && continue
    dest="$SWAGGER_DIR/$filename"
    tmp="$(mktemp)"
    echo "Downloading $full_url → $dest"
    if fetch_url "$full_url" > "$tmp" 2>/dev/null; then
      chmod 644 "$tmp"
      mv "$tmp" "$dest"
      YAML_DONE[$filename]=1
      SAVED_YAML+=("$filename")
      echo "  ✓  Saved $filename"
    else
      rm -f "$tmp"
      FAILED_YAML+=("$full_url")
      echo "  ✗  could not download $full_url (trying any other candidates)" >&2
    fi
  done
fi

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo "Done."
echo "  Combined Markdown : $OUTPUT_MD"
echo "  Pages crawled     : ${#PAGES_ORDER[@]}"
for url in "${PAGES_ORDER[@]}"; do echo "      - $url"; done
echo "  YAML files saved  : ${#SAVED_YAML[@]} → $SWAGGER_DIR/"
for f in "${SAVED_YAML[@]:-}"; do [[ -n "$f" ]] && echo "      - $f"; done
# Report only URLs whose basename was never obtained from any candidate.
unresolved=()
for u in "${FAILED_YAML[@]:-}"; do
  [[ -z "$u" ]] && continue
  [[ -n "${YAML_DONE[$(basename "$u")]:-}" ]] && continue
  unresolved+=("$u")
done
if ((${#unresolved[@]} > 0)); then
  echo "  YAML not retrieved: ${#unresolved[@]} (referenced but not downloadable)"
  for u in "${unresolved[@]}"; do echo "      - $u"; done
fi
