"""Shared fixtures for the transport tests.

Retry backoff is instant in every transport test, so a test whose claim is
"not retried" fails on its assertions rather than sleeping for real when a
replay regresses. A test that asserts on the delays requests
``recorded_sleeps`` by name and gets the same list.
"""

import pytest

from tests._public_client import (
    recorded_sleeps as recorded_sleeps,
)
from tests._logging_state import (
    logging_state as logging_state,
)


@pytest.fixture(autouse=True)
def instant_backoff(recorded_sleeps: list[float]) -> list[float]:
    """Apply ``recorded_sleeps`` to every transport test.

    Args:
        recorded_sleeps: The delays retry backoff asked for.

    Returns:
        The same list.
    """
    return recorded_sleeps
