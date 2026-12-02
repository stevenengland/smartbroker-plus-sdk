"""Unit tests for the capture script's termination-signal handling.

A SIGTERM or SIGHUP is recorded, never raised from the handler: the run
stops at the next point between complete order flows, the order teardown
and the raw-directory removal always run to the end, and the entry point
exits with the shell's ``128 + signum`` status.
"""

from __future__ import annotations

import logging
import os
import signal
import sys
from collections.abc import Generator
from decimal import Decimal
from typing import Callable, cast

import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import SmartbrokerClient
from tests.sandbox import (
    _capture_session,
    _descriptor_driver,
    _readonly_capture,
    capture_responses,
)
from tests.sandbox._stop_request import StopRequest
from tests.sandbox.mutating._assets import MERCEDES_BENZ_GETTEX
from tests.sandbox.mutating._cleanup_registry import CleanupRegistry
from tests.sandbox.mutating._descriptors import (
    LimitDescriptor,
    MarketDescriptor,
    OrderDescriptor,
    QuoteDescriptor,
)
from tests.sandbox._guards import AboveSpot

_TERMINATION_SIGNAL_NAMES = [
    name for name in ("SIGTERM", "SIGHUP") if hasattr(signal, name)
]
_POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows does not deliver SIGTERM to itself"
)


@pytest.fixture
def stop_request() -> Generator[StopRequest, None, None]:
    """The script's stop request, cleared; every handler is put back after."""
    signums = [getattr(signal, name) for name in _TERMINATION_SIGNAL_NAMES]
    previous = {signum: signal.getsignal(signum) for signum in signums}
    for signum in signums:
        signal.signal(signum, signal.SIG_DFL)
    request = _capture_session._STOP_REQUEST
    request.signum = None
    yield request
    request.signum = None
    for signum, handler in previous.items():
        signal.signal(signum, handler)


def _deliver(signum: int) -> None:
    """Call the handler the script installed, as the interpreter would."""
    handler = signal.getsignal(signum)
    assert callable(handler)
    handler(signum, None)


def _descriptor(cls: type, direction: str, name: str) -> OrderDescriptor:
    return cast(
        OrderDescriptor,
        cls(name=name, direction=direction, units=1.0, asset=MERCEDES_BENZ_GETTEX),
    )


def test_importing_the_capture_script_installs_no_signal_handler() -> None:
    handlers = [
        signal.getsignal(getattr(signal, name)) for name in _TERMINATION_SIGNAL_NAMES
    ]
    owners = [getattr(handler, "__self__", None) for handler in handlers]
    assert [owner for owner in owners if isinstance(owner, StopRequest)] == []


@pytest.mark.parametrize("name", _TERMINATION_SIGNAL_NAMES)
def test_a_termination_signal_is_recorded_not_raised(
    stop_request: StopRequest, name: str
) -> None:
    # given
    signum = getattr(signal, name)
    stop_request.arm()

    # when — the handler returns, so whatever the run was doing continues
    _deliver(signum)

    # then
    with pytest.raises(SystemExit) as exc:
        stop_request.raise_if_requested()
    assert exc.value.code == 128 + signum


@_POSIX_ONLY
def test_a_real_sigterm_lets_the_interrupted_code_continue(
    stop_request: StopRequest,
) -> None:
    # given
    stop_request.arm()

    # when
    os.kill(os.getpid(), signal.SIGTERM)
    continued = True

    # then
    assert continued
    assert stop_request.exit_status(0) == 128 + signal.SIGTERM


def test_the_first_termination_signal_decides_the_exit_status(
    stop_request: StopRequest,
) -> None:
    # given
    stop_request.arm()
    first, *later = [getattr(signal, name) for name in _TERMINATION_SIGNAL_NAMES]

    # when
    _deliver(first)
    for signum in later + [first]:
        _deliver(signum)

    # then
    assert stop_request.exit_status(0) == 128 + first


def test_no_signal_keeps_the_run_status(stop_request: StopRequest) -> None:
    stop_request.arm()

    stop_request.raise_if_requested()

    assert stop_request.exit_status(1) == 1


@pytest.mark.parametrize("name", _TERMINATION_SIGNAL_NAMES)
def test_a_signal_ignored_at_start_stays_ignored(
    stop_request: StopRequest, name: str
) -> None:
    # given — the operator started the run under nohup
    signum = getattr(signal, name)
    signal.signal(signum, signal.SIG_IGN)

    # when
    stop_request.arm()

    # then
    assert signal.getsignal(signum) is signal.SIG_IGN


