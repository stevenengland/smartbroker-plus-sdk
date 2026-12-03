import os
from collections.abc import Generator
from pathlib import Path

import pytest
from mockito import unstub as mockito_unstub

from tests._colour_forcing import COLOUR_FORCING_ENV
from tests._strict_log_guard import (
    install as _install_strict_log_guard,
)
from tests._strict_log_guard import (
    strict_log_guard as strict_log_guard,
)
from tests._strict_log_guard import (
    uninstall as _uninstall_strict_log_guard,
)

_CACHE_DIR_ENV = "SMARTBROKER_CACHE_DIR"


def pytest_configure(config: pytest.Config) -> None:
    """Install the strict-log guard handler and register markers."""
    _install_strict_log_guard(config)


def pytest_unconfigure() -> None:
    """Detach the strict-log guard handler at session end."""
    _uninstall_strict_log_guard()


# ── collection guards ──
_collect_ignore: list[str] = []
if not os.environ.get("E2E_COLLECT"):
    _collect_ignore.append("e2e/*")
if not os.environ.get("SANDBOX_COLLECT"):
    _collect_ignore.append("sandbox/*")
if not os.environ.get("ARTIFACT_COLLECT"):
    _collect_ignore.append("artifacts/*")
if _collect_ignore:
    collect_ignore_glob = _collect_ignore


@pytest.fixture(autouse=True)
def unstub() -> Generator[None, None, None]:
    """Auto-clear mockito stubs after every test."""
    yield
    mockito_unstub()


@pytest.fixture(autouse=True)
def unforced_colour(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run every test without the CI runner's colour forcing.

    CI exports ``FORCE_COLOR`` and Actions sets ``GITHUB_ACTIONS``, and a
    Rich console or a child ``sbplus`` built under either styles its output
    even on a pipe. A test that expects plain text would then pass locally
    and fail only in CI. Tests about colour set what they need themselves.
    """
    for name in COLOUR_FORCING_ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(scope="session")
def throwaway_cache_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One session-wide directory standing in for the user's token cache."""
    return tmp_path_factory.mktemp("token-cache")


@pytest.fixture(autouse=True)
def isolate_token_cache(
    request: pytest.FixtureRequest,
    throwaway_cache_dir: Path,
) -> Generator[None, None, None]:
    """Point the SDK token cache at a throwaway directory.

    Tests that drive a real CLI code path can persist a session on the way
    out, and the SDK resolves that store from the environment — which
    without this guard is the developer's own cache, the same one
    ``sbplus auth login`` writes to.

    The sandbox and e2e tiers are exempt: they authenticate against live
    services and deliberately share the CLI's cache.
    """
    parts = request.node.path.parts
    if "sandbox" in parts or "e2e" in parts:
        yield
        return
    old = os.environ.get(_CACHE_DIR_ENV)
    os.environ[_CACHE_DIR_ENV] = str(throwaway_cache_dir)
    yield
    if old is None:
        os.environ.pop(_CACHE_DIR_ENV, None)
    else:
        os.environ[_CACHE_DIR_ENV] = old


@pytest.fixture(autouse=True)
def clean_e2e_env() -> Generator[None, None, None]:
    """Ensure E2E_COLLECT is cleared before/after each test."""
    old = os.environ.pop("E2E_COLLECT", None)
    yield
    os.environ.pop("E2E_COLLECT", None)
    if old is not None:
        os.environ["E2E_COLLECT"] = old


@pytest.fixture(autouse=True)
def clean_sandbox_env() -> Generator[None, None, None]:
    """Ensure SANDBOX_COLLECT is cleared before/after each test."""
    old = os.environ.pop("SANDBOX_COLLECT", None)
    yield
    os.environ.pop("SANDBOX_COLLECT", None)
    if old is not None:
        os.environ["SANDBOX_COLLECT"] = old
