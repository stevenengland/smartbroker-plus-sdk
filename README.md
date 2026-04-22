# smartbroker-plus-api

[![Build](https://github.com/stevenengland/smartbroker-plus-api/actions/workflows/code_testing.yml/badge.svg)](https://github.com/stevenengland/smartbroker-plus-api/actions/workflows/code_testing.yml)
[![Python Versions](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/stevenengland/smartbroker-plus-api/pulls)

> *Typed Python SDK and CLI for the for the Smartbroker+ B2B API.*

> [!WARNING]
> **Alpha** — the public surface may still change. Unofficial project, not
> affiliated with Smartbroker+.

## Features

- **OAuth2 Authorization Code + PKCE helpers** — full RFC 7636 implementation; the SDK handles token exchange, refresh, and revocation.
- **Sync and async parity** — `SmartbrokerClient` and `AsyncSmartbrokerClient` expose identical resource surfaces.
- **Full B2B resource coverage** — orders, order modifications, portfolios, positions, account transactions, market state, tradeability, cost report, and profile.
- **2FA token header support** — automatic `X-2fa-Token` injection for order-modifying endpoints.
- **Typed end-to-end** — Pydantic v2 models throughout, ships `py.typed`.
- **RFC 9457 error mapping** — HTTP problem details mapped to a typed exception hierarchy.
- **Python 3.11+**

## Quick Start (sync)

```python
from smartbroker_plus_api import SmartbrokerClient, generate_code_verifier, generate_code_challenge

# 1. Generate PKCE pair before starting the authorization flow
verifier = generate_code_verifier()
challenge = generate_code_challenge(verifier)
# → Send `challenge` as `code_challenge` in the authorization URL

# 2. Create a client — it handles token exchange and refresh internally
client = SmartbrokerClient(
    base_url="https://api.smartbroker.de",
    token_url="https://auth.smartbroker.de/.../token",
    api_key="your_api_key",
    client_id="your_client_id",
    client_secret="your_client_secret",
)

# 3. Exchange the authorization code for tokens
tokens = client.exchange_authorization_code(
    code="authorization_code_from_callback",
    redirect_uri="https://your-app.com/callback",
    code_verifier=verifier,
)

# 4. Use resources
profile = client.profile.get_account_numbers()
print(profile.account_number)
```

## Quick Start (async)

```python
import asyncio
from smartbroker_plus_api import AsyncSmartbrokerClient, generate_code_verifier, generate_code_challenge

async def main() -> None:
    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)

    client = AsyncSmartbrokerClient(
        base_url="https://api.smartbroker.de",
        token_url="https://auth.smartbroker.de/.../token",
        api_key="your_api_key",
        client_id="your_client_id",
        client_secret="your_client_secret",
    )

    await client.exchange_authorization_code(
        code="authorization_code_from_callback",
        redirect_uri="https://your-app.com/callback",
        code_verifier=verifier,
    )

    profile = await client.profile.get_account_numbers()
    print(profile.account_number)

asyncio.run(main())
```

## Error Handling

All SDK errors extend `SmartbrokerApiError`:

```
SmartbrokerApiError
├── AuthenticationError       # HTTP 401 — invalid/expired credentials
├── AuthorizationError        # HTTP 403 — insufficient permissions
├── NotFoundError             # HTTP 404 — resource does not exist
├── ValidationError           # HTTP 400/412 — request validation failed
│   ├── OrderRejectedError    # messageKey: ORDER_REJECTED
│   ├── InsufficientBalanceError   # messageKey: INSUFFICIENT_BALANCE
│   └── BuyingPowerExceededError   # messageKey: BUYINGPOWER_EXCEEDED
├── ServerError               # HTTP 5xx — vendor server-side failure
├── TwoFactorError            # 2FA token flow failed (timeout, rejection)
└── RetryExhaustedError       # all retry attempts exhausted
```

```python
from smartbroker_plus_api.exceptions import SmartbrokerApiError, ValidationError

try:
    client.orders.create(...)
except ValidationError as e:
    print(f"Validation failed: {e}")
except SmartbrokerApiError as e:
    print(f"API error: {e}")
```

## CLI Quick Start

Install the package and run the CLI with `smartbroker`:

```bash
# 1. Set up the connection (or use env vars — see table below)
export SMARTBROKER_BASE_URL=https://api.smartbroker.de
export SMARTBROKER_AUTH_BASE_URL=https://auth.smartbroker.de/realms/myrealm
export SMARTBROKER_CLIENT_ID=my-client-id

# 2. Log in (opens the browser for PKCE flow)
smartbroker auth login

# 3. Check status and browse data
smartbroker auth status
smartbroker portfolios list
smartbroker orders list --portfolio <portfolioId>

# 4. Log out
smartbroker auth logout
```

Use `--output` (or `-o`) to change the format: `table` (default), `wide`, `detail`, `json`.

For terminal demo recordings see [docs/cast/](docs/cast/).

### Environment Variables

| Variable | Flag | Description |
|---|---|---|
| `SMARTBROKER_BASE_URL` | `--base-url` | API base URL |
| `SMARTBROKER_AUTH_BASE_URL` | `--auth-base-url` | Auth/IdP base URL (defaults to `--base-url`) |
| `SMARTBROKER_API_KEY` | `--api-key` | API key |
| `SMARTBROKER_CLIENT_ID` | `--client-id` | OAuth2 client ID |
| `SMARTBROKER_CLIENT_SECRET` | `--client-secret` | OAuth2 client secret |
| `SMARTBROKER_REDIRECT_URI` | `--redirect-uri` | OAuth2 redirect URI (default: `http://127.0.0.1:8765/callback`) |
| `SMARTBROKER_CACHE_DIR` | `--cache-dir` | Token cache directory |
| `SMARTBROKER_OUTPUT` | `--output` / `-o` | Default output format (`table`, `wide`, `detail`, `json`) |
| `SMARTBROKER_TIMEOUT` | `--timeout` | HTTP request timeout in seconds (default: 30) |

### Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | General error / unexpected exception |
| `2` | Authentication or authorization failure |
| `3` | Resource not found |
| `4` | Validation error |
| `5` | Server error |
| `6` | 2FA required |
| `7` | Retry limit exhausted |
| `130` | Interrupted (Ctrl-C) |

## Migration from pre-0.2 (`#41` rename)

The `smartbroker_plus_api.auth` sub-package was removed in 0.2.0. Update your imports:

```python
# Before (≤0.1.x)
from smartbroker_plus_api.auth import generate_code_verifier, generate_code_challenge
from smartbroker_plus_api.auth.exceptions import AuthenticationError

# After (≥0.2.0)
from smartbroker_plus_api import generate_code_verifier, generate_code_challenge
from smartbroker_plus_api.exceptions import AuthenticationError
```

## Troubleshooting

See [docs/troubleshooting.md](docs/troubleshooting.md) for common gotchas.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

## Development

See [docs/development.md](docs/development.md) for the full development guide.

