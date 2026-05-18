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
from typing import Callable, Optional, Protocol, Union

from smartbroker_plus_sdk.trading import (
    OrderDirection,
    OrderModel,
    OrderRequest,
    RealtimeOrderRequest,
    TrailingStopType,
    ValidityType,
)

from tests.sandbox._guards import PriceIntent, resolve_intent
from tests.sandbox.mutating._assets import _AssetRef

AccountLookup = Callable[[str], Optional[str]]
SpotResolver = Callable[[str, str, Decimal], Decimal]

OrderPayload = Union[OrderRequest, RealtimeOrderRequest]


class OrderDescriptor(Protocol):
    """Structural type for sandbox mutating-tier order descriptors."""

    @property
    def name(self) -> str:
        """Stable identifier used in test ids and logs."""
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
        custody_country: Optional[str] = None
        account_number: Optional[str] = None
        if self.asset.asset_class == "CRYPTO":
            account_number = account_lookup("CRYPTO")
            if account_number is None:
                raise ValueError(
                    "crypto descriptor requires account number lookup",
                )
            custody_country = self.asset.custody_country
        return OrderRequest(
            direction=OrderDirection(self.direction),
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
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef
    limit: PriceIntent
    validity_type: str = "GOOD_FOR_THE_DAY"
    tick: Decimal = Decimal("0.01")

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
        limit_price = resolve_intent(
            self.limit,
            spot=spot,
            direction=direction,
            tick=self.tick,
        )
        return OrderRequest(
            direction=direction,
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.LIMIT,
            units=self.units,
            limit=float(limit_price),
            validity_type=ValidityType(self.validity_type),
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
        stop_limit: Stop trigger price. Should be well below market so
            the trigger does not fire immediately.
        validity_type: Order validity period. Defaults to
            ``"GOOD_FOR_THE_DAY"``.
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef
    stop_limit: float
    validity_type: str = "GOOD_FOR_THE_DAY"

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

        Returns:
            A populated ``OrderRequest`` ready to feed into
            ``client.orders.calculate``.
        """
        return OrderRequest(
            direction=OrderDirection(self.direction),
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.STOP_MARKET,
            units=self.units,
            stop_limit=self.stop_limit,
            validity_type=ValidityType(self.validity_type),
        )


@dataclass(frozen=True)
class StopLimitDescriptor:
    """Happy-path STOP_LIMIT order descriptor.

    Args:
        name: Stable identifier used in test ids and logs.
        direction: ``"BUY"`` or ``"SELL"``.
        units: Number of units / nominal amount.
        asset: Curated asset reference (equity only).
        stop_limit: Stop trigger price.
        limit: Limit price for the order triggered at stop.
        validity_type: Order validity period. Defaults to
            ``"GOOD_FOR_THE_DAY"``.
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef
    stop_limit: float
    limit: float
    validity_type: str = "GOOD_FOR_THE_DAY"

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

        Returns:
            A populated ``OrderRequest`` ready to feed into
            ``client.orders.calculate``.
        """
        return OrderRequest(
            direction=OrderDirection(self.direction),
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.STOP_LIMIT,
            units=self.units,
            stop_limit=self.stop_limit,
            limit=self.limit,
            validity_type=ValidityType(self.validity_type),
        )


@dataclass(frozen=True)
class OcoDescriptor:
    """Happy-path ONE_CANCELS_THE_OTHER (OCO) order descriptor.

    Args:
        name: Stable identifier used in test ids and logs.
        direction: ``"BUY"`` or ``"SELL"``.
        units: Number of units / nominal amount.
        asset: Curated asset reference (equity only).
        limit: Limit price. For a BUY, should be well below market so
            the limit leg queues rather than fills immediately.
        stop_limit: Stop-limit price. For a BUY, should be well above
            market so the stop leg queues rather than triggers
            immediately.
        validity_type: Order validity period. Defaults to
            ``"GOOD_FOR_THE_DAY"``.
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef
    limit: float
    stop_limit: float
    validity_type: str = "GOOD_FOR_THE_DAY"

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

        Returns:
            A populated ``OrderRequest`` ready to feed into
            ``client.orders.calculate``.
        """
        return OrderRequest(
            direction=OrderDirection(self.direction),
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.ONE_CANCELS_THE_OTHER,
            units=self.units,
            limit=self.limit,
            stop_limit=self.stop_limit,
            validity_type=ValidityType(self.validity_type),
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
        return RealtimeOrderRequest(
            direction=OrderDirection(self.direction),
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.QUOTE,
            units=self.units,
        )


@dataclass(frozen=True)
class TrailingStopDescriptor:
    """Happy-path TRAILING_STOP_LOSS order descriptor.

    Args:
        name: Stable identifier used in test ids and logs.
        direction: ``"BUY"`` or ``"SELL"``.
        units: Number of units / nominal amount.
        asset: Curated asset reference (equity only).
        trailing_stop: Trailing distance (absolute or percentage).
        trailing_stop_type: ``"ABSOLUTE"`` or ``"PERCENTAGE"``.
        stop_limit: Floor price for the trailing stop order.
        validity_type: Order validity period. Defaults to
            ``"GOOD_FOR_THE_DAY"``.
    """

    name: str
    direction: str
    units: float
    asset: _AssetRef
    trailing_stop: float
    trailing_stop_type: str
    stop_limit: float
    validity_type: str = "GOOD_FOR_THE_DAY"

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

        Returns:
            A populated ``OrderRequest`` ready to feed into
            ``client.orders.calculate``.
        """
        return OrderRequest(
            direction=OrderDirection(self.direction),
            isin=self.asset.isin,
            exchange=self.asset.exchange,
            model=OrderModel.TRAILING_STOP_LOSS,
            units=self.units,
            trailing_stop=self.trailing_stop,
            trailing_stop_type=TrailingStopType(self.trailing_stop_type),
            stop_limit=self.stop_limit,
            validity_type=ValidityType(self.validity_type),
        )
