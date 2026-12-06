"""Shared CLI test fixtures.

The harness drives ``sbplus`` the way a user does: through the public
``python -m smartbroker_plus_sdk`` entry point with an argv, against an
on-disk cache directory and a fake network. Nothing below imports the CLI's
internal modules, so a test written on it pins behaviour, not wiring.

Fixtures, in the order a test usually needs them:

``sbplus``
    Run the CLI in-process: ``sbplus("-o", "json", "portfolios", "list")``
    returns a :class:`CliResult`. Requesting it also installs ``broker``,
    the browser guard, ``recorded_sleeps`` and ``logging_state``.
``seed``
    A :class:`tests._seeding.Seeder` writing into the per-test cache
    directory ``sbplus`` uses.
``broker``
    The :class:`tests._fake_broker.FakeBroker` every CLI HTTP request ends
    at. Fails the test at teardown if any request went unrouted or a
    route's ``answer=`` callable raised.
``serve``
    ``broker`` behind a seeded, logged-in sandbox credential: what a test
    of an API command starts from.
``browser``
    A :class:`tests._fake_browser.FakeBrowser` answering ``webbrowser.open``.
    Without it, a run that opens a browser fails the test (``browser_slot``
    records the refused URL).
``cache_dir``
    The per-test ``SMARTBROKER_CACHE_DIR``.
``recorded_sleeps``
    Makes ``time.sleep`` and ``asyncio.sleep`` return at once and records
    each delay, so the transport's retry backoff costs nothing.
``clock``
    A :class:`tests._fake_clock.FakeClock` standing in for ``time.monotonic``
    and ``time.sleep`` on every thread, for the login's offer delay and
    callback deadline.
``logging_state``
    Restores the tier loggers after each run, as a fresh process would
    start. A run applying the trace tier lifts the process-global body
    limit as well, so it goes through ``fresh_sbplus`` instead.
``fresh_sbplus``
    Run the CLI as a child process, ``python -m smartbroker_plus_sdk``,
    against ``broker`` over a loopback server: a
    :class:`tests.cli._fresh_sbplus.FreshSbplus`.
``session_end_warning``
    A context manager consuming the SDK's near-session-end WARNING, if one
    is logged.

Annotate fixtures with the classes in ``tests/cli/_harness.py``,
``tests/cli/_browser_slot.py``, ``tests/_fake_broker.py``,
``tests/_fake_browser.py`` and ``tests/_seeding.py``; never import from this
module.
"""

from __future__ import annotations

import logging
import time
import webbrowser
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, ContextManager

import httpx
import pytest
import typer
import typer.testing as typer_testing
from mockito import when

