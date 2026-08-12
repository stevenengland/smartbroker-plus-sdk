#!/usr/bin/env bash
# Refreshes a Keycloak access token using a refresh token.
#
# Usage:   ./refresh_keycloak_token.sh <refresh_token>
# Example: KEYCLOAK_CLIENT_ID="my-client" ./refresh_keycloak_token.sh "eyJhbGci..."
#
# Required env vars:
#   KEYCLOAK_CLIENT_ID     — your OAuth2 client ID
#
# Optional env vars:
#   KEYCLOAK_CLIENT_SECRET — client secret (required for confidential clients)
#   KEYCLOAK_TOKEN_URL     — override the token endpoint (default: sandbox)

set -euo pipefail

TOKEN_URL="${KEYCLOAK_TOKEN_URL:-https://auth.sand.paas.winning.wocio.de/realms/smartbroker/protocol/openid-connect/token}"
CLIENT_ID="${KEYCLOAK_CLIENT_ID:-}"
CLIENT_SECRET="${KEYCLOAK_CLIENT_SECRET:-}"

# ─── Args ─────────────────────────────────────────────────────────────────────
REFRESH_TOKEN="${1:-}"

if [[ -z "$REFRESH_TOKEN" ]]; then
  echo "Error: refresh_token is required as first argument." >&2
  echo "Usage: KEYCLOAK_CLIENT_ID=my-client $0 <refresh_token>" >&2
  exit 1
fi

if [[ -z "$CLIENT_ID" ]]; then
  echo "Error: KEYCLOAK_CLIENT_ID environment variable is not set." >&2
  exit 1
fi

# ─── Build request body ───────────────────────────────────────────────────────
CURL_ARGS=(
  --silent
  --show-error
  --request POST
  --header "Content-Type: application/x-www-form-urlencoded"
  --data-urlencode "grant_type=refresh_token"
  --data-urlencode "refresh_token=${REFRESH_TOKEN}"
  --data-urlencode "client_id=${CLIENT_ID}"
)

# Include client_secret if provided (confidential clients)
if [[ -n "$CLIENT_SECRET" ]]; then
  CURL_ARGS+=(--data-urlencode "client_secret=${CLIENT_SECRET}")
fi

CURL_ARGS+=(--write-out "\n%{http_code}" "$TOKEN_URL")

# ─── Request ──────────────────────────────────────────────────────────────────
echo "Refreshing Keycloak access token..." >&2
echo "Endpoint:  ${TOKEN_URL}" >&2
echo "Client ID: ${CLIENT_ID}" >&2

HTTP_RESPONSE=$(curl "${CURL_ARGS[@]}")

HTTP_BODY=$(echo "$HTTP_RESPONSE" | head -n -1)
HTTP_STATUS=$(echo "$HTTP_RESPONSE" | tail -n 1)

# ─── Handle response ──────────────────────────────────────────────────────────
case "$HTTP_STATUS" in
  200)
    echo "Token refreshed successfully (HTTP 200)." >&2
    if command -v jq &>/dev/null; then
      echo "$HTTP_BODY" | jq .
    else
      echo "$HTTP_BODY"
    fi

    # If sourced, export the new tokens as shell variables
    if [[ "${BASH_SOURCE[0]}" != "${0}" ]]; then
      ACCESS_TOKEN=$(echo "$HTTP_BODY" | grep -o '"access_token":"[^"]*"' | cut -d'"' -f4)
      NEW_REFRESH_TOKEN=$(echo "$HTTP_BODY" | grep -o '"refresh_token":"[^"]*"' | cut -d'"' -f4)
      export ACCESS_TOKEN
      export REFRESH_TOKEN="$NEW_REFRESH_TOKEN"
      echo "Exported: ACCESS_TOKEN and REFRESH_TOKEN" >&2
    fi
    ;;
  400)
    echo "Error: Bad request (HTTP 400). The refresh token may be expired or invalid." >&2
    echo "$HTTP_BODY" >&2
    exit 1
    ;;
  401)
    echo "Error: Unauthorized (HTTP 401). Check your client_id/client_secret." >&2
    echo "$HTTP_BODY" >&2
    exit 1
    ;;
  *)
    echo "Error: Unexpected HTTP status ${HTTP_STATUS}." >&2
    echo "$HTTP_BODY" >&2
    exit 1
    ;;
esac