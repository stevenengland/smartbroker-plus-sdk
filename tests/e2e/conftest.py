"""E2E test infrastructure.

This conftest provides fixtures for end-to-end tests using testcontainers.
Tests in this directory are only collected when E2E_COLLECT=1 is set
(see tests/conftest.py for the collection guard).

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

from tests.e2e._stubs import stub_calculate_basic_order, stub_portfolios
from tests.e2e._support import _FAKE_CLIENT_ID, seed_token_cache

WIREMOCK_IMAGE = "wiremock/wiremock:3.13.0"
WIREMOCK_PORT = 8080
TEST_TOKEN = "e2e-fixture-token"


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
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")


def _container_ip(container: DockerContainer) -> str:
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
    """Return a callable that runs the installed ``sbplus`` entry point."""
    seed_token_cache(tmp_path, seeded_wiremock, TEST_TOKEN)

    def _run(*args: str) -> subprocess.CompletedProcess[str]:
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
        env["SMARTBROKER_BASE_URL"] = seeded_wiremock
        env["SMARTBROKER_CLIENT_ID"] = _FAKE_CLIENT_ID
        env["SMARTBROKER_CLIENT_SECRET"] = "e2e-secret"
        env["SMARTBROKER_API_KEY"] = "e2e-api-key"
        env["SMARTBROKER_CACHE_DIR"] = str(tmp_path)
        return subprocess.run(
            ["sbplus", *args],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            check=False,
        )

    return _run
