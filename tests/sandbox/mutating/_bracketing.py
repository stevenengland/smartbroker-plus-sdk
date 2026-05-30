"""Self-bracketing helper for resting-SELL capture descriptors.

The capture script records the resting SELL's ``calculate``, ``place``,
``modification-properties``, ``calculate-modification``, ``modify``, and
``modification-history`` responses by driving the SDK against the
sandbox under a recorder-installed event hook. Resting SELL models
(LIMIT/STOP_LOSS/STOP_LIMIT/OCO/TRAILING_STOP_LOSS) reserve units, so
they need an inventory leg before they can be calculated, and a
flatten leg after they cancel, for the capture run to stay net-zero
on a funded sandbox account.

:func:`bracket_resting_sell` orchestrates the five-step
MARKET-BUY → resting-SELL → modify → cancel → MARKET-SELL cycle. The
BUY leg acquires the units the SELL leg reserves; the modify leg
exercises the descriptor's optional single-field mutation against the
resting SELL; the cancel releases the SELL's reservation; the closing
MARKET SELL flattens the depot. Only the SELL leg's responses are
captured — the BUY, cancel, and closing-SELL legs suppress recording
via :func:`_no_recording` so they do not clobber the SELL's corpus
files (the ``POST_calculate.json`` / ``POST_place.json`` /
``GET_modification-properties.json`` triplet, plus
``POST_calculate_modification.json`` / ``POST_modify.json`` /
``GET_modification-history.json`` when the descriptor returns a
non-``None`` modification request).
"""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Generator, Literal, Optional, Protocol, Union

from pydantic import ValidationError

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk._exceptions import NotFoundError
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from smartbroker_plus_sdk.trading import (
    CalculatedOrder,
    ModificationCalculationRequest,
    ModificationProperties,
    ModificationRequest,
    OrderRequest,
)
from tests.sandbox._guards import SpotResolutionError
from tests.sandbox.mutating._assets import _AssetRef
from tests.sandbox.mutating._cleanup_registry import CleanupRegistry
from tests.sandbox.mutating._descriptors import (
    AccountLookup,
    SpotResolver,
)
from tests.sandbox.mutating._round_trip import place_market, poll_until_executed

BracketStage = Literal[
    "buy",
    "resolve",
    "calculate",
    "place",
    "modify",
    "cancel",
    "closing-sell",
]


@dataclass(frozen=True)
class BracketFailure:
    """First failure observed during a bracket cycle.

    The capture loop folds this into ``CaptureSession.failures`` by
    mapping :attr:`stage` to the matching public ``Stage`` literal.

    Args:
        stage: The bracket-local stage that failed first.
        exc: The exception that surfaced the failure.
    """

    stage: BracketStage
    exc: Exception


class RestingSellDescriptor(Protocol):
    """Structural type for resting-SELL descriptors driven by the bracket.

    Resting models (LIMIT / STOP_LOSS / STOP_LIMIT / OCO /
    TRAILING_STOP_LOSS) all expose the same shape: a stable ``name``,
    a curated ``asset`` reference, a unit count, the order direction,
    and a ``build_order_data`` that resolves a vendor payload against
    an injected spot resolver.
    """

    @property
    def name(self) -> str:
        """Stable identifier used in test ids and logs."""
        ...

    @property
    def asset(self) -> _AssetRef:
        """The curated asset reference the SELL leg trades."""
        ...

    @property
    def units(self) -> float:
        """Unit count shared by the BUY and SELL legs."""
        ...

    @property
    def direction(self) -> str:
        """Order direction; always ``"SELL"`` for the resting leg."""
        ...

    def build_order_data(
        self,
        *,
        account_lookup: AccountLookup,
        spot_resolver: Optional[SpotResolver] = None,
    ) -> OrderRequest:
        """Materialise the SDK request model for this descriptor."""
        ...

    def build_modification(
        self,
        modification_properties: ModificationProperties,
        calculated_values: CalculatedOrder,
    ) -> Optional[ModificationRequest]:
        """Build the in-bracket modification request, or ``None`` to skip.

        Args:
            modification_properties: Live properties returned by
                ``get_modification_properties`` against the resting SELL.
            calculated_values: The SELL's place-time calculated
                ``order_data``, threaded so descriptors can mutate single
                fields relative to the live order shape.

        Returns:
            A :class:`ModificationRequest` to push through the
            ``calculate_modification`` → ``modify_order`` pair, or
            ``None`` to skip the modify stage entirely.
        """
        ...


