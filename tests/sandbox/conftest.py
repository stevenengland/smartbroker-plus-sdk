from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path
import os
from typing import Callable, Generator, Mapping, NoReturn, Optional

import httpx
import pytest

from smartbroker_plus_sdk import FileTokenCache, SmartbrokerClient
from smartbroker_plus_sdk._auth._environments import (
    Environment,
    resolve as _resolve_endpoints,
)
from smartbroker_plus_sdk._auth._token_cache._path_resolver import resolve_cache_dir
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from tests.sandbox import bootstrap_token as _bootstrap_token
from tests.sandbox._token_source import (
    REFRESH_SKEW_SECONDS,
    SandboxTokenSource,
    load_sandbox_tokens,
    persist_refreshed,
)
from tests.sandbox._two_factor_source import (
    SandboxTwoFactorSource,
    load_sandbox_two_factor_token,
)
from tests.sandbox.mutating._cleanup_registry import CleanupRegistry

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
    item.add_marker(pytest.mark.timeout(60, func_only=True))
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


_MUTATING_PORTFOLIO_ID_ENV = "SB_SANDBOX_MUTATING_PORTFOLIO_ID"
_RUN_ID_ENV = "SB_SANDBOX_RUN_ID"


def _require_mutating_portfolio_id(env: Mapping[str, str]) -> str:
    """Return ``SB_SANDBOX_MUTATING_PORTFOLIO_ID`` or raise ``pytest.UsageError``.

    Sharing the value with the readonly tier is a valid configuration —
    no equality check is performed.

    Args:
        env: Environment mapping to consult.

    Returns:
        The portfolio id verbatim.

    Raises:
        pytest.UsageError: When the env var is missing or empty.
    """
    value = env.get(_MUTATING_PORTFOLIO_ID_ENV, "")
    if not value:
        raise pytest.UsageError(
            f"{_MUTATING_PORTFOLIO_ID_ENV} must be set for the mutating tier. "
            "Export it or add it to .env.sandbox."
        )
    return value


def _resolve_run_id(env: Mapping[str, str]) -> str:
    """Return ``SB_SANDBOX_RUN_ID`` or a freshly minted 8-char hex uuid.

    Args:
        env: Environment mapping to consult.

    Returns:
        The env value verbatim when present and non-empty, else
        ``uuid.uuid4().hex[:8]``.
    """
    value = env.get(_RUN_ID_ENV, "")
    if value:
        return value
    return uuid.uuid4().hex[:8]


def _log_run_id(value: str, log: logging.Logger) -> None:
    """Emit the canonical ``SB_SANDBOX_RUN_ID=<value>`` info line.

    Args:
        value: The resolved run id.
        log: Logger to write to.
    """
    log.info("SB_SANDBOX_RUN_ID=%s", value)


def _load_bearer_with_pkce_fallback(
    base_url: str,
    client_id: str,
    env: Optional[Mapping[str, str]] = None,
) -> SandboxTokenSource:
    """Resolve sandbox bearer tokens; fall back to PKCE on a hard miss.

    The fallback runs the same flow as ``sbplus auth login --env=sand``
    via :func:`tests.sandbox.bootstrap_token._run_from_env` in-process —
    no subprocess. After PKCE writes tokens to the unified cache,
    ``load_sandbox_tokens`` is re-invoked to pick them up.

    The PKCE flow opens a browser and waits for the redirect; the
    developer also approves a push notification on their enrolled
    device when prompted (verbatim: "Approve push notification on
    your enrolled device.").

    Args:
        base_url: Sandbox API base URL.
        client_id: OAuth2 client ID.
        env: Environment mapping forwarded to the loader; defaults
            to ``os.environ``.

    Returns:
        A :class:`SandboxTokenSource` carrying the loaded tokens.

    Raises:
        RuntimeError: When the cascade still has no tokens after the
            PKCE fallback.
    """
    source = load_sandbox_tokens(base_url, client_id, env=env)
    if source is not None:
        return source
    _bootstrap_token._run_from_env()
    source = load_sandbox_tokens(base_url, client_id, env=env)
    if source is None:
        raise RuntimeError(
            f"Sandbox tokens still unavailable after PKCE fallback. {_BOOTSTRAP_HINT}"
        )
    return source


