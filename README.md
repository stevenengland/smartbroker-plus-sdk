# smartbroker-plus-api

Python SDK for the Smartbroker+ B2B API.

## Quick Start

### Development (devcontainer)

1. Open in VS Code
2. "Reopen in Container"
3. Ready — pre-commit hooks, linters, and tests are pre-configured

### Bare Metal

```bash
./tools/setup_bare_metal.sh
```

### Docker

```bash
./tools/build_docker_container.sh
docker compose -f docker/compose.yaml up
```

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
import httpx
from smartbroker_plus_api.auth.oauth import (
    OAuthClient,
    generate_code_verifier,
    generate_code_challenge,
)

# 1. Generate PKCE pair before starting the authorization flow
verifier = generate_code_verifier()
challenge = generate_code_challenge(verifier)
# → Send `challenge` as `code_challenge` in the authorization URL

# 2. After the user authorizes, exchange the code for tokens
client = OAuthClient(
    client=httpx.Client(),
    token_url="https://auth.example.com/.../token",
    client_id="your_client_id",
    client_secret="your_client_secret",
    # logout_url is derived from token_url by default;
    # pass explicitly if your IdP uses a different path
)
tokens = client.exchange_authorization_code(
    code="authorization_code_from_callback",
    redirect_uri="https://your-app.com/callback",
    code_verifier=verifier,
)

# 3. Get a valid access token (auto-refreshes if expired)
token = client.get_valid_access_token()

# 4. Manual refresh is also available
client.refresh_access_token()

# 5. Logout (revokes tokens and clears state)
client.logout()
```

An `AsyncOAuthClient` with the same interface is available for async code,
using `httpx.AsyncClient`.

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

## Post-Clone Checklist

Review and customize these files for your project:

- [ ] `CLAUDE.md` — Fill in Project Intention, Audience, Scope boundary
- [ ] `pyproject.toml` — Add dependencies; uncomment `[project.scripts]` if building a CLI
- [ ] `setup.cfg` — Add per-file-ignores for your modules as needed; uncomment Pydantic mypy plugin if using Pydantic
- [ ] `.env.example` — Define your project's secrets
- [ ] `docker/Dockerfile` — Uncomment your entrypoint pattern (CLI / service / one-shot)
- [ ] `docker/compose.yaml` — Uncomment volume mounts and command as needed
- [ ] `.vscode/launch.json` — Uncomment/add debug configurations
- [ ] `data/config/` — Add config templates if applicable (or remove if unused)
- [ ] `tools/setup_bare_metal.sh` — Uncomment `.env` templating if using secrets
- [ ] `requirements/constraints.txt` — Pin versions for your runtime dependencies

## Python Version

To change the Python version, update the base image tags in:
- `.devcontainer/Dockerfile` — `FROM mcr.microsoft.com/devcontainers/python:X.Y-bookworm`
- `docker/Dockerfile` — `FROM python:X.Y-slim`
- `pyproject.toml` — `requires-python = ">=X.Y"`
