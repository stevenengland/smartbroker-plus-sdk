"""Snapshot and restore the loggers a verbosity tier changes.

``SBP_LOG`` and ``-v`` attach a stderr handler and raise logger levels, a
test may flip ``propagate``, and a real process starts clean every time.
:class:`LoggingState` records all three for every logger
``docs/logging.md`` documents, plus the third-party ``httpx`` and
``httpcore`` loggers the trace tier lifts, and puts them back.

The wire dump's body limit is process-global too, and has no public reset;
it is not part of the snapshot. A test that applies the trace tier, which
lifts it, runs in a process of its own instead.
"""

from __future__ import annotations

import logging
from collections.abc import Generator

import pytest

_TIER_LOGGERS = (
    "smartbroker_plus_sdk",
    "smartbroker_plus_sdk._transport._http_transport",
    "smartbroker_plus_sdk._transport._logging_transport",
    "smartbroker_plus_sdk._transport._logging_transport_async",
    "smartbroker_plus_sdk._auth._token_cache._cache_file_lock",
    "httpx",
    "httpcore",
)


class LoggingState:
    """The level, handlers and propagation of every tier logger.

    Handlers are compared by identity, never by name.
    """

    def __init__(self) -> None:
        self._saved = {
            name: (
                logging.getLogger(name).level,
                list(logging.getLogger(name).handlers),
                logging.getLogger(name).propagate,
            )
            for name in _TIER_LOGGERS
        }

    def restore(self) -> None:
        """Put every tier logger back as it was at construction."""
        for name, (level, handlers, propagate) in self._saved.items():
            logger = logging.getLogger(name)
            for handler in list(logger.handlers):
                if handler not in handlers:
                    logger.removeHandler(handler)
            for handler in handlers:
                if handler not in logger.handlers:
                    logger.addHandler(handler)
            logger.setLevel(level)
            logger.propagate = propagate


@pytest.fixture
def logging_state() -> Generator[LoggingState]:
    """Start and end the test with the tier loggers as found.

    Import it into a conftest to use it.

    Yields:
        The snapshot, for a harness that restores it after every run.
    """
    state = LoggingState()
    yield state
    state.restore()