def _build_seeded_client(
    *,
    base_url: str,
    token_url: str,
    client_id: str,
    client_secret: str,
    source: SandboxTokenSource,
) -> tuple[SmartbrokerClient, httpx.Client]:
    """Build a ``SmartbrokerClient`` seeded from ``source.cached``.

    Args:
        base_url: Sandbox API base URL.
        token_url: OAuth2 token endpoint.
        client_id: OAuth2 client ID.
        client_secret: OAuth2 client secret.
        source: Loaded sandbox token source.

    Returns:
        ``(client, httpx_client)``; the caller owns closing the
        ``httpx.Client`` on teardown or on failure.
    """
    httpx_client = httpx.Client(base_url=base_url)
    client = SmartbrokerClient(
        base_url=base_url,
        token_url=token_url,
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
    return client, httpx_client


def _refresh_if_expired(
    client: SmartbrokerClient,
    httpx_client: httpx.Client,
    source: SandboxTokenSource,
    *,
    on_failure: Callable[[str], NoReturn],
) -> None:
    """Refresh the access token when within the safety window.

    Args:
        client: The seeded ``SmartbrokerClient``.
        httpx_client: The underlying transport (closed on failure).
        source: The loaded sandbox token source.
        on_failure: Either :func:`pytest.skip` (sandbox_client) or
            :func:`pytest.fail` (sandbox_mutating_client) — invoked
            with a hint when the refresh raises.
    """
    if source.cache is None or not source.cached.is_expired(
        safety_margin=REFRESH_SKEW_SECONDS,
    ):
        return
    try:
        refreshed = client.refresh_access_token()
    except (SmartbrokerApiError, httpx.HTTPError) as exc:
        httpx_client.close()
        on_failure(f"Sandbox token refresh failed: {exc}. {_BOOTSTRAP_HINT}")
    persist_refreshed(
        source,
        access_token=refreshed.access_token,
        refresh_token=refreshed.refresh_token or source.cached.refresh_token,
        expires_in=refreshed.expires_in,
    )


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

    client, httpx_client = _build_seeded_client(
        base_url=base_url,
        token_url=endpoints.token_url,
        client_id=client_id,
        client_secret=client_secret,
        source=source,
    )
    _refresh_if_expired(client, httpx_client, source, on_failure=pytest.skip)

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


@pytest.fixture(scope="session")
def mutating_portfolio_id() -> str:
    """Session-scoped mutating-tier portfolio id.

    Resolves from ``SB_SANDBOX_MUTATING_PORTFOLIO_ID``. The value may
    equal the readonly tier's portfolio id — sharing is a valid
    configuration, not an error.
    """
    return _require_mutating_portfolio_id(os.environ)


@pytest.fixture(scope="session")
def sandbox_run_id() -> str:
    """Session-scoped run id; logged once at session start.

    Returns ``SB_SANDBOX_RUN_ID`` verbatim when set, else an 8-char hex
    uuid generated for this session. The canonical
    ``SB_SANDBOX_RUN_ID=<value>`` line is emitted at info level on the
    ``sandbox`` logger.
    """
    value = _resolve_run_id(os.environ)
    _log_run_id(value, logging.getLogger("sandbox"))
    return value


@pytest.fixture(scope="session")
def sandbox_mutating_client(
    request: pytest.FixtureRequest,
    mutating_portfolio_id: str,
) -> Generator[SmartbrokerClient, None, None]:
    """Session-scoped client for mutating-tier sandbox tests.

    Composes:
        1. Bearer load via :func:`_load_bearer_with_pkce_fallback` — the
           in-process PKCE fallback fires on a hard cache miss so the
           developer never needs to run a second command.
        2. 2FA load via
           :func:`tests.sandbox._two_factor_source.load_sandbox_two_factor_token`
           and installation on the client via
           :meth:`SmartbrokerClient.set_two_factor_source`.
        3. Echo of the run-id by depending on ``sandbox_run_id`` so the
           ``SB_SANDBOX_RUN_ID=<value>`` line lands at session start the
           first time the mutating tier is requested.

    Yields:
        A configured :class:`SmartbrokerClient` bound to the sandbox
        base URL.
    """
    request.getfixturevalue("sandbox_run_id")
    base_url = os.environ.get("SB_SANDBOX_BASE_URL", "")
    client_id, client_secret = _check_sandbox_credentials()

    sandbox_env = Environment(os.environ.get("SB_SANDBOX_ENV") or "sand")
    endpoints = _resolve_endpoints(
        sandbox_env,
        override_auth_base=os.environ.get("SB_SANDBOX_AUTH_BASE_URL") or None,
    )

    source = _load_bearer_with_pkce_fallback(base_url, client_id)

    client, httpx_client = _build_seeded_client(
        base_url=base_url,
        token_url=endpoints.token_url,
        client_id=client_id,
        client_secret=client_secret,
        source=source,
    )
    _refresh_if_expired(client, httpx_client, source, on_failure=pytest.fail)

    cache_dir = resolve_cache_dir()
    cache = FileTokenCache(cache_dir)
    cache_key = f"{base_url}|{client_id}"
    bearer_token = client.get_valid_access_token()
    two_factor_source: SandboxTwoFactorSource = load_sandbox_two_factor_token(
        cache=cache,
        mint_kwargs={
            "client": client.two_factor,
            "bearer_token": bearer_token,
        },
        cache_key=cache_key,
    )
    token_id = two_factor_source.cached.id
    client.set_two_factor_source(lambda _bearer: token_id)

    yield client
    httpx_client.close()


@pytest.fixture(scope="session")
def cleanup_registry(
    request: pytest.FixtureRequest,
) -> Generator[CleanupRegistry, None, None]:
    """Track placed mutating-tier orders and cancel them on session teardown.

    The registry is yielded eagerly so tests can register order ids on
    creation. On teardown the fixture lazily requests the mutating
    client and runs ``cancel_all`` + ``assert_drained``. When the
    mutating-tier prerequisites cannot be resolved (e.g. the env gate
    refuses, the client never came up) teardown logs the cause and
    skips the cancel pass — the original test failure stays surfaced.
    """
    try:
        portfolio_id = request.getfixturevalue("mutating_portfolio_id")
    except pytest.FixtureLookupError:
        portfolio_id = ""

    registry = CleanupRegistry(portfolio_id=portfolio_id)
    yield registry

    logger = logging.getLogger("sandbox.cleanup_registry")
    if not portfolio_id:
        logger.warning(
            "cleanup skipped: mutating_portfolio_id fixture not available",
        )
        return
    try:
        client = request.getfixturevalue("sandbox_mutating_client")
    except Exception as exc:
        logger.warning("cleanup skipped: mutating client unavailable: %s", exc)
        return
    registry.cancel_all(client, logger)
    registry.assert_drained(client, logger)
