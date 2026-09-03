from __future__ import annotations

import logging
import subprocess
from pathlib import Path
import os
from typing import Callable, Generator, Mapping

import pytest

from smartbroker_plus_sdk import SmartbrokerClient, TokenResponse
from smartbroker_plus_sdk import (
    Environment,
    resolve_environment,
)
from tests.sandbox._sandbox_client import (  # private-import-allow: test-suite-internal helper
    _build_seeded_client,
    _refresh_if_expired,
    build_mutating_client,
    install_two_factor_source,
    refresh_and_persist,
)
from tests.sandbox._run_id import (  # private-import-allow: test-suite-internal helper
    resolve_run_id,
)
from tests.sandbox._raw_probe import (  # private-import-allow: test-suite-internal helper
    RawGet,
    build_raw_get,
)
from tests.sandbox._token_source import (  # private-import-allow: test-suite-internal helper
    SandboxTokenSource,
    load_sandbox_tokens,
)
from tests.sandbox._venue import (  # private-import-allow: test-suite-internal helper
    VENUE_REFERENCE_EXCHANGE,
    VENUE_REFERENCE_ISIN,
    venue_is_open,
)
from tests.sandbox.mutating._cleanup_registry import (  # private-import-allow: test-suite-internal helper
    CleanupRegistry,
)

_ENV_FILE = Path(__file__).parent.parent.parent / ".env.sandbox"
_ALLOW_NON_SAND_KEY = "SB_SANDBOX_ALLOW_NON_SAND"
_ALLOW_NON_SAND_VALUE = "yes-i-know"
_TIERS = frozenset({"reachability", "readonly", "mutating"})
_BOOTSTRAP_HINT = (
    "Run 'sbplus auth login --env=sand' or "
    "'python tests/sandbox/bootstrap_token.py' to bootstrap."
)

_DEFAULT_TIMEOUT_S = 60
_MUTATING_TIMEOUT_S = 180

_reachability_failure: dict[str, str | None] = {"cause": None}

_env_absent = not _ENV_FILE.exists()
_sandbox_env: dict[str, str] = {}


