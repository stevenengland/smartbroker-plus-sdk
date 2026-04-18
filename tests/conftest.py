import os
from collections.abc import Generator

import pytest
from mockito import unstub as mockito_unstub

# ── E2E collection guard ──
# When E2E_COLLECT is not set, ignore the e2e/ directory so pytest
# does not try to import testcontainers at collection time.
if not os.environ.get("E2E_COLLECT"):
    collect_ignore_glob = ["e2e/*"]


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
