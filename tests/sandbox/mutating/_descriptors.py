"""Order descriptors for the mutating sandbox tier.

Each descriptor is a frozen dataclass exposing ``name`` and a
``build_order_data`` callable that resolves runtime-only fields
(crypto account number, custody country) via an ``account_lookup``
function passed in by the session fixture. This keeps descriptors
declarative — adding a new case is appending to ``CREATE_DESCRIPTORS``.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Callable, Optional, Protocol, Union

from smartbroker_plus_sdk import (
    CalculatedModificationValues,
    ModificationRequest,
)
from smartbroker_plus_sdk.trading import (
    OrderDirection,
    OrderModel,
    OrderRequest,
    RealtimeOrderRequest,
    TrailingStopType,
    ValidityType,
)

from .._guards import PriceIntent, SpotOffset, nudged_price, resolve_intent
from ._assets import _AssetRef

if TYPE_CHECKING:
    from smartbroker_plus_sdk.trading import (
        CalculatedOrder,
        ModificationProperties,
    )

AccountLookup = Callable[[str], Optional[str]]
SpotResolver = Callable[[str, str, Decimal], Decimal]

OrderPayload = Union[OrderRequest, RealtimeOrderRequest]

MBG_GETTEX_EQUITY_TICK: Decimal = Decimal("0.01")
"""Equity tick size for MBG@GETTEX, the curated mutating-tier instrument.

Resting-SELL descriptors reference this constant when assembling
single-tick modification mutations (e.g. ``limit_sell_basic`` raises
``limit`` by one tick). Inlined magic numbers in descriptor bodies
re-litigate the bikeshed reviewed in PRD old#423 — point here instead.
"""

MBG_GETTEX_TRAILING_STEP: Decimal = Decimal("1")
"""One unit of trailing-stop offset for MBG@GETTEX.

