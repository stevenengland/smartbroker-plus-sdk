"""E2E test infrastructure.

Fixture map (read this before adding a new e2e test):

* ``wiremock_container`` — session-scoped DockerContainer running
  WireMock, started once per test session.
* ``wiremock_base_url`` — function-scoped HTTP base URL of the running
  container with all stub mappings reset between tests.
* ``seeded_wiremock`` — same URL, with the default Smartbroker+ stubs
  (``stub_portfolios`` + ``stub_calculate_basic_order``) loaded.
* ``cli_runner`` — function-scoped callable returning
  ``subprocess.CompletedProcess``. Spawns the installed ``sbplus``
  console script with a pre-seeded token cache and the env vars the
  CLI needs to point at WireMock. The deliberately wider boundary
  (real packaging + entrypoint shim + env-var plumbing) is the reason
  the e2e ring uses subprocess instead of Typer's ``CliRunner``; for
  the in-process Typer boundary see ``tests/cli/``.

Tests in this directory are only collected when ``E2E_COLLECT=1`` is
set (see ``tests/conftest.py`` for the collection guard).

Usage:
    python ./tools/tests.py --short --e2e
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Iterator
from contextlib import suppress
from pathlib import Path

import httpx
import pytest
from testcontainers.core.container import DockerContainer
from testcontainers.core.waiting_utils import wait_for_logs

from tests.e2e._stubs import (
    stub_calculate_basic_order,
    stub_portfolios,
)
from tests._seeding import (
    CLIENT_ID,
    Seeder,
)

WIREMOCK_IMAGE = "wiremock/wiremock:3.13.0"
WIREMOCK_PORT = 8080
TEST_TOKEN = "e2e-fixture-token"
E2E_CLIENT_SECRET = "e2e-secret"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark every test under ``tests/e2e/`` with ``e2e`` + ``timeout(60)``."""
    for item in items:
        if "tests/e2e/" in str(item.fspath):
            item.add_marker(pytest.mark.e2e)
            item.add_marker(pytest.mark.timeout(60))


def _ensure_proxy_bypass() -> None:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        os.environ.pop(name, None)
    # Ryuk reaper requires a secondary TCP port that is often blocked inside
    # devcontainers; disable it so testcontainers can start containers at all.
    # Trade-off: a hard pytest crash leaks the WireMock container until the
    # next session-scoped fixture cleanup or a manual `docker container prune`.
    # Acceptable in CI (ephemeral runners) and devcontainers (developer-driven
    # cleanup); revisit if the suite ever runs on a long-lived shared host.
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")


def _container_ip(container: DockerContainer) -> str:
    # We deliberately bypass testcontainers' ``get_container_host_ip()`` /
    # ``get_exposed_port()`` API. Inside this devcontainer the container is
    # not reachable on the host bridge mapping; the standard helpers hand back
    # 0.0.0.0 / a host-only port that the test process cannot connect to. The
    # internal Docker network IP works because we share the same docker
    # daemon. Do not "simplify" this back to the standard testcontainers API
    # without re-running the e2e suite inside the devcontainer first.
    cid = str(container.get_wrapped_container().id)
    out = subprocess.run(
        [
            "docker",
            "inspect",
            "-f",
            "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
            cid,
        ],
        capture_output=True,
        text=True,
        check=True,
        encoding="utf-8",
        errors="replace",
    )
    return out.stdout.strip()


def _ensure_docker_reachable() -> None:
    _ensure_proxy_bypass()
    try:
        container = DockerContainer("hello-world")
        container.start()
    except (OSError, RuntimeError) as exc:
        pytest.skip(f"Docker not available; skipping E2E tests ({exc})")
    with suppress(OSError, RuntimeError):
        container.stop()


@pytest.fixture(scope="session")
def wiremock_container() -> Iterator[DockerContainer]:
    """Start a single WireMock container for the whole test session."""
    _ensure_docker_reachable()
    container = DockerContainer(WIREMOCK_IMAGE).with_exposed_ports(WIREMOCK_PORT)
    container.start()
    wait_for_logs(container, "verbose:", timeout=30)
    try:
        yield container
    finally:
        container.stop()


@pytest.fixture
def wiremock_base_url(wiremock_container: DockerContainer) -> str:
    """HTTP base URL for WireMock, reset before each test."""
    base = f"http://{_container_ip(wiremock_container)}:{WIREMOCK_PORT}"
    httpx.post(f"{base}/__admin/mappings/reset", timeout=5.0)
    httpx.post(f"{base}/__admin/requests/reset", timeout=5.0)
    return base


@pytest.fixture
def seeded_wiremock(wiremock_base_url: str) -> str:
    """WireMock URL with default Smartbroker+ stubs loaded."""
    stub_portfolios(wiremock_base_url)
    stub_calculate_basic_order(wiremock_base_url)
    return wiremock_base_url


@pytest.fixture
def cli_runner(
    seeded_wiremock: str,
    tmp_path: Path,
) -> Callable[..., subprocess.CompletedProcess[str]]:
    """Return a callable that runs the installed ``sbplus`` entry point.

    The credential is seeded with WireMock as its stored authorization
    server, as a login at a custom server leaves it: the CLI refreshes only
    there. ``SMARTBROKER_ENV`` and ``SMARTBROKER_AUTH_BASE_URL`` below name
    that same server, which the CLI accepts.
    """
    Seeder(tmp_path).custom_server(
        seeded_wiremock,
        base_url=seeded_wiremock,
        alias="wiremock",
        client_secret=E2E_CLIENT_SECRET,
        access_token=TEST_TOKEN,
        refresh_token=TEST_TOKEN,
    )

    def _run(
        *args: str, extra_env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ)
        for proxy_var in (
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "http_proxy",
            "https_proxy",
            "FORCE_COLOR",
        ):
            env.pop(proxy_var, None)
        env["NO_COLOR"] = "1"
        env["SMARTBROKER_ENV"] = "sand"
        env["SMARTBROKER_AUTH_BASE_URL"] = seeded_wiremock
        env["SMARTBROKER_CLIENT_SECRET"] = E2E_CLIENT_SECRET
        env["SMARTBROKER_CACHE_DIR"] = str(tmp_path)
        # SMARTBROKER_BASE_URL / SMARTBROKER_CLIENT_ID are the global
        # selectors that PRD old#397 (slice old#405) hard-rejects on the
        # non-login auth subcommands. They are still required by data
        # commands and by ``auth login`` to scaffold WireMock; scope
        # them to those commands so ``auth status / refresh / logout``
        # invocations do not trip ``reject_login_globals``.
        non_login_auth = (
            len(args) >= 2
            and args[0] == "auth"
            and args[1] in {"status", "refresh", "logout"}
        )
        if not non_login_auth:
            env["SMARTBROKER_BASE_URL"] = seeded_wiremock
            env["SMARTBROKER_CLIENT_ID"] = CLIENT_ID
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ["sbplus", *args],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            check=False,
            encoding="utf-8",
            errors="replace",
        )

    return _run
