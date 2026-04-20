# smartbroker-plus-api

Python SDK for the Smartbroker+ B2B API.

## Quick Start

### Development (devcontainer)

1. Open in VS Code
2. "Reopen in Container"
3. Ready — pre-commit hooks, linters, and tests are pre-configured

## Development

```bash
python ./tools/checks.py              # Black + Flake8 + MyPy + Pyright
python ./tools/tests.py --short       # unit tests
python ./tools/tests.py --short --e2e # + E2E (requires Docker)
glab                                  # GitLab CLI (or: gh for GitHub)
```

See [docs/development.md](docs/development.md) for the full development guide.

## OAuth2 Authentication

> **Note:** This API is under active development and subject to change.

The SDK implements OAuth2 Authorization Code + PKCE (RFC 7636).
The consumer handles the browser redirect; the SDK picks up from the
authorization code onwards.

```python
from smartbroker_plus_api import SmartbrokerClient, generate_code_verifier, generate_code_challenge

# 1. Generate PKCE pair before starting the authorization flow
verifier = generate_code_verifier()
challenge = generate_code_challenge(verifier)
# → Send `challenge` as `code_challenge` in the authorization URL

# 2. Create a client - it handles token exchange internally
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

# 4. Manual refresh, token retrieval, and logout are also available
client.refresh_access_token()
token = client.get_valid_access_token()  # auto-refreshes if expired
client.logout()  # revokes tokens
```

## Client Usage

```python
from smartbroker_plus_api import SmartbrokerClient

client = SmartbrokerClient(
    base_url="https://api.smartbroker.de",
    token_url="https://auth.smartbroker.de/.../token",
    api_key="your_api_key",
    client_id="your_client_id",
    client_secret="your_client_secret",
)

# Verify API connectivity
client.health.check()

# Retrieve account numbers for the authenticated profile
profile = client.profile.get_account_numbers()
print(profile.account_number)
print(profile.custody_account_number)
```

An `AsyncSmartbrokerClient` is available for async code with the same resource surfaces.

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



Review and customize these files for your project:

- [ ] `CLAUDE.md` — Fill in Project Intention, Audience, Scope boundary
- [ ] `pyproject.toml` — Add dependencies
- [ ] `setup.cfg` — Add per-file-ignores for your modules as needed; uncomment Pydantic mypy plugin if using Pydantic
- [ ] `.env.example` — Define your project's secrets
- [ ] `.vscode/launch.json` — Uncomment/add debug configurations
- [ ] `data/config/` — Add config templates if applicable (or remove if unused)
- [ ] `requirements/constraints.txt` — Pin versions for your runtime dependencies

## Python Version

To change the Python version, update the base image tags in:
- `.devcontainer/Dockerfile` — `FROM mcr.microsoft.com/devcontainers/python:X.Y-bookworm`
- `pyproject.toml` — `requires-python = ">=X.Y"`
