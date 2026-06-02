"""Unit coverage for ``resolve_spot`` and ``resolve_spot_async``.

Drives the QUOTE-calc primary path via mockito stubs; the
sandbox-tier exercises the live path against the vendor.
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast

import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk.exceptions import SmartbrokerApiError

from tests.sandbox._guards import (  # private-import-allow: test-suite-internal helper
    SpotResolutionError,
    resolve_spot,
    resolve_spot_async,
)


def _quote_response(price: float) -> Any:
    return SimpleNamespace(order_data=SimpleNamespace(realtime_price=price))


def _client_with_quote(price: float) -> Any:
    orders = mock()
    when(orders).calculate_realtime(...).thenReturn(_quote_response(price))
    return SimpleNamespace(orders=orders)


class TestResolveSpotEquity:
    def test_returns_realtime_price_as_decimal(self) -> None:
        client = _client_with_quote(105.42)
        spot = resolve_spot(
            client,
            isin="US67066G1040",
            exchange="NAD",
            units=Decimal("1"),
            portfolio_id="p1",
        )
        assert spot == Decimal("105.42")

    def test_smartbroker_api_error_wraps_in_spot_resolution_error(self) -> None:
        orders = mock()
        when(orders).calculate_realtime(...).thenRaise(
            SmartbrokerApiError("rejected"),
        )
        client = SimpleNamespace(orders=orders)
        with pytest.raises(SpotResolutionError):
            resolve_spot(
                client,
                isin="US67066G1040",
                exchange="NAD",
                units=Decimal("1"),
                portfolio_id="p1",
            )

    def test_cache_hit_skips_vendor_call(self) -> None:
        client = _client_with_quote(100.0)
        cache: dict[tuple[str, str], Decimal] = {}
        first = resolve_spot(
            client,
            isin="US67066G1040",
            exchange="NAD",
            units=Decimal("1"),
            portfolio_id="p1",
            cache=cache,
        )
        second = resolve_spot(
            client,
            isin="US67066G1040",
            exchange="NAD",
            units=Decimal("1"),
            portfolio_id="p1",
            cache=cache,
        )
        assert first == second == Decimal("100")
        verify(client.orders, times=1).calculate_realtime(...)


class TestResolveSpotCrypto:
    def test_quote_success_returns_realtime_price(self) -> None:
        client = _client_with_quote(50000.0)
        spot = resolve_spot(
            cast(Any, SimpleNamespace(orders=client.orders, marketstate=mock())),
            isin="XC000A2YY6Q6",
            exchange="HYPHE",
            units=Decimal("0.01"),
            portfolio_id="p1",
        )
        assert spot == Decimal("50000")

    def test_quote_rejection_falls_through_to_crypto_prices(self) -> None:
        orders = mock()
        marketstate = mock()
        when(orders).calculate_realtime(...).thenRaise(
            SmartbrokerApiError("crypto QUOTE unsupported"),
        )
        state = SimpleNamespace(
            bid=SimpleNamespace(value=30000.0),
            ask=SimpleNamespace(value=30100.0),
        )
        when(marketstate).get_crypto_prices("XC000A2YY6Q6").thenReturn(state)
        client = SimpleNamespace(orders=orders, marketstate=marketstate)

        spot = resolve_spot(
            client,
            isin="XC000A2YY6Q6",
            exchange="HYPHE",
            units=Decimal("0.01"),
            portfolio_id="p1",
        )
        assert spot == Decimal("30050")

    def test_quote_and_fallback_both_failing_raises(self) -> None:
        orders = mock()
        marketstate = mock()
        when(orders).calculate_realtime(...).thenRaise(
            SmartbrokerApiError("QUOTE unsupported"),
        )
        when(marketstate).get_crypto_prices(...).thenRaise(
            SmartbrokerApiError("not found"),
        )
        client = SimpleNamespace(orders=orders, marketstate=marketstate)
        with pytest.raises(SpotResolutionError):
            resolve_spot(
                client,
                isin="XC000A2YY6Q6",
                exchange="HYPHE",
                units=Decimal("0.01"),
                portfolio_id="p1",
            )


class TestResolveSpotAsync:
    @pytest.mark.asyncio
    async def test_async_returns_realtime_price(self) -> None:
        async def _calc(*_args: object, **_kwargs: object) -> Any:
            return _quote_response(99.5)

        orders = SimpleNamespace(calculate_realtime=_calc)
        client = SimpleNamespace(orders=orders)
        spot = await resolve_spot_async(
            client,
            isin="US67066G1040",
            exchange="NAD",
            units=Decimal("1"),
            portfolio_id="p1",
        )
        assert spot == Decimal("99.5")

    @pytest.mark.asyncio
    async def test_async_wraps_smartbroker_api_error(self) -> None:
        async def _calc(*_args: object, **_kwargs: object) -> Any:
            raise SmartbrokerApiError("rejected")

        orders = SimpleNamespace(calculate_realtime=_calc)
        client = SimpleNamespace(orders=orders)
        with pytest.raises(SpotResolutionError):
            await resolve_spot_async(
                client,
                isin="US67066G1040",
                exchange="NAD",
                units=Decimal("1"),
                portfolio_id="p1",
            )
