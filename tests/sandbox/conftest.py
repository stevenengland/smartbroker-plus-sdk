from __future__ import annotations

import time
from pathlib import Path
import os
from typing import Generator

import httpx
import pytest

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk._auth._environments import (
    Environment,
    resolve as _resolve_endpoints,
)
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from tests.sandbox._token_source import (
    REFRESH_SKEW_SECONDS,
    load_sandbox_tokens,
    persist_refreshed,
)

_ENV_FILE = Path(__file__).parent.parent.parent / ".env.sandbox"
_ALLOW_NON_SAND_KEY = "SB_SANDBOX_ALLOW_NON_SAND"
_ALLOW_NON_SAND_VALUE = "yes-i-know"
_TIERS = frozenset({"reachability", "readonly", "mutating"})
_BOOTSTRAP_HINT = (
    "Run 'sbplus auth login --env=sand' or "
    "'python tests/sandbox/bootstrap_token.py' to bootstrap."
)

_reachability_failure: dict[str, str | None] = {"cause": None}

_env_absent = not _ENV_FILE.exists()
_sandbox_env: dict[str, str] = {}


def _read_env_file(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in path.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, _, val = stripped.partition("=")
        result[key.strip()] = val.strip()
    return result


if not _env_absent:
    _sandbox_env = _read_env_file(_ENV_FILE)
    for env_key, env_val in _sandbox_env.items():
        os.environ.setdefault(env_key, env_val)


def pytest_configure(config: pytest.Config) -> None:
    if _env_absent:
        return
    base_url = _sandbox_env.get("SB_SANDBOX_BASE_URL", "")
    if base_url and ".sand." not in base_url:
        allow = os.environ.get(_ALLOW_NON_SAND_KEY, "")
        if allow != _ALLOW_NON_SAND_VALUE:
            pytest.exit(
                f"Sandbox base URL does not contain '.sand.' ({base_url!r}). "
                f"Set {_ALLOW_NON_SAND_KEY}={_ALLOW_NON_SAND_VALUE} to bypass.",
                returncode=1,
            )


def _sandbox_tier(parts: tuple[str, ...]) -> str | None:
    if len(parts) >= 2 and parts[0] in _TIERS:
        return parts[0]
    return None


def _apply_sandbox_markers(item: pytest.Item, tier: str | None) -> None:
    if tier is not None:
        item.add_marker(getattr(pytest.mark, f"sandbox_{tier}"))
    if _env_absent:
        item.add_marker(pytest.mark.skip(reason="no .env.sandbox file"))
        return
    item.add_marker(pytest.mark.timeout(60))
    item.add_marker(
        pytest.mark.flaky(
            reruns=1,
            only_rerun=["ReadError", "ConnectError", "ReadTimeout"],
        )
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    sandbox_root = Path(__file__).parent
    for item in items:
        try:
            rel = Path(item.fspath).relative_to(sandbox_root)
        except ValueError:
            continue
        _apply_sandbox_markers(item, _sandbox_tier(rel.parts))


def pytest_runtest_makereport(item: pytest.Item, call: "pytest.CallInfo[None]") -> None:
    """Record a reachability failure so downstream tiers can skip instead of fail."""
    if call.when != "call" or call.excinfo is None:
        return
    if item.get_closest_marker("sandbox_reachability"):
        _reachability_failure["cause"] = item.name


def _reachability_skip_reason(request: pytest.FixtureRequest) -> str | None:
    """Return a skip reason when this test should propagate a reachability failure."""
    cause = _reachability_failure["cause"]
    if cause is None:
        return None
    if request.node.get_closest_marker(
        "sandbox_readonly"
    ) or request.node.get_closest_marker("sandbox_mutating"):
        return f"reachability failed: {cause}"
    return None


@pytest.fixture(autouse=True)
def skip_if_reachability_failed(request: pytest.FixtureRequest) -> None:
    """Skip sandbox_readonly / sandbox_mutating tests when reachability has failed."""
    reason = _reachability_skip_reason(request)
    if reason:
        pytest.skip(reason)


def _check_sandbox_credentials() -> tuple[str, str]:
    """Return (client_id, client_secret) or skip with a bootstrap hint if either is unset."""
    client_id = os.environ.get("SB_SANDBOX_CLIENT_ID", "")
    client_secret = os.environ.get("SB_SANDBOX_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        pytest.skip(
            "SB_SANDBOX_CLIENT_ID or SB_SANDBOX_CLIENT_SECRET not set. "
            + _BOOTSTRAP_HINT
        )
    return client_id, client_secret


@pytest.fixture(scope="session")
def sandbox_client() -> Generator[SmartbrokerClient, None, None]:
    """Session-scoped ``SmartbrokerClient`` seeded from the token cascade.

    Resolution order: ``SB_SANDBOX_ACCESS_TOKEN`` /
    ``SB_SANDBOX_REFRESH_TOKEN`` env vars → unified CLI cache (the same
    location ``sbplus auth login`` writes to) → skip. Tokens approaching
    expiry are refreshed before the client is yielded; refreshed values
    are written back to the source cache when one is present.
    """
    base_url = os.environ.get("SB_SANDBOX_BASE_URL", "")
    client_id, client_secret = _check_sandbox_credentials()

    sandbox_env = Environment(os.environ.get("SB_SANDBOX_ENV") or "sand")
    endpoints = _resolve_endpoints(
        sandbox_env,
        override_auth_base=os.environ.get("SB_SANDBOX_AUTH_BASE_URL") or None,
    )

    source = load_sandbox_tokens(base_url, client_id)
    if source is None:
        pytest.skip(f"Sandbox tokens unavailable. {_BOOTSTRAP_HINT}")

    httpx_client = httpx.Client(base_url=base_url)
    client = SmartbrokerClient(
        base_url=base_url,
        token_url=endpoints.token_url,
        client_id=client_id,
        client_secret=client_secret,
        httpx_client=httpx_client,
    )
    expires_in = max(source.cached.expires_at - time.time(), 0)
    client.set_credentials(
        access_token=source.cached.access_token,
        refresh_token=source.cached.refresh_token,
        expires_in=expires_in,
    )

    if source.cache is not None and source.cached.is_expired(
        safety_margin=REFRESH_SKEW_SECONDS,
    ):
        try:
            refreshed = client.refresh_access_token()
        except (SmartbrokerApiError, httpx.HTTPError) as exc:
            httpx_client.close()
            pytest.skip(f"Sandbox token refresh failed: {exc}. {_BOOTSTRAP_HINT}")
        persist_refreshed(
            source,
            access_token=refreshed.access_token,
            refresh_token=refreshed.refresh_token or source.cached.refresh_token,
            expires_in=refreshed.expires_in,
        )

    yield client
    httpx_client.close()


@pytest.fixture(scope="session")
def sandbox_portfolio_id(sandbox_client: SmartbrokerClient) -> str:
    """Session-scoped portfolio_id: env-override first, else first from portfolios list."""
    env_val = os.environ.get("SB_SANDBOX_PORTFOLIO_ID", "")
    if env_val:
        return env_val
    portfolios = sandbox_client.portfolios.get_portfolios()
    if not portfolios:
        pytest.skip("No portfolios found in sandbox account")
    return portfolios[0].id


@pytest.fixture(scope="session")
def sandbox_cash_account_id(sandbox_client: SmartbrokerClient) -> str:
    """Session-scoped cash settlement account ID from ``Portfolio.accounts[].accountId``."""
    env_val = os.environ.get("SB_SANDBOX_CASH_ACCOUNT_ID", "")
    if env_val:
        return env_val
    profile = sandbox_client.profile.get_account_numbers()
    if not profile.account_number:
        pytest.skip("No account number found in sandbox profile")
    return profile.account_number
