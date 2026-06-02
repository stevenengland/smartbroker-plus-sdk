import os
from collections.abc import Generator

import pytest
from mockito import unstub as mockito_unstub

from tests._strict_log_guard import (  # private-import-allow: test-suite-internal helper
    install as _install_strict_log_guard,
)
from tests._strict_log_guard import (  # private-import-allow: test-suite-internal helper
    strict_log_guard as strict_log_guard,
)
from tests._strict_log_guard import (  # private-import-allow: test-suite-internal helper
    uninstall as _uninstall_strict_log_guard,
)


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
if _collect_ignore:
    collect_ignore_glob = _collect_ignore


@pytest.fixture(autouse=True)
def unstub() -> Generator[None, None, None]:
    """Auto-clear mockito stubs after every test."""
    yield
    mockito_unstub()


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