def _read_env_file(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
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


def _tier_timeout(tier: str | None) -> int:
    """Return the per-test timeout budget for ``tier``.

    A mutating test drives a whole round trip — MARKET BUY, settle poll,
    resting place, cancel, flatten — and each leg can sit on a slow
    sandbox answer for as long as the client timeout allows. The
    read-only and reachability tiers issue single calls and keep the
    tighter budget.

    Args:
        tier: The sandbox tier the item belongs to, or ``None``.

    Returns:
        Seconds allowed for the test function body.
    """
    if tier == "mutating":
        return _MUTATING_TIMEOUT_S
    return _DEFAULT_TIMEOUT_S


def _apply_sandbox_markers(item: pytest.Item, tier: str | None) -> None:
    if tier is not None:
        item.add_marker(getattr(pytest.mark, f"sandbox_{tier}"))
    if _env_absent:
        item.add_marker(pytest.mark.skip(reason="no .env.sandbox file"))
        return
    item.add_marker(pytest.mark.timeout(_tier_timeout(tier), func_only=True))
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

    Delegates to :func:`tests.sandbox._run_id.resolve_run_id`, which the
    capture operator reads too — the run id has to mean the same thing
    to both consumers of the placement path.

    Args:
        env: Environment mapping to consult.

    Returns:
        The env value verbatim when present and non-empty, else
        ``uuid.uuid4().hex[:8]``.
    """
    return resolve_run_id(env)


def _log_run_id(value: str, log: logging.Logger) -> None:
    """Emit the canonical ``SB_SANDBOX_RUN_ID=<value>`` info line.

    Args:
        value: The resolved run id.
        log: Logger to write to.
    """
    log.info("SB_SANDBOX_RUN_ID=%s", value)


@pytest.fixture(scope="session")
def sandbox_session() -> (
    Generator[tuple[SmartbrokerClient, SandboxTokenSource], None, None]
):
    """Session-scoped client plus the token source it was seeded from.

    Resolution order: ``SB_SANDBOX_ACCESS_TOKEN`` /
    ``SB_SANDBOX_REFRESH_TOKEN`` env vars → unified CLI cache (the same
    location ``sbplus auth login`` writes to) → skip. Tokens approaching
    expiry are refreshed before the client is yielded; refreshed values
    are written back to the source cache when one is present.

    The source is yielded alongside the client so that any test needing
    to refresh does so through :func:`refresh_and_persist`, keeping the
    shared cache in step with the server's token rotation.
    """
    base_url = os.environ.get("SB_SANDBOX_BASE_URL", "")
    client_id, client_secret = _check_sandbox_credentials()

    sandbox_env = Environment(os.environ.get("SB_SANDBOX_ENV") or "sand")
    endpoints = resolve_environment(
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

    yield client, source
    httpx_client.close()


@pytest.fixture(scope="session")
def sandbox_client(
    sandbox_session: tuple[SmartbrokerClient, SandboxTokenSource],
) -> SmartbrokerClient:
    """Session-scoped ``SmartbrokerClient`` seeded from the token cascade."""
    return sandbox_session[0]


@pytest.fixture(scope="session")
def sandbox_refresh(
    sandbox_session: tuple[SmartbrokerClient, SandboxTokenSource],
) -> Callable[[], TokenResponse]:
    """Refresh the sandbox access token, persisting the rotated pair.

    Tests must refresh through this rather than calling
    ``refresh_access_token`` on the client: the server rotates the
    refresh token, and a rotation that is not written back to the shared
    cache leaves the next consumer replaying a dead credential.
    """
    client, source = sandbox_session

    def _refresh() -> TokenResponse:
        return refresh_and_persist(client, source, on_failure=pytest.fail)

    return _refresh


@pytest.fixture
def sandbox_raw_get(sandbox_client: SmartbrokerClient) -> RawGet:
    """Authenticated raw ``GET`` for vendor paths the SDK does not wrap yet.

    Reconnaissance probes share this rather than each building their own
    transport: base-URL lookup, bearer construction, timeout policy and the
    request itself live in :mod:`tests.sandbox._raw_probe`, so a probe owns
    only its endpoint path and its assertions. Skips when
    ``SB_SANDBOX_BASE_URL`` is unset.
    """
    base_url = os.environ.get("SB_SANDBOX_BASE_URL", "")
    if not base_url:
        pytest.skip("SB_SANDBOX_BASE_URL not set")
    return build_raw_get(base_url, sandbox_client.get_valid_access_token())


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
def sandbox_security_account_id(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> str:
    """Session-scoped securities account number for the sandbox portfolio.

    Resolves from ``SB_SANDBOX_SECURITY_ACCOUNT_ID`` first, else the first
    ``Portfolio.security_accounts[].account_number`` of the resolved
    portfolio. This is the depot/securities account — distinct from the
    cash settlement account exposed by ``sandbox_cash_account_id`` — and is
    the segment the V2 account-scoped order endpoints expect.
    """
    env_val = os.environ.get("SB_SANDBOX_SECURITY_ACCOUNT_ID", "")
    if env_val:
        return env_val
    for portfolio in sandbox_client.portfolios.get_portfolios():
        if portfolio.id == sandbox_portfolio_id:
            for account in portfolio.security_accounts:
                if account.account_number:
                    return account.account_number
    pytest.skip("No securities account number found for sandbox portfolio")


@pytest.fixture(scope="session")
def venue_open(sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str) -> bool:
    """Whether the reference venue is trading, read once per session.

    Probed against the reference equity on GETTEX; see
    :mod:`tests.sandbox._venue` for why the vendor's settlement date is
    the signal and why an inconclusive probe reads as open.
    """
    return venue_is_open(
        sandbox_client,
        portfolio_id=sandbox_portfolio_id,
        isin=VENUE_REFERENCE_ISIN,
        exchange=VENUE_REFERENCE_EXCHANGE,
    )


@pytest.fixture
def require_open_venue(venue_open: bool) -> None:
    """Skip a test that cannot run while the venue is shut.

    Requested by tests that need a live quote or an actual fill — the
    filling-model round trips and the resting-SELL brackets, which
    acquire their position with a filling BUY. Tests that only need a
    price to rest an order away from market do not use this; they take
    the last-price fallback instead.
    """
    if not venue_open:
        pytest.skip(
            f"{VENUE_REFERENCE_EXCHANGE} is not trading today: "
            "the vendor reports a later settlement date",
        )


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
    client_id, _client_secret = _check_sandbox_credentials()

    client, httpx_client = build_mutating_client(on_failure=pytest.fail)
    install_two_factor_source(client, base_url=base_url, client_id=client_id)

    yield client
    httpx_client.close()


@pytest.fixture(scope="session")
def cleanup_registry(
    request: pytest.FixtureRequest,
) -> Generator[CleanupRegistry, None, None]:
    """Track placed mutating-tier orders and cancel them on session teardown.

    The registry is yielded eagerly so tests can register each placed
    order (by id and number) on creation. On teardown the fixture lazily
    requests the mutating client and runs ``cancel_all`` +
    ``assert_drained``. When the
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
    registry.flatten_positions(client, logger)
    registry.assert_drained(client, logger)


def _build_sandbox_cli_env() -> dict[str, str]:
    env = dict(os.environ)
    # NO_COLOR alone still leaves rich emitting bold escapes, which would make
    # JSON output unparseable. The E2E CLI runner drops FORCE_COLOR for the
    # same reason.
    env.pop("FORCE_COLOR", None)
    env["NO_COLOR"] = "1"
    env["SMARTBROKER_BASE_URL"] = os.environ["SB_SANDBOX_BASE_URL"]
    env["SMARTBROKER_ENV"] = os.environ.get("SB_SANDBOX_ENV") or "sand"
    env["SMARTBROKER_CLIENT_ID"] = os.environ["SB_SANDBOX_CLIENT_ID"]
    env["SMARTBROKER_CLIENT_SECRET"] = os.environ["SB_SANDBOX_CLIENT_SECRET"]
    env["SMARTBROKER_API_KEY"] = os.environ.get("SB_SANDBOX_API_KEY", "")
    auth_override = os.environ.get("SB_SANDBOX_AUTH_BASE_URL", "")
    if auth_override:
        env["SMARTBROKER_AUTH_BASE_URL"] = auth_override
    return env


@pytest.fixture(scope="session")
def sandbox_cli_env() -> dict[str, str]:
    """The ``SB_SANDBOX_* -> SMARTBROKER_*`` environment an ``sbplus`` subprocess needs.

    One place to edit when a sandbox variable is renamed; the per-file copies
    scattered across this tier are expected to collapse into it.
    """
    return _build_sandbox_cli_env()


@pytest.fixture
def run_sandbox_cli(
    sandbox_cli_env: dict[str, str],
) -> Callable[..., "subprocess.CompletedProcess[str]"]:
    """Run ``sbplus`` against the sandbox and return the completed process."""

    def _run(*args: str) -> "subprocess.CompletedProcess[str]":
        return subprocess.run(
            ["sbplus", *args],
            capture_output=True,
            text=True,
            env=sandbox_cli_env,
            timeout=60,
            check=False,
            encoding="utf-8",
            errors="replace",
        )

    return _run
