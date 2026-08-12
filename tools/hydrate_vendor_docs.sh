#!/usr/bin/env bash
# Hydrates the vendor documentation mirror into docs/api_official/_vendor/.
#
# The vendor's own API documentation — the combined portal markdown, the
# swagger specs and the bruno collection — is not distributed with this
# repository. It lives in a separate private mirror and is checked out into
# a gitignored directory so that tooling can rely on a stable on-disk path.
#
# Usage:   SB_VENDOR_DOCS_REMOTE=<mirror-remote> ./tools/hydrate_vendor_docs.sh
#
# Required env vars:
#   SB_VENDOR_DOCS_REMOTE — git remote of the vendor documentation mirror

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="$SCRIPT_DIR/../docs/api_official/_vendor"

if [[ -z "${SB_VENDOR_DOCS_REMOTE:-}" ]]; then
  echo "ERROR: SB_VENDOR_DOCS_REMOTE is not set." >&2
  echo "" >&2
  echo "It must contain the git remote of the vendor documentation mirror," >&2
  echo "which is not distributed with this repository. Ask a maintainer for" >&2
  echo "access, then re-run:" >&2
  echo "" >&2
  echo "  SB_VENDOR_DOCS_REMOTE=<remote> ./tools/hydrate_vendor_docs.sh" >&2
  exit 1
fi

if [[ -d "$TARGET_DIR/.git" ]]; then
  echo "Updating vendor documentation in $TARGET_DIR ..."
  git -C "$TARGET_DIR" remote set-url origin "$SB_VENDOR_DOCS_REMOTE"
  git -C "$TARGET_DIR" fetch --quiet origin
  git -C "$TARGET_DIR" checkout --quiet main
  git -C "$TARGET_DIR" reset --hard --quiet origin/main
elif [[ -e "$TARGET_DIR" ]]; then
  echo "ERROR: $TARGET_DIR exists but is not a mirror checkout." >&2
  echo "Move it aside and re-run this script." >&2
  exit 1
else
  echo "Cloning vendor documentation into $TARGET_DIR ..."
  git clone --quiet "$SB_VENDOR_DOCS_REMOTE" "$TARGET_DIR"
fi

echo "Done. Vendor documentation is available under docs/api_official/_vendor/."