_ENV_CAPTURE_DIR = "SB_SANDBOX_CAPTURE_DIR"

_BUILD_ERRORS: tuple[type[Exception], ...] = (
    SmartbrokerApiError,
    ValidationError,
    ValueError,
    SpotResolutionError,
)


@contextmanager
def _no_recording() -> Generator[None, None, None]:
    """Suppress response recording for the wrapped call.

    Pops ``SB_SANDBOX_CAPTURE_DIR`` from the environment and restores
    it on exit so the BUY, cancel, and closing-SELL legs do not
    clobber the resting SELL's corpus files (POST_calculate,
    POST_place, GET_modification-properties, and — when the descriptor
    contributes a modification — POST_calculate_modification,
    POST_modify, and GET_modification-history).
    """
    saved = os.environ.pop(_ENV_CAPTURE_DIR, None)
    try:
        yield
    finally:
        if saved is not None:
            os.environ[_ENV_CAPTURE_DIR] = saved


def _open_inventory(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    asset: _AssetRef,
    units: float,
    account_lookup: AccountLookup,
) -> Optional[BracketFailure]:
    """Place the opening MARKET BUY and poll it to ``EXECUTED``.

    The placed order is registered with ``registry``; the asset is
    registered as an open position so the run-final
    ``flatten_positions`` safety net can recover on later failure.
    Recording is suppressed throughout — only the resting SELL's
    responses belong in the corpus.
    """
    with _no_recording():
        try:
            buy_order = place_market(
                client,
                portfolio_id,
                registry,
                asset=asset,
                direction="BUY",
                units=units,
                account_lookup=account_lookup,
            )
        except (SmartbrokerApiError, ValidationError) as exc:
            return BracketFailure(stage="buy", exc=exc)
        registry.register_open_position(asset=asset)
        try:
            poll_until_executed(client, portfolio_id, str(buy_order.number))
        except AssertionError as exc:
            return BracketFailure(stage="buy", exc=exc)
    return None


@dataclass(frozen=True)
class _CaptureOk:
    """Successful resting-SELL leg outcome carried into the cancel step.

    Args:
        sell_number: The placed SELL's vendor number; the cancel leg
            addresses the DELETE endpoint with it.
        modify_exc: Any non-fatal exception from the modify stage —
            ``get_modification_properties``, ``calculate_modification``,
            ``modify_order``, or ``get_modification_history``. Surfaced
            as a ``modify``-stage failure only after the cancel
            succeeds, so the SELL's reservation always releases first.
    """

    sell_number: str
    modify_exc: Optional[Exception]


def _to_calculation_request(
    request: ModificationRequest,
) -> ModificationCalculationRequest:
    """Project a ``ModificationRequest`` onto the calculate-modification shape.

    The two request models duplicate most fields (every modifiable
    leaf plus ``order_data``); this helper carries those fields over so
    the bracket can drive ``calculate_modification`` from the same
    descriptor return that feeds ``modify_order``.
    ``model_construct`` skips validation — descriptors produce valid
    Pydantic models in production, and mockito attribute mocks pass
    through unchanged in unit tests.
    """
    values = request.modification_values
    return ModificationCalculationRequest.model_construct(
        order_data=request.order_data,
        model=values.model,
        limit=values.limit,
        stop_limit=values.stop_limit,
        trailing_stop=values.trailing_stop,
        trailing_stop_type=values.trailing_stop_type,
        validity_type=values.validity_type,
        validity_date_time=values.validity_date_time,
    )


def _run_modify_stage(
    client: SmartbrokerClient,
    portfolio_id: str,
    sell_order_id: str,
    request: ModificationRequest,
) -> None:
    """Run ``calculate_modification`` then ``modify_order`` for the SELL.

    The descriptor-returned request carries the new field values; the
    calculate-modification response supplies the exante request id the
    vendor requires on the modify call. Recording stays on so the two
    modify-stage responses land in the SELL's corpus directory.
    Raises on transport / validation failure; the caller folds the
    exception into the ``modify`` stage of ``BracketFailure``.

    The path segment is the numeric ``Order.id`` (not ``Order.number``):
    the vendor's ``calculate-modification`` and ``modify`` endpoints
    return 400 ``TRANSACTION_NOT_FOUND`` when given the number, while
    ``GET .../modification-properties`` and ``DELETE`` already use the
    id/number they expect (see #432).
    """
    calc_response = client.order_modifications.calculate_modification(
        portfolio_id,
        sell_order_id,
        _to_calculation_request(request),
    )
    final_request = ModificationRequest.model_construct(
        order_data=request.order_data,
        calculated=calc_response.modification_values,
        modification_values=request.modification_values,
    )
    client.order_modifications.modify_order(
        portfolio_id,
        sell_order_id,
        final_request,
    )