class TestStopBetweenOrderFlows:
    """The run stops only where no order or position is left half-handled."""

    def _drive(
        self,
        descriptors: list[OrderDescriptor],
        dispatched: list[str],
        during: Callable[[str], None],
    ) -> None:
        def _dispatch(
            _client: object,
            _portfolio_id: object,
            descriptor: OrderDescriptor,
            *_args: object,
        ) -> None:
            dispatched.append(descriptor.name)
            during(descriptor.name)

        when(_descriptor_driver)._dispatch_descriptor(...).thenAnswer(_dispatch)
        _descriptor_driver.drive_descriptors(
            cast(SmartbrokerClient, mock()),
            "P-MUT",
            [("bucket", "direction", d) for d in descriptors],
            cast(CleanupRegistry, mock()),
            _capture_session.CaptureSession(),
        )

    @pytest.mark.parametrize("filling", [MarketDescriptor, QuoteDescriptor])
    def test_a_stop_during_a_buy_waits_for_the_sell_that_closes_it(
        self, stop_request: StopRequest, filling: type
    ) -> None:
        # given — a SIGTERM lands while the filling BUY is in flight
        stop_request.arm()
        dispatched: list[str] = []
        buy = _descriptor(filling, "BUY", "buy")
        sell = _descriptor(filling, "SELL", "sell")
        resting_sell = LimitDescriptor(
            name="limit_sell",
            direction="SELL",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
            limit=AboveSpot(pct=Decimal("0.20")),
        )

        def _on_dispatch(name: str) -> None:
            if name == "buy":
                _deliver(signal.SIGTERM)

        # when
        with pytest.raises(SystemExit) as exc:
            self._drive([buy, sell, resting_sell], dispatched, _on_dispatch)

        # then — the closing SELL ran, the next flow did not
        assert dispatched == ["buy", "sell"]
        assert exc.value.code == 128 + signal.SIGTERM

    def test_a_stop_waits_for_the_current_flow_to_finish(
        self, stop_request: StopRequest
    ) -> None:
        # given
        stop_request.arm()
        dispatched: list[str] = []
        first = _descriptor(MarketDescriptor, "BUY", "first")
        second = _descriptor(MarketDescriptor, "BUY", "second")

        # when
        with pytest.raises(SystemExit):
            self._drive(
                [first, second], dispatched, lambda _name: _deliver(signal.SIGTERM)
            )

        # then
        assert dispatched == ["first"]

    def test_a_stop_before_the_readonly_surfaces_end_skips_the_rest(
        self, stop_request: StopRequest
    ) -> None:
        # given
        stop_request.arm()
        when(_readonly_capture).capture_readonly_v2_list(...).thenAnswer(
            lambda *_a, **_kw: _deliver(signal.SIGTERM)
        )
        when(_readonly_capture).capture_readonly_tradeability_turbo(...).thenReturn(
            None
        )

        # when
        with pytest.raises(SystemExit):
            _readonly_capture.capture_readonly_surfaces({})

        # then
        verify(_readonly_capture, times=0).capture_readonly_tradeability_turbo(...)


def test_a_signal_during_the_teardown_lets_every_step_finish(
    stop_request: StopRequest,
) -> None:
    # given — the run finished normally and its teardown has begun
    stop_request.arm()
    registry = mock(CleanupRegistry)
    httpx_client = mock()
    steps: list[str] = []

    def _cancel_all(*_args: object, **_kwargs: object) -> None:
        steps.append("cancel_all")
        _deliver(signal.SIGTERM)

    when(registry).cancel_all(...).thenAnswer(_cancel_all)
    when(registry).flatten_positions(...).thenAnswer(
        lambda *_a, **_kw: steps.append("flatten_positions")
    )
    when(registry).assert_drained(...).thenAnswer(
        lambda *_a, **_kw: steps.append("assert_drained")
    )
    when(httpx_client).close().thenReturn(None)

    # when
    capture_responses._teardown_capture_run(
        _capture_session.CaptureSession(),
        cast(CleanupRegistry, registry),
        cast(SmartbrokerClient, mock()),
        httpx_client,
    )

    # then
    assert steps == ["cancel_all", "flatten_positions", "assert_drained"]
    verify(httpx_client).close()


def test_the_entry_point_arms_the_handlers_and_exits_with_the_signal_status(
    stop_request: StopRequest,
) -> None:
    # given — a SIGTERM arrives after the last safe point, and the run completes
    during_run: list[object] = []

    def _run(*_args: object, **_kwargs: object) -> int:
        during_run.extend(
            signal.getsignal(getattr(signal, name))
            for name in _TERMINATION_SIGNAL_NAMES
        )
        _deliver(signal.SIGTERM)
        return 0

    when(logging).basicConfig(...).thenReturn(None)
    when(capture_responses)._run_from_env(...).thenAnswer(_run)

    # when
    exit_code = capture_responses.main()

    # then
    assert len(during_run) == len(_TERMINATION_SIGNAL_NAMES)
    assert set(during_run) == {stop_request.handle}
    assert exit_code == 128 + signal.SIGTERM


def test_the_entry_point_keeps_the_run_status_without_a_signal(
    stop_request: StopRequest,
) -> None:
    when(logging).basicConfig(...).thenReturn(None)
    when(capture_responses)._run_from_env(...).thenReturn(1)

    assert capture_responses.main() == 1