A "unit" here is mode-agnostic — one currency unit when the descriptor
declares ``TrailingStopType.ABSOLUTE`` and one percentage point when
the descriptor declares ``TrailingStopType.PERCENTAGE``. Distinct from
:data:`MBG_GETTEX_EQUITY_TICK`: price-level moves snap to the equity
tick grid, while trailing offsets are vendor-side parameters with
coarser granularity. ``trailing_stop_loss_sell_basic`` widens its
trailing offset by this constant during the bracket's modify stage.
"""


def _equity_custody(asset: _AssetRef, direction: OrderDirection) -> Optional[str]:
    """Return the custody country an equity order should carry.

    The vendor requires ``custodyCountry`` on every SELL payload
    (``custodyCountry is required if direction is SELL``) and rejects
    nothing by its absence on a BUY. Mirroring that contract keeps BUY
    payloads minimal and SELL payloads valid.

    Args:
        asset: The curated asset reference whose custody country applies.
        direction: The resolved order direction.

    Returns:
        ``asset.custody_country`` for a SELL, else ``None``.
    """
    return asset.custody_country if direction == OrderDirection.SELL else None


def _resolve_price(
    intent: PriceIntent,
    *,
    spot: Decimal,
    direction: OrderDirection,
    tick: Decimal,
    nudge_ticks: int,
) -> Decimal:
    """Materialise a price intent and move it clear of this run's neighbours.

    Args:
        intent: The declarative price intent to resolve.
        spot: Discovered spot price.
        direction: The resolved order direction.
        tick: Exchange tick size.
        nudge_ticks: Whole ticks to move the resolved price away from
            spot; zero leaves it exactly where the intent put it.

    Returns:
        The tick-snapped price, on the safe side of spot.
    """
    return nudged_price(
        resolve_intent(intent, spot=spot, direction=direction, tick=tick),
        intent,
        direction=direction,
        tick=tick,
        ticks=nudge_ticks,
    )


def _trailing_stop_wire(intent: SpotOffset) -> tuple[Decimal, TrailingStopType]:
    """Map a ``SpotOffset`` onto the vendor's trailing-stop wire pair.

    ``abs`` selects the absolute mode and passes through verbatim.
    ``pct`` (a fraction such as ``Decimal("0.10")``) selects the
    percentage mode and is sent as a percentage number (``10.0``).

    Note:
        ``SpotOffset`` is double-purposed across the descriptor layer.
        For LIMIT/STOP_LOSS/STOP_LIMIT/OCO it flows through
        ``resolve_intent`` as a true price-relative-to-spot intent. Here
        in TRAILING_STOP_LOSS it acts as a vendor wire-mode selector:
        the leaf bypasses the resolver because the trailing distance is
        direction-agnostic. Keep the special-case scoped to this
        function — a future model that needs a percentage-distance
        abstraction should add a distinct leaf rather than copy the
        bypass.
    """
    if intent.abs is not None:
        return intent.abs, TrailingStopType.ABSOLUTE
    assert intent.pct is not None
    return intent.pct * Decimal("100"), TrailingStopType.PERCENTAGE


class OrderDescriptor(Protocol):
    """Structural type for sandbox mutating-tier order descriptors."""

    @property
    def name(self) -> str:
        """Stable identifier used in test ids and logs."""
        ...

    @property
    def units(self) -> float:
        """Order size, shared by every leg of a round trip."""
        ...

    def build_order_data(
        self,
        *,
        account_lookup: AccountLookup,
        spot_resolver: Optional[SpotResolver] = None,
    ) -> OrderPayload:
        """Materialise the SDK request model for this descriptor.

        Returns either an :class:`OrderRequest` for basic-tier endpoints
        or a :class:`RealtimeOrderRequest` for realtime-tier endpoints
        (currently QUOTE only). Dispatchers branch on the runtime type.
        """
        ...


@dataclass(frozen=True)
class MarketDescriptor:
    """Happy-path MARKET order descriptor.

    Args:
        name: Stable identifier used in test ids and logs.
        direction: ``"BUY"`` or ``"SELL"``.
        units: Number of units / nominal amount.
        asset: Curated asset reference.
        validity_type: Order validity period. Defaults to
            ``"GOOD_FOR_THE_DAY"``.
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef
    validity_type: str = "GOOD_FOR_THE_DAY"

    def build_order_data(
        self,
        *,
        account_lookup: AccountLookup,
        spot_resolver: Optional[SpotResolver] = None,
    ) -> OrderRequest:
        """Build the SDK request for this descriptor.

        Args:
            account_lookup: Maps an asset-class label
                (``"CRYPTO"``/``"EQUITY"``) to a portfolio account number,
                or ``None`` when no account exists for that class.

        Returns:
            A populated ``OrderRequest`` ready to feed into
            ``client.orders.calculate``.

        Raises:
            ValueError: If the asset is crypto and ``account_lookup`` does
                not resolve a crypto account number.
        """
        direction = OrderDirection(self.direction)
        custody_country: Optional[str] = _equity_custody(self.asset, direction)
        account_number: Optional[str] = None
        if self.asset.asset_class == "CRYPTO":
            account_number = account_lookup("CRYPTO")
            if account_number is None:
                raise ValueError(
                    "crypto descriptor requires account number lookup",
                )
            custody_country = self.asset.custody_country
        return OrderRequest(
            direction=direction,
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.MARKET,
            units=self.units,
            validity_type=ValidityType(self.validity_type),
            custody_country=custody_country,
            account_number=account_number,
        )