def _capture_resting_sell(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: RestingSellDescriptor,
    registry: CleanupRegistry,
    spot_resolver: SpotResolver,
    account_lookup: AccountLookup,
) -> Union[BracketFailure, _CaptureOk]:
    """Drive the resting SELL leg and capture its corpus responses.

    Returns the first :class:`BracketFailure` observed, or a
    :class:`_CaptureOk` carrying the placed SELL's number and any
    non-fatal modify-stage exception. The cancel leg still runs on a
    non-fatal modify failure so the SELL's reservation is released
    before the failure surfaces.
    """
    try:
        payload = descriptor.build_order_data(
            account_lookup=account_lookup,
            spot_resolver=spot_resolver,
        )
    except _BUILD_ERRORS as exc:
        return BracketFailure(stage="resolve", exc=exc)
    try:
        calc = client.orders.calculate(portfolio_id, payload)
    except (SmartbrokerApiError, ValidationError) as exc:
        return BracketFailure(stage="calculate", exc=exc)
    try:
        sell_order = client.orders.place(portfolio_id, calc.order_data)
    except (SmartbrokerApiError, ValidationError) as exc:
        return BracketFailure(stage="place", exc=exc)
    registry.register(
        order_id=str(sell_order.id),
        order_number=str(sell_order.number),
    )
    modify_exc = _drive_modify_stage(
        client,
        portfolio_id,
        descriptor,
        sell_order=sell_order,
        calc=calc,
    )
    return _CaptureOk(sell_number=str(sell_order.number), modify_exc=modify_exc)


_MODIFIABLE_POLL_INTERVAL_S = 2.0
_MODIFIABLE_POLL_MAX = 15


def _poll_until_modifiable(
    client: SmartbrokerClient,
    portfolio_id: str,
    order_id: str,
) -> ModificationProperties:
    """Poll ``get_modification_properties`` until ``isModifiable`` is true.

    The sandbox vendor reports ``isModifiable: false`` immediately
    after place; the flag flips to ``true`` once the order settles
    into its modifiable window (~a few seconds in practice). Polling
    is bounded at ``_MODIFIABLE_POLL_MAX`` attempts at
    ``_MODIFIABLE_POLL_INTERVAL_S`` spacing (~30 s window). Returns
    the latest ``ModificationProperties`` once the flag is true, or
    the last seen properties if the window elapses (the caller surfaces
    the downstream ``cannot be modified`` error).
    """
    props: ModificationProperties = (
        client.order_modifications.get_modification_properties(
            portfolio_id=portfolio_id,
            order_id=order_id,
        )
    )
    for attempt in range(_MODIFIABLE_POLL_MAX):
        if props.order_data.is_modifiable:
            return props
        if attempt + 1 < _MODIFIABLE_POLL_MAX:
            time.sleep(_MODIFIABLE_POLL_INTERVAL_S)
        props = client.order_modifications.get_modification_properties(
            portfolio_id=portfolio_id,
            order_id=order_id,
        )
    return props


