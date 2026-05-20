"""Session-scoped strict-log guard for the pytest suite.

The guard observes alongside ``caplog``. It attaches a custom handler to
the root logger at session start that records every emission at WARNING
or above with full context (logger name, level, message, test nodeid).
At each test's teardown it checks whether every record emitted during
that test was consumed — either inside a ``caplog.at_level(...)`` scope
or by an explicit ``caplog.records.clear()`` call (detected as the
record being absent from ``caplog`` at teardown). Unconsumed records
make the test fail with a per-record diagnostic identifying the
offending test nodeid, logger name, level, and message.

Tests carrying ``@pytest.mark.allow_logs`` are exempt. The marker is a
rarely-used escape hatch; review should push back on it.

The guard does not replace ``caplog``, does not touch logger
``propagate`` flags, and does not interfere with ``caplog``'s own
handler attachment.

Assumptions a future change must not silently break:

- **Serial execution within a worker.** The module-global ``_state``
  singleton holds the current nodeid and ``at_level`` depth for one
  test at a time. ``pytest-xdist`` is safe because its workers are
  separate processes, but two tests must never run concurrently in
  one process.
- **No in-test threads emitting WARNING+ records.** ``current_nodeid``
  and ``at_level_depth`` are plain (non-atomic) globals; a background
  thread logging during a test would attribute records to the wrong
  nodeid or misjudge the ``at_level`` scope.
- **Record identity by ``id()``.** ``_GuardRecord.record_id`` stores
  ``id(record)`` to match guard observations against ``caplog``'s
  records. This is sound only while the ``LogRecord`` objects stay
  alive — true within a single test's teardown, but a trap if the
  comparison is ever deferred past that point.
- **Session-long ``_state.records`` growth.** The list accumulates
  every WARNING+ emission for the whole session and is never trimmed;
  acceptable for current suite sizes but not free.
"""

from __future__ import annotations

import logging
from collections.abc import Generator
from contextlib import _GeneratorContextManager, contextmanager
from dataclasses import dataclass, field
from typing import Callable

import pytest

_AtLevelCallable = Callable[
    [int | str, str | None],
    _GeneratorContextManager[None, None, None],
]


@dataclass(frozen=True)
class _GuardRecord:
    """One observation captured by the strict-log handler."""

    nodeid: str
    logger_name: str
    level: int
    message: str
    at_level_active: bool
    record_id: int


@dataclass
class _GuardState:
    """Session-singleton state shared between the handler and the fixture."""

    records: list[_GuardRecord] = field(default_factory=list)
    current_nodeid: str | None = None
    at_level_depth: int = 0
    handler: logging.Handler | None = None


_state = _GuardState()


class _StrictLogHandler(logging.Handler):
    """Root-logger handler that snapshots every WARNING+ emission."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)

    def emit(self, record: logging.LogRecord) -> None:
        if _state.current_nodeid is None:
            return
        _state.records.append(
            _GuardRecord(
                nodeid=_state.current_nodeid,
                logger_name=record.name,
                level=record.levelno,
                message=record.getMessage(),
                at_level_active=_state.at_level_depth > 0,
                record_id=id(record),
            ),
        )


def install(config: pytest.Config) -> None:
    """Register the ``allow_logs`` marker and attach the root handler."""
    config.addinivalue_line(
        "markers",
        "allow_logs: exempt this test from the strict-log guard "
        "(escape hatch; prefer caplog.at_level or caplog.records.clear)",
    )
    if _state.handler is not None:
        return
    handler = _StrictLogHandler()
    logging.getLogger().addHandler(handler)
    _state.handler = handler


def uninstall() -> None:
    """Detach the root handler at session end."""
    if _state.handler is None:
        return
    logging.getLogger().removeHandler(_state.handler)
    _state.handler = None


@pytest.fixture(autouse=True)
def strict_log_guard(
    request: pytest.FixtureRequest,
    caplog: pytest.LogCaptureFixture,
) -> Generator[None, None, None]:
    """Per-test gate that fails when WARNING+ records go unconsumed."""
    nodeid = request.node.nodeid
    _state.current_nodeid = nodeid
    start_idx = len(_state.records)
    _state.at_level_depth = 0

    orig_at_level = caplog.at_level

    @contextmanager
    def wrapped_at_level(
        level: int | str,
        logger: str | None = None,
    ) -> Generator[None, None, None]:
        _state.at_level_depth += 1
        try:
            with orig_at_level(level, logger):
                yield
        finally:
            _state.at_level_depth -= 1

    setattr(caplog, "at_level", wrapped_at_level)

    try:
        yield
        _check_unconsumed(request, caplog, start_idx)
    finally:
        _reset_state(caplog, orig_at_level)


def _reset_state(
    caplog: pytest.LogCaptureFixture,
    orig_at_level: _AtLevelCallable,
) -> None:
    """Restore caplog patches and clear per-test state on the singleton."""
    setattr(caplog, "at_level", orig_at_level)
    _state.current_nodeid = None
    _state.at_level_depth = 0


def _check_unconsumed(
    request: pytest.FixtureRequest,
    caplog: pytest.LogCaptureFixture,
    start_idx: int,
) -> None:
    """Fail the test if any WARNING+ record was emitted without consumption."""
    if request.node.get_closest_marker("allow_logs") is not None:
        return
    unconsumed = _collect_unconsumed(caplog, start_idx)
    if unconsumed:
        pytest.fail(_format_diagnostic(unconsumed), pytrace=False)


def _collect_unconsumed(
    caplog: pytest.LogCaptureFixture,
    start_idx: int,
) -> list[_GuardRecord]:
    """Return guard records that were neither at_level-scoped nor cleared."""
    caplog_record_ids: set[int] = set()
    for phase in ("setup", "call", "teardown"):
        caplog_record_ids.update(id(r) for r in caplog.get_records(phase))
    return [
        rec
        for rec in _state.records[start_idx:]
        if not rec.at_level_active and rec.record_id in caplog_record_ids
    ]


def _format_diagnostic(unconsumed: list[_GuardRecord]) -> str:
    """Render the per-record failure message."""
    lines = ["strict-log guard: unconsumed WARNING+ records:"]
    for rec in unconsumed:
        level_name = logging.getLevelName(rec.level)
        lines.append(
            f"  - {rec.nodeid}: {rec.logger_name} [{level_name}] {rec.message}",
        )
    return "\n".join(lines)
