"""Drive the capture manifest's order descriptors against the sandbox.

Each descriptor runs resolve, calculate and place, then either settles
(filling models), or reads modification properties and cancels inline
(resting models). Resting SELL descriptors self-bracket. A failing
descriptor is recorded on the session and never aborts the run.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable, Optional, Sequence, cast

from pydantic import ValidationError

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import NotFoundError
from smartbroker_plus_sdk import trading
from smartbroker_plus_sdk.exceptions import (
    InvalidLimitStepError,
    SmartbrokerApiError,
    StopLimitTooLowError,
)
from ._capture_manifest import CaptureEntry
from ._capture_session import (
    _ENV_CAPTURE_DIR,
    _STOP_REQUEST,
    CaptureSession,
    DescriptorFailure,
    Stage,
)
from ._guards import SpotResolutionError, resolve_spot
from .mutating._bracketing import RestingSellDescriptor, bracket_resting_sell
from .mutating._round_trip import submit_with_retry
from .mutating._cleanup_registry import CleanupRegistry
from .mutating._descriptors import MarketDescriptor, OrderDescriptor, QuoteDescriptor

_logger = logging.getLogger("sandbox.capture")


# ``(model, direction) -> raw-capture directory`` callback.
_CaptureDirFactory = Callable[[tuple[str, str]], str]

# Filling models (MARKET, QUOTE) settle synchronously on the sandbox;
# the harness polls a placed order until terminal before moving on.
_SETTLE_TERMINAL_STATES: frozenset[str] = frozenset({"EXECUTED", "CANCELLED"})
_SETTLE_MAX_POLLS = 10
_SETTLE_INTERVAL_S = 2.0


def _make_spot_resolver(
    client: SmartbrokerClient,
    portfolio_id: str,
    session: CaptureSession,
) -> Callable[[str, str, Decimal], Decimal]:
    """Bind a session-scoped spot resolver to a sync client.

    The returned callable matches the ``SpotResolver`` shape consumed
    by descriptors. Each invocation either reads from
    ``session.spot_cache`` or drives a QUOTE-calc against the vendor
    via ``tests.sandbox._guards.resolve_spot``.

    Args:
        client: The recorder-hooked sync client.
        portfolio_id: Mutating-tier portfolio id passed to the QUOTE
            calculation.
        session: Per-run state that owns the ``spot_cache`` dict.

    Returns:
        A ``(isin, exchange, units) -> Decimal`` callable suitable for
        the descriptor ``spot_resolver`` kwarg.
    """

    def resolver(isin: str, exchange: str, units: Decimal) -> Decimal:
        # Spot resolution issues a QUOTE realtime calc. Suppress
        # recording for its duration: the recorder classifies that calc
        # under the same ``POST_calculate`` stem as the descriptor's own
        # calc, so leaving it on would clobber the descriptor's corpus.
        saved_capture_dir = os.environ.pop(_ENV_CAPTURE_DIR, None)
        try:
            return resolve_spot(
                client,
                isin=isin,
                exchange=exchange,
                units=units,
                portfolio_id=portfolio_id,
                cache=session.spot_cache,
            )
        finally:
            if saved_capture_dir is not None:
                os.environ[_ENV_CAPTURE_DIR] = saved_capture_dir

    return resolver


def drive_descriptors(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptors: Sequence[CaptureEntry],
    registry: CleanupRegistry,
    session: CaptureSession,
    capture_dir_factory: Optional[_CaptureDirFactory] = None,
) -> None:
    """Iterate descriptors via :func:`_drive_model`.

    A failing descriptor records onto ``session.failures`` and never
    aborts the loop — every entry is attempted (PRD old#320 D5). A SIGTERM or
    SIGHUP stops the loop before the next descriptor, except before the
    SELL that closes a filling BUY.

    When ``capture_dir_factory`` is supplied, it is invoked per
    descriptor with the ``(model, direction)`` key to obtain a fresh
    raw-capture directory; the path is wired via
    ``SB_SANDBOX_CAPTURE_DIR`` for the duration of the drive and removed
    from the environment afterwards.

    Args:
        client: The recorder-hooked ``SmartbrokerClient``.
        portfolio_id: Mutating-tier portfolio id.
        descriptors: ``(model, direction, descriptor)`` triples to drive.
        registry: Cleanup registry to register placed orders with.
        session: Per-run state; ``failures`` is mutated in place.
        capture_dir_factory: Optional ``(model, direction) -> raw_dir``
            callback.
    """
    for model, direction, descriptor in descriptors:
        if not _closes_a_fill(descriptor):
            _STOP_REQUEST.raise_if_requested()
        if capture_dir_factory is None:
            _dispatch_descriptor(
                client, portfolio_id, descriptor, model, registry, session
            )
            continue
        raw_dir = capture_dir_factory((model, direction))
        try:
            os.environ[_ENV_CAPTURE_DIR] = raw_dir
            _dispatch_descriptor(
                client, portfolio_id, descriptor, model, registry, session
            )
        finally:
            os.environ.pop(_ENV_CAPTURE_DIR, None)


def _closes_a_fill(descriptor: OrderDescriptor) -> bool:
    """Return ``True`` for the SELL that flattens the preceding filling BUY.

    The run must not stop between the two: the BUY's inventory is
    registered with no cleanup, so only its closing SELL removes it.
    """
    if isinstance(descriptor, (MarketDescriptor, QuoteDescriptor)):
        return descriptor.direction == "SELL"
    return False


def _dispatch_descriptor(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: OrderDescriptor,
    model: str,
    registry: CleanupRegistry,
    session: CaptureSession,
) -> None:
    """Route ``descriptor`` to ``_drive_model`` or ``bracket_resting_sell``.

    Filling models (MARKET, QUOTE) and the resting LIMIT BUY stay on
    :func:`_drive_model`. Resting SELL descriptors take the
    self-bracketing path via :func:`bracket_resting_sell` so the
    capture loop can record the SELL leg without leaking inventory.
    A :class:`BracketFailure` from the bracket helper is folded into
    ``session.failures`` via :func:`_record_failure`.
    """
    if _is_resting_sell(descriptor):
        spot_resolver = _make_spot_resolver(client, portfolio_id, session)
        # ``_is_resting_sell`` narrows to a resting descriptor whose
        # ``asset`` / ``units`` / ``direction`` attributes satisfy
        # :class:`RestingSellDescriptor`; mypy needs the explicit cast.
        resting = cast(RestingSellDescriptor, descriptor)
        failure = bracket_resting_sell(
            client,
            portfolio_id,
            resting,
            registry,
            spot_resolver=spot_resolver,
            account_lookup=lambda _cls: None,
        )
        if failure is not None:
            _record_failure(
                session,
                descriptor.name,
                _AttemptFailure(stage=failure.stage, exc=failure.exc),
            )
        return
    _drive_model(client, portfolio_id, descriptor, model, registry, session)


def _is_resting_sell(descriptor: OrderDescriptor) -> bool:
    """Return True when ``descriptor`` is a resting model with direction SELL."""
    if _is_filling(descriptor):
        return False
    return getattr(descriptor, "direction", None) == "SELL"


def _drive_model(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: OrderDescriptor,
    model: str,
    registry: CleanupRegistry,
    session: CaptureSession,
) -> None:
    """Drive a single model through the order-flow chain.

    Stages: ``resolve`` (build payload, which may resolve realtime
    spot), ``calculate``, ``place``. Per-descriptor failures are
    appended to ``session.failures`` and logged at ``ERROR`` with the
    vendor ``messageKey`` when present (PRD old#320).

    Bounded retry: if ``calculate`` or ``place`` raises
    :class:`~smartbroker_plus_sdk.exceptions.StopLimitTooLowError` or
    :class:`~smartbroker_plus_sdk.exceptions.InvalidLimitStepError`
    after a successful resolve, the dispatcher evicts the
    ``(isin, exchange)`` entry from ``session.spot_cache`` and
    re-issues the build+calc+place chain once. A second consecutive
    rejection aborts the descriptor and registers a failure.

    Post-placement the chain forks on descriptor kind:

    - Filling models (MARKET, QUOTE) — :func:`_poll_order_to_terminal`
      waits for the placed order to settle. The fill is left standing;
      a paired closing-SELL descriptor flattens the position.
    - Resting models (LIMIT) — ``modification-properties`` is captured
      and the order is cancelled inline, net-zero.

    Args:
        client: The recorder-hooked ``SmartbrokerClient``.
        portfolio_id: Mutating-tier portfolio id.
        descriptor: The order descriptor for this model.
        model: Order-model name, used in log lines.
        registry: Cleanup registry to register placed orders with.
        session: Per-run state, exposing ``spot_cache`` and
            ``failures``.
    """
    _logger.debug("%s: driving %s", model, descriptor.name)
    spot_resolver = _make_spot_resolver(client, portfolio_id, session)
    order, err = _try_descriptor(client, portfolio_id, descriptor, spot_resolver)
    if err is not None and _is_retriable(err):
        _evict_spot_cache(session, descriptor)
        order, err = _try_descriptor(client, portfolio_id, descriptor, spot_resolver)
    if err is not None:
        _record_failure(session, descriptor.name, err)
        return
    assert order is not None  # err is None ⇒ order is set  # noqa: S101
    order_obj = cast(trading.Order, order)
    order_id = str(order_obj.id)
    order_number = str(order_obj.number)
    registry.register(
        order_id=order_id,
        order_number=order_number,
    )
    if _is_filling(descriptor):
        _poll_order_to_terminal(
            client, portfolio_id, order_number, descriptor.name, session
        )
        return
    try:
        client.order_modifications.get_modification_properties(
            portfolio_id=portfolio_id,
            order_id=order_id,
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        _record_failure(
            session,
            descriptor.name,
            _AttemptFailure(stage="modify", exc=exc),
        )
    _cancel_placed_order(client, portfolio_id, order_number, descriptor.name)


def _is_filling(descriptor: OrderDescriptor) -> bool:
    """Return ``True`` for models that fill on placement (MARKET, QUOTE).

    Filling descriptors round-trip through a closing SELL rather than a
    cancel; resting descriptors (LIMIT and the price-bearing variants)
    are cancelled inline.
    """
    return isinstance(descriptor, (MarketDescriptor, QuoteDescriptor))


def _poll_order_to_terminal(
    client: SmartbrokerClient,
    portfolio_id: str,
    order_number: str,
    descriptor_name: str,
    session: CaptureSession,
) -> None:
    """Poll a freshly placed filling order until it reaches a terminal state.

    MARKET and QUOTE orders settle synchronously on the sandbox
    (~2 s, T+0). The placed order is left to fill — the manifest pairs
    each BUY with a closing SELL, so the run's net cost shrinks to
    spread plus fees. ``orders.get`` is polled up to
    :data:`_SETTLE_MAX_POLLS` times at :data:`_SETTLE_INTERVAL_S`
    spacing; an order still non-terminal at the end of the window
    records a ``settle``-stage failure, leaving the run-final
    ``cancel_all`` as the safety net.

    Args:
        client: The recorder-hooked ``SmartbrokerClient``.
        portfolio_id: Mutating-tier portfolio id.
        order_number: The placed order's number, addressed by
            ``orders.get``.
        descriptor_name: Stable descriptor name, for failure telemetry.
        session: Per-run state; ``failures`` is mutated in place.
    """
    status: object = None
    for poll in range(_SETTLE_MAX_POLLS):
        try:
            fetched = client.orders.get(portfolio_id, order_number)
        except (SmartbrokerApiError, ValidationError) as exc:
            _record_failure(
                session,
                descriptor_name,
                _AttemptFailure(stage="settle", exc=exc),
            )
            return
        status = fetched.items[0].status
        if status in _SETTLE_TERMINAL_STATES:
            _logger.info("%s: settled to %s", descriptor_name, status)
            return
        if poll + 1 < _SETTLE_MAX_POLLS:
            time.sleep(_SETTLE_INTERVAL_S)
    window = _SETTLE_MAX_POLLS * _SETTLE_INTERVAL_S
    _record_failure(
        session,
        descriptor_name,
        _AttemptFailure(
            stage="settle",
            exc=RuntimeError(
                f"order {order_number} did not settle within {window:.0f}s "
                f"(last status {status})"
            ),
        ),
    )


def _cancel_placed_order(
    client: SmartbrokerClient,
    portfolio_id: str,
    order_number: str,
    descriptor_name: str,
) -> None:
    """Cancel a freshly placed order so it does not block the next descriptor.

    Each placed SELL reserves the order's units on the sandbox account; if
    those reservations are not released between descriptors, subsequent
    SELL calcs reject with ``INSUFFICIENT_BALANCE`` even though the
    descriptor itself is well-formed. Inline cancellation runs after
    mod-props capture so the next descriptor sees a fresh balance. The
    registry's run-final ``cancel_all`` remains as a safety net, idempotent
    on 404.
    """
    try:
        client.orders.cancel(portfolio_id, order_number)
    except NotFoundError:
        _logger.debug(
            "%s: cancel %s already absent (404)", descriptor_name, order_number
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        _logger.warning(
            "%s: inline cancel of %s failed: %s",
            descriptor_name,
            order_number,
            exc,
        )


@dataclass(frozen=True)
class _AttemptFailure:
    """In-flight failure record carrying telemetry for the failure log.

    ``resolved_spot`` and ``submitted_price`` are captured per attempt
    so the bounded-retry path naturally reports the second attempt's
    values, not the rejected first attempt's.
    """

    stage: Stage
    exc: Exception
    resolved_spot: Optional[Decimal] = None
    submitted_price: Optional[Decimal] = None


_AttemptResult = tuple[Optional[object], Optional[_AttemptFailure]]


def _extract_submitted_price(payload: object) -> Optional[Decimal]:
    """Return the price literal stamped onto the rejected payload, if any.

    Precedence — ``stop_limit`` > ``limit`` > ``trailing_stop`` — picks
    the field a vendor STOPLIMIT_LOW / FALSELIMITSTEP rejection most
    likely refers to (stop-trigger for stop variants, limit for LIMIT,
    trailing distance as a last fallback). MARKET and QUOTE payloads
    carry none of these fields and return ``None``.
    """
    for attr in ("stop_limit", "limit", "trailing_stop"):
        value = getattr(payload, attr, None)
        if value is None:
            continue
        return Decimal(str(value))
    return None


def _try_descriptor(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: OrderDescriptor,
    spot_resolver: Callable[[str, str, Decimal], Decimal],
) -> _AttemptResult:
    """Run one resolve→calculate→place attempt; classify failures by stage."""
    spot_box: list[Decimal] = []

    def _recording(isin: str, exchange: str, units: Decimal) -> Decimal:
        spot = spot_resolver(isin, exchange, units)
        spot_box.append(spot)
        return spot

    try:
        payload = descriptor.build_order_data(
            account_lookup=lambda _cls: None,
            spot_resolver=_recording,
        )
    except _RESOLVE_ERRORS as exc:
        return None, _AttemptFailure(
            stage="resolve",
            exc=exc,
            resolved_spot=spot_box[-1] if spot_box else None,
        )
    resolved_spot = spot_box[-1] if spot_box else None
    submitted_price = _extract_submitted_price(payload)
    if isinstance(payload, trading.RealtimeOrderRequest):
        order, raw_err = _calc_place_realtime(client, portfolio_id, payload)
    else:
        order, raw_err = _calc_place_basic(client, portfolio_id, payload)
    if raw_err is None:
        return order, None
    stage, raw_exc = raw_err
    return None, _AttemptFailure(
        stage=stage,
        exc=raw_exc,
        resolved_spot=resolved_spot,
        submitted_price=submitted_price,
    )


_RawAttemptResult = tuple[Optional[object], Optional[tuple[Stage, Exception]]]


def _calc_place_basic(
    client: SmartbrokerClient,
    portfolio_id: str,
    payload: object,
) -> _RawAttemptResult:
    """Drive the basic ``calculate`` → ``place`` chain."""
    try:
        calc = client.orders.calculate(portfolio_id, payload)  # type: ignore[arg-type]
    except (SmartbrokerApiError, ValidationError) as exc:
        return None, ("calculate", exc)
    try:
        order = submit_with_retry(
            lambda: client.orders.place(portfolio_id, calc.order_data),
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        return None, ("place", exc)
    return order, None


def _calc_place_realtime(
    client: SmartbrokerClient,
    portfolio_id: str,
    payload: trading.RealtimeOrderRequest,
) -> _RawAttemptResult:
    """Drive the realtime ``calculate_realtime`` → ``place_realtime`` chain."""
    try:
        rt_calc = client.orders.calculate_realtime(portfolio_id, payload)
    except (SmartbrokerApiError, ValidationError) as exc:
        return None, ("calculate", exc)
    try:
        order = submit_with_retry(
            lambda: client.orders.place_realtime(portfolio_id, rt_calc.order_data),
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        return None, ("place", exc)
    return order, None


_RESOLVE_ERRORS: tuple[type[Exception], ...] = (
    SmartbrokerApiError,
    ValidationError,
    ValueError,
    SpotResolutionError,
)


def _is_retriable(failure: _AttemptFailure) -> bool:
    """Return True iff this failure triggers the bounded retry path."""
    return failure.stage in ("calculate", "place") and isinstance(
        failure.exc,
        (StopLimitTooLowError, InvalidLimitStepError),
    )


def _evict_spot_cache(session: CaptureSession, descriptor: OrderDescriptor) -> None:
    """Drop the ``(isin, exchange)`` entry from the session cache.

    Used by the retry path so the next ``build_order_data`` call
    re-resolves the spot via the vendor rather than reusing the
    rejected price.
    """
    asset = getattr(descriptor, "asset", None)
    if asset is None:
        return
    session.spot_cache.pop((asset.isin, asset.exchange), None)


def _record_failure(
    session: CaptureSession,
    descriptor_name: str,
    attempt: _AttemptFailure,
) -> None:
    """Append a :class:`DescriptorFailure` and emit the ERROR log line.

    The log line carries the resolved spot and the submitted price
    literal when either is available, so a resolve-to-place race is
    distinguishable from a framework defect from the log alone
    (PRD old#320 US5).
    """
    exc = attempt.exc
    stage = attempt.stage
    message_key: Optional[str] = None
    problem_detail = getattr(exc, "problem_detail", None)
    if problem_detail is not None:
        message_key = getattr(problem_detail, "message_key", None)
    failure = DescriptorFailure(
        descriptor=descriptor_name,
        stage=stage,
        message_key=message_key,
        detail=str(exc),
        resolved_spot=attempt.resolved_spot,
        submitted_price=attempt.submitted_price,
    )
    session.failures.append(failure)
    key_or_exc = message_key or type(exc).__name__
    if attempt.resolved_spot is None and attempt.submitted_price is None:
        _logger.error("%s: %s: %s: %s", descriptor_name, stage, key_or_exc, exc)
        return
    _logger.error(
        "%s: %s: %s: %s | spot=%s price=%s",
        descriptor_name,
        stage,
        key_or_exc,
        exc,
        _fmt_optional_decimal(attempt.resolved_spot),
        _fmt_optional_decimal(attempt.submitted_price),
    )


def _fmt_optional_decimal(value: Optional[Decimal]) -> str:
    """Render ``Decimal`` or ``-`` for the failure log line."""
    return "-" if value is None else str(value)