def _drive_modify_stage(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: RestingSellDescriptor,
    *,
    sell_order: Any,
    calc: Any,
) -> Optional[Exception]:
    """Drive ``get_modification_properties`` → ``build_modification`` →
    ``calculate_modification`` → ``modify_order`` → ``modification-history``;
    return the first exception or ``None`` on a clean walk.

    Each downstream step is gated on the prior having returned a value
    (props ``is not None``, modification request ``is not None``). After
    a successful modify, the resting SELL's modification history is read
    so the GET response lands in the corpus alongside the modify pair.
    The bracket's caller flushes any exception through
    ``BracketFailure(stage="modify", ...)`` after cancel has run.

    Unlike ``calculate_modification`` / ``modify_order`` (which address
    the numeric ``Order.id``), ``get_modification_history`` addresses
    the ``Order.number`` — the path segment the vendor expects for that
    endpoint (see the SDK signature and the b2b ``modification-history``
    example).
    """
    try:
        props = _poll_until_modifiable(
            client,
            portfolio_id,
            str(sell_order.id),
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        return exc
    try:
        mod_request = descriptor.build_modification(
            modification_properties=props,
            calculated_values=calc.order_data,
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        return exc
    if mod_request is None:
        return None
    try:
        _run_modify_stage(
            client,
            portfolio_id,
            str(sell_order.id),
            mod_request,
        )
        client.order_modifications.get_modification_history(
            portfolio_id,
            str(sell_order.number),
        )
    except (SmartbrokerApiError, ValidationError) as exc:
        return exc
    return None


def _release_resting_sell(
    client: SmartbrokerClient,
    portfolio_id: str,
    order_number: str,
) -> Optional[BracketFailure]:
    """Cancel the resting SELL; a 404 is tolerated as already-absent."""
    with _no_recording():
        try:
            client.orders.cancel(portfolio_id, order_number)
        except NotFoundError:
            return None
        except (SmartbrokerApiError, ValidationError) as exc:
            return BracketFailure(stage="cancel", exc=exc)
    return None


def _close_inventory(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    asset: _AssetRef,
    units: float,
    account_lookup: AccountLookup,
) -> Optional[BracketFailure]:
    """Place the closing MARKET SELL and poll it to ``EXECUTED``.

    Flattens the inventory the opening BUY left in the depot so the
    next descriptor starts from a flat depot. Recording is suppressed
    so the closing order's responses do not clobber the resting
    SELL's corpus files. ``place_market`` absorbs the transient
    post-cancel reservation-release race (see :func:`place_market`).
    """
    with _no_recording():
        try:
            closing_order = place_market(
                client,
                portfolio_id,
                registry,
                asset=asset,
                direction="SELL",
                units=units,
                account_lookup=account_lookup,
            )
        except (SmartbrokerApiError, ValidationError) as exc:
            return BracketFailure(stage="closing-sell", exc=exc)
        try:
            poll_until_executed(client, portfolio_id, str(closing_order.number))
        except AssertionError as exc:
            return BracketFailure(stage="closing-sell", exc=exc)
    return None


def bracket_resting_sell(
    client: SmartbrokerClient,
    portfolio_id: str,
    descriptor: RestingSellDescriptor,
    registry: CleanupRegistry,
    *,
    spot_resolver: SpotResolver,
    account_lookup: AccountLookup,
) -> Optional[BracketFailure]:
    """Drive the MARKET-BUY → resting-SELL → modify → cancel → MARKET-SELL cycle.

    Step order on a clean cycle:
      1. Place a MARKET BUY for the descriptor's asset and units;
         register the order and the open position.
      2. Poll the BUY to ``EXECUTED`` so the depot carries the units
         the resting SELL is about to reserve.
      3. Build, calculate, place, and read modification-properties on
         the resting SELL descriptor; then, when the descriptor returns
         a non-``None`` ``ModificationRequest``, run
         ``calculate_modification`` + ``modify_order`` and read the
         ``modification-history`` against the resting SELL. All SELL-leg
         responses are recorded.
      4. Cancel the resting SELL so its reservation releases.
      5. Place a closing MARKET SELL to flatten the depot.
      6. Poll the closing SELL to ``EXECUTED``.

    Args:
        client: Recorder-hooked sync client.
        portfolio_id: Mutating-tier portfolio id.
        descriptor: The resting-SELL descriptor to capture.
        registry: Cleanup registry; placed orders are registered and
            the BUY's asset is registered as an open position.
        spot_resolver: Spot resolver bound to the capture session;
            forwarded to the descriptor's ``build_order_data``.
        account_lookup: Asset-class to account-number resolver.

    Returns:
        ``None`` on a clean cycle; otherwise the first
        :class:`BracketFailure` observed. The capture loop folds the
        failure into ``CaptureSession.failures``.
    """
    asset = descriptor.asset
    units = descriptor.units
    failure = _open_inventory(
        client, portfolio_id, registry, asset, units, account_lookup
    )
    if failure is not None:
        return failure
    captured = _capture_resting_sell(
        client,
        portfolio_id,
        descriptor,
        registry,
        spot_resolver,
        account_lookup,
    )
    if isinstance(captured, BracketFailure):
        return captured
    cancel_failure = _release_resting_sell(client, portfolio_id, captured.sell_number)
    if cancel_failure is not None:
        return cancel_failure
    if captured.modify_exc is not None:
        return BracketFailure(stage="modify", exc=captured.modify_exc)
    return _close_inventory(
        client, portfolio_id, registry, asset, units, account_lookup
    )