from tests._fake_broker import (
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._fake_clock import (
    FakeClock,
)
from tests._logging_state import (
    LoggingState,
)
from tests._logging_state import (
    logging_state as logging_state,
)
from tests._loopback_broker import (
    LoopbackBroker,
)
from tests._public_client import (
    recorded_sleeps as recorded_sleeps,
)
from tests._seeding import (
    Seeder,
)
from tests.cli._browser_slot import (
    BrowserSlot,
)
from tests.cli._fresh_sbplus import (
    FreshSbplus,
)
from tests.cli._harness import (
    CACHE_ENV,
    SESSION_EXPIRY_LOGGER,
    Sbplus,
)


@pytest.fixture()
def cache_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The per-test token cache directory, exported as ``SMARTBROKER_CACHE_DIR``.

    Overrides the session-wide directory the root conftest exports, so no
    credential seeded or written by one test is visible to the next.
    """
    directory = tmp_path / "sbplus-cache"
    monkeypatch.setenv(CACHE_ENV, str(directory))
    return directory


@pytest.fixture()
def seed(cache_dir: Path) -> Seeder:
    """Write credentials into the cache directory ``sbplus`` reads."""
    return Seeder(cache_dir)


@pytest.fixture()
def broker() -> Iterator[FakeBroker]:
    """The fake network every CLI request ends at; fails closed.

    The CLI's error handler turns any exception inside a command into an
    exit code, so an unrouted request or a raising answer would otherwise
    pass as a run that merely failed; :meth:`FakeBroker.verify` reports it.

    Stubs the third-party ``httpx.HTTPTransport`` constructor, which the
    CLI's client factory looks up at call time, so the CLI's own
    ``httpx.Client`` and logging transport run unchanged in front of it.
    """
    fake = FakeBroker()
    when(httpx).HTTPTransport(...).thenAnswer(
        lambda *args, **kwargs: httpx.MockTransport(fake)
    )
    yield fake
    fake.verify()


@pytest.fixture()
def serve(seed: Seeder, broker: FakeBroker) -> FakeBroker:
    """A logged-in sandbox credential, and the broker to route its answers on.

    A module that serves the same routes to every test overrides it,
    requesting ``serve`` itself and registering them on the broker.
    """
    seed.credential()
    return broker


@pytest.fixture()
def browser_slot() -> Iterator[BrowserSlot]:
    """Route ``webbrowser.open`` to the fake browser, or refuse it."""
    slot = BrowserSlot()
    when(webbrowser).open(...).thenAnswer(slot.open)
    yield slot
    assert not slot.refused, f"the CLI opened a browser unexpectedly: {slot.refused}"


@pytest.fixture()
def browser(browser_slot: BrowserSlot) -> Iterator[FakeBrowser]:
    """A browser that completes ``auth login`` by calling the listener back."""
    fake = FakeBrowser()
    browser_slot.browser = fake
    yield fake
    fake.join()


@pytest.fixture()
def clock(recorded_sleeps: list[float]) -> Iterator[FakeClock]:
    """Run ``time.monotonic`` and ``time.sleep`` on a virtual clock.

    Every thread's sleep advances the clock and returns at once; nothing
    else moves it but :meth:`FakeClock.advance`. Overrides ``recorded_sleeps``,
    which it is set up after. Sleeps held by :meth:`FakeClock.stop_at` are
    let go at teardown.
    """
    fake = FakeClock(time.monotonic())
    when(time).monotonic().thenAnswer(fake.monotonic)
    when(time).sleep(...).thenAnswer(fake.sleep)
    yield fake
    fake.release()


@pytest.fixture()
def session_end_warning(
    caplog: pytest.LogCaptureFixture,
) -> Callable[[], ContextManager[None]]:
    """Consume the SDK's near-session-end WARNING without asserting it.

    The SDK logs that record at most once per process per 24 hours for an
    end date, and a run's tests share one process, so only the first test
    to reach a given end sees it. The auth tests pin the record; a CLI test
    asserts its own stderr notice.

    Usage::

        with session_end_warning():
            result = sbplus("positions", "list")
    """

    @contextmanager
    def _consume() -> Generator[None, None, None]:
        with caplog.at_level(logging.WARNING, logger=SESSION_EXPIRY_LOGGER):
            yield

    return _consume


@pytest.fixture()
def sbplus(
    cache_dir: Path,
    broker: FakeBroker,
    browser_slot: BrowserSlot,
    recorded_sleeps: list[float],
    logging_state: LoggingState,
) -> Sbplus:
    """Run the CLI through its public entry point; see :class:`Sbplus`."""
    runner = Sbplus(cache_dir, logging_state)
    when(typer).get_text_stream(...).thenAnswer(runner.text_stream)
    when(typer_testing).make_input_stream(...).thenAnswer(runner.input_stream)
    return runner


@pytest.fixture()
def fresh_sbplus(cache_dir: Path, broker: FakeBroker) -> Iterator[FreshSbplus]:
    """Run the CLI in a child process; see :class:`FreshSbplus`.

    The child's requests reach ``broker`` over a loopback server, so routes
    and the teardown check work as they do for ``sbplus``.
    """
    with LoopbackBroker(broker) as server:
        yield FreshSbplus(cache_dir, server.base_url)