@dataclass(frozen=True)
class LimitDescriptor:
    """Happy-path LIMIT order descriptor.

    Args:
        name: Stable identifier used in test ids and logs.
        direction: ``"BUY"`` or ``"SELL"``.
        units: Number of units / nominal amount.
        asset: Curated asset reference (equity only).
        limit: Limit price. Should be well below market to ensure the
            order queues rather than fills immediately.
        validity_type: Order validity period. Defaults to
            ``"GOOD_FOR_THE_DAY"``.
        price_nudge_ticks: Whole ticks to move the resting price away
            from spot, stamped per run so two runs never submit the
            same payload. Zero until a run nudge is applied.
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef
    limit: PriceIntent
    validity_type: str = "GOOD_FOR_THE_DAY"
    tick: Decimal = Decimal("0.01")
    price_nudge_ticks: int = 0

    def build_order_data(
        self,
        *,
        account_lookup: AccountLookup,
        spot_resolver: Optional[SpotResolver] = None,
    ) -> OrderRequest:
        """Build the SDK request for this descriptor.

        Args:
            account_lookup: Unused for equity-only LIMIT descriptors;
                accepted for protocol compatibility.
            spot_resolver: Required for LIMIT — invoked once with this
                descriptor's ``(isin, exchange, units)`` to discover the
                realtime spot, which the resolver materialises into the
                concrete limit price.

        Returns:
            A populated ``OrderRequest`` ready to feed into
            ``client.orders.calculate``.

        Raises:
            ValueError: If ``spot_resolver`` is not supplied; LIMIT
                descriptors cannot stamp a price without it.
        """
        if spot_resolver is None:
            raise ValueError("LimitDescriptor requires a spot_resolver")
        spot = spot_resolver(
            self.asset.isin, self.asset.exchange, Decimal(str(self.units))
        )
        direction = OrderDirection(self.direction)
        limit_price = _resolve_price(
            self.limit,
            spot=spot,
            direction=direction,
            tick=self.tick,
            nudge_ticks=self.price_nudge_ticks,
        )
        return OrderRequest(
            direction=direction,
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.LIMIT,
            units=self.units,
            limit=float(limit_price),
            validity_type=ValidityType(self.validity_type),
            custody_country=_equity_custody(self.asset, direction),
        )

    def build_modification(
        self,
        modification_properties: ModificationProperties,
        calculated_values: CalculatedOrder,
    ) -> Optional[ModificationRequest]:
        """Raise the SELL's ``limit`` by one tick.

        The mutation moves the limit further from the market so the
        resting LIMIT SELL stays unfilled through the modify and
        subsequent cancel. Returns ``None`` when the live properties
        carry no ``limit`` (defensive: a LIMIT order without a price
        would not be a valid candidate for the bracket cycle, but the
        protocol's skip path is documented as the explicit no-op).

        The modification payload echoes the SELL's full
        ``currentValues`` block — ``model``, ``limit``,
        ``validityType``, ``validityDateTime`` — with only ``limit``
        flipped to the new value. The vendor's
        ``calculate-modification`` endpoint requires every current
        top-level field to be present even when its value is
        unchanged; sending the delta alone produces ``HTTP 500``.

        Args:
            modification_properties: Live properties returned by
                ``get_modification_properties`` against the resting SELL.
                Both ``order_data`` and ``current_values`` are reused.
            calculated_values: The SELL's place-time
                ``CalculatedOrder``. Read for the ``exante_request_id``
                threaded through to the downstream call.

        Returns:
            A :class:`ModificationRequest` whose ``modification_values``
            preserves every current value except ``limit`` (one tick
            higher), or ``None`` when no current limit is present.
        """
        current_limit = modification_properties.current_values.limit
        if current_limit is None:
            return None
        new_limit = float(Decimal(str(current_limit)) + MBG_GETTEX_EQUITY_TICK)
        return ModificationRequest.model_construct(
            order_data=modification_properties.order_data,
            calculated=CalculatedModificationValues.model_construct(
                exante_request_id=calculated_values.exante_request_id,
            ),
            modification_values=modification_properties.current_values.model_copy(
                update={"limit": new_limit},
            ),
        )


@dataclass(frozen=True)
class StopLossDescriptor:
    """Happy-path STOP_LOSS (STOP_MARKET) order descriptor.

    The business domain calls this model "STOP_LOSS"; the SDK and API
    enum name it ``STOP_MARKET``. The stop trigger price is passed as
    ``stop_limit`` on the wire.

    Args:
        name: Stable identifier used in test ids and logs.
        direction: ``"BUY"`` or ``"SELL"``.
        units: Number of units / nominal amount.
        asset: Curated asset reference (equity only).
        stop_limit: Stop trigger price intent. Resolved against the
            realtime spot via the supplied ``spot_resolver``.
        validity_type: Order validity period. Defaults to
            ``"GOOD_FOR_THE_DAY"``.
        price_nudge_ticks: Whole ticks to move the resting price away
            from spot, stamped per run so two runs never submit the
            same payload. Zero until a run nudge is applied.
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef
    stop_limit: PriceIntent
    validity_type: str = "GOOD_FOR_THE_DAY"
    tick: Decimal = Decimal("0.01")
    price_nudge_ticks: int = 0

    def build_order_data(
        self,
        *,
        account_lookup: AccountLookup,
        spot_resolver: Optional[SpotResolver] = None,
    ) -> OrderRequest:
        """Build the SDK request for this descriptor.

        Args:
            account_lookup: Unused for equity-only STOP_LOSS descriptors;
                accepted for protocol compatibility.
            spot_resolver: Required — invoked once with this descriptor's
                ``(isin, exchange, units)`` to discover the realtime spot,
                which the resolver materialises into the concrete stop
                trigger price.

        Returns:
            A populated ``OrderRequest`` ready to feed into
            ``client.orders.calculate``.

        Raises:
            ValueError: If ``spot_resolver`` is not supplied.
        """
        if spot_resolver is None:
            raise ValueError("StopLossDescriptor requires a spot_resolver")
        spot = spot_resolver(
            self.asset.isin, self.asset.exchange, Decimal(str(self.units))
        )
        direction = OrderDirection(self.direction)
        stop_limit_price = _resolve_price(
            self.stop_limit,
            spot=spot,
            direction=direction,
            tick=self.tick,
            nudge_ticks=self.price_nudge_ticks,
        )
        return OrderRequest(
            direction=direction,
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.STOP_MARKET,
            units=self.units,
            stop_limit=float(stop_limit_price),
            validity_type=ValidityType(self.validity_type),
            custody_country=_equity_custody(self.asset, direction),
        )

    def build_modification(
        self,
        modification_properties: ModificationProperties,
        calculated_values: CalculatedOrder,
    ) -> Optional[ModificationRequest]:
        """Lower the SELL's ``stop_limit`` by one tick.

        The mutation moves the trigger further from the market so the
        resting STOP_LOSS SELL stays unfilled through the modify and
        subsequent cancel. Returns ``None`` when the live properties
        carry no ``stop_limit`` (defensive: a STOP_MARKET without a
        stop would not be a valid candidate for the bracket cycle, but
        the protocol's skip path is documented as the explicit no-op).

        The modification payload echoes the SELL's full
        ``currentValues`` block — ``model``, ``stopLimit``,
        ``validityType``, ``validityDateTime`` — with only
        ``stopLimit`` flipped to the new value. The vendor's
        ``calculate-modification`` endpoint requires every current
        top-level field to be present even when its value is
        unchanged; sending the delta alone produces ``HTTP 500``.

        Args:
            modification_properties: Live properties returned by
                ``get_modification_properties`` against the resting SELL.
                Both ``order_data`` and ``current_values`` are reused.
            calculated_values: The SELL's place-time
                ``CalculatedOrder``. Read for the ``exante_request_id``
                threaded through to the downstream call.

        Returns:
            A :class:`ModificationRequest` whose ``modification_values``
            preserves every current value except ``stop_limit`` (one
            tick lower), or ``None`` when no current stop is present.
        """
        current_stop = modification_properties.current_values.stop_limit
        if current_stop is None:
            return None
        new_stop = float(Decimal(str(current_stop)) - MBG_GETTEX_EQUITY_TICK)
        return ModificationRequest.model_construct(
            order_data=modification_properties.order_data,
            calculated=CalculatedModificationValues.model_construct(
                exante_request_id=calculated_values.exante_request_id,
            ),
            modification_values=modification_properties.current_values.model_copy(
                update={"stop_limit": new_stop},
            ),
        )


@dataclass(frozen=True)
class StopLimitDescriptor:
    """Happy-path STOP_LIMIT order descriptor.

    Args:
        name: Stable identifier used in test ids and logs.
        direction: ``"BUY"`` or ``"SELL"``.
        units: Number of units / nominal amount.
        asset: Curated asset reference (equity only).
        stop_limit: Stop trigger price intent.
        limit: Limit price intent for the order triggered at stop.
        validity_type: Order validity period. Defaults to
            ``"GOOD_FOR_THE_DAY"``.
        price_nudge_ticks: Whole ticks to move both resting prices away
            from spot, stamped per run so two runs never submit the
            same payload. Zero until a run nudge is applied.
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef
    stop_limit: PriceIntent
    limit: PriceIntent
    validity_type: str = "GOOD_FOR_THE_DAY"
    tick: Decimal = Decimal("0.01")
    price_nudge_ticks: int = 0

    def build_order_data(
        self,
        *,
        account_lookup: AccountLookup,
        spot_resolver: Optional[SpotResolver] = None,
    ) -> OrderRequest:
        """Build the SDK request for this descriptor.

        Args:
            account_lookup: Unused for equity-only STOP_LIMIT descriptors;
                accepted for protocol compatibility.
            spot_resolver: Required — invoked exactly once to discover
                the realtime spot shared by both the stop trigger and
                limit price intents.

        Returns:
            A populated ``OrderRequest`` ready to feed into
            ``client.orders.calculate``.

        Raises:
            ValueError: If ``spot_resolver`` is not supplied.
        """
        if spot_resolver is None:
            raise ValueError("StopLimitDescriptor requires a spot_resolver")
        spot = spot_resolver(
            self.asset.isin, self.asset.exchange, Decimal(str(self.units))
        )
        direction = OrderDirection(self.direction)
        stop_limit_price = _resolve_price(
            self.stop_limit,
            spot=spot,
            direction=direction,
            tick=self.tick,
            nudge_ticks=self.price_nudge_ticks,
        )
        limit_price = _resolve_price(
            self.limit,
            spot=spot,
            direction=direction,
            tick=self.tick,
            nudge_ticks=self.price_nudge_ticks,
        )
        return OrderRequest(
            direction=direction,
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.STOP_LIMIT,
            units=self.units,
            stop_limit=float(stop_limit_price),
            limit=float(limit_price),
            validity_type=ValidityType(self.validity_type),
            custody_country=_equity_custody(self.asset, direction),
        )

    def build_modification(
        self,
        modification_properties: ModificationProperties,
        calculated_values: CalculatedOrder,
    ) -> Optional[ModificationRequest]:
        """Lower the SELL's ``stop_limit`` by one tick; leave ``limit`` untouched.

        The mutation moves the trigger further from the market so the
        resting STOP_LIMIT SELL stays unfilled through the modify and
        subsequent cancel. The order's ``limit`` is byte-identical to
        the placed order. Returns ``None`` when the live properties
        carry no ``stop_limit`` (defensive: a STOP_LIMIT without a
        trigger would not be a valid candidate for the bracket cycle,
        but the protocol's skip path is documented as the explicit
        no-op).

        The modification payload echoes the SELL's full
        ``currentValues`` block — ``model``, ``limit``, ``stopLimit``,
        ``validityType``, ``validityDateTime`` — with only
        ``stopLimit`` flipped to the new value. The vendor's
        ``calculate-modification`` endpoint requires every current
        top-level field to be present even when its value is
        unchanged; sending the delta alone produces ``HTTP 500``.

        Args:
            modification_properties: Live properties returned by
                ``get_modification_properties`` against the resting SELL.
                Both ``order_data`` and ``current_values`` are reused.
            calculated_values: The SELL's place-time
                ``CalculatedOrder``. Read for the ``exante_request_id``
                threaded through to the downstream call.

        Returns:
            A :class:`ModificationRequest` whose ``modification_values``
            preserves every current value except ``stop_limit`` (one
            tick lower), or ``None`` when no current stop is present.
        """
        current_stop = modification_properties.current_values.stop_limit
        if current_stop is None:
            return None
        new_stop = float(Decimal(str(current_stop)) - MBG_GETTEX_EQUITY_TICK)
        return ModificationRequest.model_construct(
            order_data=modification_properties.order_data,
            calculated=CalculatedModificationValues.model_construct(
                exante_request_id=calculated_values.exante_request_id,
            ),
            modification_values=modification_properties.current_values.model_copy(
                update={"stop_limit": new_stop},
            ),
        )


@dataclass(frozen=True)
class OcoDescriptor:
    """Happy-path ONE_CANCELS_THE_OTHER (OCO) order descriptor.

    Args:
        name: Stable identifier used in test ids and logs.
        direction: ``"BUY"`` or ``"SELL"``.
        units: Number of units / nominal amount.
        asset: Curated asset reference (equity only).
        limit: Limit price intent. For a BUY, typically a
            :class:`BelowSpot` so the limit leg queues rather than fills
            immediately.
        stop_limit: Stop-limit price intent. For a BUY, typically an
            :class:`AboveSpot` so the stop leg queues rather than
            triggers immediately.
        validity_type: Order validity period. Defaults to
            ``"GOOD_FOR_THE_DAY"``.
        price_nudge_ticks: Whole ticks to move both legs away from
            spot, stamped per run so two runs never submit the same
            payload. Zero until a run nudge is applied.
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef
    limit: PriceIntent
    stop_limit: PriceIntent
    validity_type: str = "GOOD_FOR_THE_DAY"
    tick: Decimal = Decimal("0.01")
    price_nudge_ticks: int = 0

    def build_order_data(
        self,
        *,
        account_lookup: AccountLookup,
        spot_resolver: Optional[SpotResolver] = None,
    ) -> OrderRequest:
        """Build the SDK request for this descriptor.

        Args:
            account_lookup: Unused for equity-only OCO descriptors;
                accepted for protocol compatibility.
            spot_resolver: Required — invoked exactly once to discover
                the realtime spot shared by both the limit and stop-limit
                intents.

        Returns:
            A populated ``OrderRequest`` ready to feed into
            ``client.orders.calculate``.

        Raises:
            ValueError: If ``spot_resolver`` is not supplied.
        """
        if spot_resolver is None:
            raise ValueError("OcoDescriptor requires a spot_resolver")
        spot = spot_resolver(
            self.asset.isin, self.asset.exchange, Decimal(str(self.units))
        )
        direction = OrderDirection(self.direction)
        limit_price = _resolve_price(
            self.limit,
            spot=spot,
            direction=direction,
            tick=self.tick,
            nudge_ticks=self.price_nudge_ticks,
        )
        stop_limit_price = _resolve_price(
            self.stop_limit,
            spot=spot,
            direction=direction,
            tick=self.tick,
            nudge_ticks=self.price_nudge_ticks,
        )
        return OrderRequest(
            direction=direction,
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.ONE_CANCELS_THE_OTHER,
            units=self.units,
            limit=float(limit_price),
            stop_limit=float(stop_limit_price),
            validity_type=ValidityType(self.validity_type),
            custody_country=_equity_custody(self.asset, direction),
        )

    def build_modification(
        self,
        modification_properties: ModificationProperties,
        calculated_values: CalculatedOrder,
    ) -> Optional[ModificationRequest]:
        """Raise the SELL's ``limit`` by one tick; leave ``stop_limit`` untouched.

        Returns ``None`` when the live properties carry no ``limit``
        (defensive: an OCO without a limit would not be a valid candidate
        for the bracket cycle, but the protocol's skip path is documented
        as the explicit no-op).

        The modification payload echoes the SELL's full
        ``currentValues`` block — ``model``, ``limit``, ``stopLimit``,
        ``validityType``, ``validityDateTime`` — with only ``limit``
        flipped to the new value. The vendor's ``calculate-modification``
        endpoint requires every current top-level field to be present
        even when its value is unchanged; sending the delta alone
        produces ``HTTP 500``.

        Args:
            modification_properties: Live properties returned by
                ``get_modification_properties`` against the resting SELL.
                Both ``order_data`` and ``current_values`` are reused.
            calculated_values: The SELL's place-time
                ``CalculatedOrder``. Read for the ``exante_request_id``
                threaded through to the downstream call.

        Returns:
            A :class:`ModificationRequest` whose ``modification_values``
            preserves every current value except ``limit`` (one tick
            higher), or ``None`` when no current limit is present.
        """
        current_limit = modification_properties.current_values.limit
        if current_limit is None:
            return None
        new_limit = float(Decimal(str(current_limit)) + MBG_GETTEX_EQUITY_TICK)
        return ModificationRequest.model_construct(
            order_data=modification_properties.order_data,
            calculated=CalculatedModificationValues.model_construct(
                exante_request_id=calculated_values.exante_request_id,
            ),
            modification_values=modification_properties.current_values.model_copy(
                update={"limit": new_limit},
            ),
        )


@dataclass(frozen=True)
class QuoteDescriptor:
    """Happy-path QUOTE order descriptor.

    QUOTE is a realtime-only order model: the basic-calculate endpoint
    rejects it, so the descriptor materialises a
    :class:`RealtimeOrderRequest` for routing through
    ``orders.calculate_realtime`` / ``orders.place_realtime``. The
    vendor reports zero modifiable fields for QUOTE orders.

    Args:
        name: Stable identifier used in test ids and logs.
        direction: ``"BUY"`` or ``"SELL"``.
        units: Number of units / nominal amount.
        asset: Curated asset reference (equity only).
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef

    def build_order_data(
        self,
        *,
        account_lookup: AccountLookup,
        spot_resolver: Optional[SpotResolver] = None,
    ) -> RealtimeOrderRequest:
        """Build the SDK request for this descriptor.

        Args:
            account_lookup: Unused for equity-only QUOTE descriptors;
                accepted for protocol compatibility.

        Returns:
            A populated ``RealtimeOrderRequest`` ready to feed into
            ``client.orders.calculate_realtime``.
        """
        direction = OrderDirection(self.direction)
        return RealtimeOrderRequest(
            direction=direction,
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.QUOTE,
            units=self.units,
            custody_country=_equity_custody(self.asset, direction),
        )


@dataclass(frozen=True)
class TrailingStopDescriptor:
    """Happy-path TRAILING_STOP_LOSS order descriptor.

    The trailing-stop distance is declared as a :class:`SpotOffset`:
    ``abs`` selects the absolute-distance vendor mode and passes
    through verbatim as the wire ``trailing_stop`` value; ``pct``
    selects the percentage vendor mode and is sent as a percentage
    number (``Decimal("0.10")`` → ``10.0`` on the wire).

    Args:
        name: Stable identifier used in test ids and logs.
        direction: ``"BUY"`` or ``"SELL"``.
        units: Number of units / nominal amount.
        asset: Curated asset reference (equity only).
        trailing_stop: Trailing distance intent.
        stop_limit: Floor price intent for the trailing stop order.
        validity_type: Order validity period. Defaults to
            ``"GOOD_FOR_THE_DAY"``.
        price_nudge_ticks: Whole ticks to move the floor away from
            spot, stamped per run so two runs never submit the same
            payload. The trailing distance is a vendor-side mode
            parameter and is left alone. Zero until a run nudge is
            applied.
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef
    trailing_stop: SpotOffset
    stop_limit: PriceIntent
    validity_type: str = "GOOD_FOR_THE_DAY"
    tick: Decimal = Decimal("0.01")
    price_nudge_ticks: int = 0

    def build_order_data(
        self,
        *,
        account_lookup: AccountLookup,
        spot_resolver: Optional[SpotResolver] = None,
    ) -> OrderRequest:
        """Build the SDK request for this descriptor.

        Args:
            account_lookup: Unused for equity-only TRAILING_STOP_LOSS
                descriptors; accepted for protocol compatibility.
            spot_resolver: Required — invoked exactly once to discover
                the realtime spot used to materialise the
                ``stop_limit`` floor intent. The trailing-stop distance
                itself is direction-agnostic and bypasses the resolver.

        Returns:
            A populated ``OrderRequest`` ready to feed into
            ``client.orders.calculate``.

        Raises:
            ValueError: If ``spot_resolver`` is not supplied.
        """
        if spot_resolver is None:
            raise ValueError("TrailingStopDescriptor requires a spot_resolver")
        spot = spot_resolver(
            self.asset.isin, self.asset.exchange, Decimal(str(self.units))
        )
        direction = OrderDirection(self.direction)
        stop_limit_price = _resolve_price(
            self.stop_limit,
            spot=spot,
            direction=direction,
            tick=self.tick,
            nudge_ticks=self.price_nudge_ticks,
        )
        trailing_distance, trailing_type = _trailing_stop_wire(self.trailing_stop)
        return OrderRequest(
            direction=direction,
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.TRAILING_STOP_LOSS,
            units=self.units,
            trailing_stop=float(trailing_distance),
            trailing_stop_type=trailing_type,
            stop_limit=float(stop_limit_price),
            validity_type=ValidityType(self.validity_type),
            custody_country=_equity_custody(self.asset, direction),
        )

    def build_modification(
        self,
        modification_properties: ModificationProperties,
        calculated_values: CalculatedOrder,
    ) -> Optional[ModificationRequest]:
        """Widen the SELL's ``trailing_stop`` by one unit; preserve the type.

        The mutation enlarges the trailing offset so the resting
        TRAILING_STOP_LOSS SELL drifts further from the market and
        stays unfilled through the modify and subsequent cancel. The
        order's ``trailing_stop_type`` (ABSOLUTE or PERCENTAGE, as
        declared by the descriptor) is byte-identical to the placed
        order — ``model_copy`` leaves every field not listed in
        ``update`` untouched. Returns ``None`` when the live properties
        carry no ``trailing_stop`` (defensive: a TRAILING_STOP_LOSS
        without an offset would not be a valid candidate for the
        bracket cycle, but the protocol's skip path is documented as
        the explicit no-op).

        The modification payload echoes the SELL's full
        ``currentValues`` block — ``model``, ``stopLimit``,
        ``trailingStop``, ``trailingStopType``, ``validityType``,
        ``validityDateTime`` — with only ``trailingStop`` flipped to
        the new value. The vendor's ``calculate-modification`` endpoint
        requires every current top-level field to be present even when
        its value is unchanged; sending the delta alone produces
        ``HTTP 500``.

        Args:
            modification_properties: Live properties returned by
                ``get_modification_properties`` against the resting SELL.
                Both ``order_data`` and ``current_values`` are reused.
            calculated_values: The SELL's place-time
                ``CalculatedOrder``. Read for the ``exante_request_id``
                threaded through to the downstream call.

        Returns:
            A :class:`ModificationRequest` whose ``modification_values``
            preserves every current value except ``trailing_stop`` (one
            unit larger), or ``None`` when no current trailing offset
            is present.
        """
        current_trailing = modification_properties.current_values.trailing_stop
        if current_trailing is None:
            return None
        new_trailing = float(Decimal(str(current_trailing)) + MBG_GETTEX_TRAILING_STEP)
        return ModificationRequest.model_construct(
            order_data=modification_properties.order_data,
            calculated=CalculatedModificationValues.model_construct(
                exante_request_id=calculated_values.exante_request_id,
            ),
            modification_values=modification_properties.current_values.model_copy(
                update={"trailing_stop": new_trailing},
            ),
        )
