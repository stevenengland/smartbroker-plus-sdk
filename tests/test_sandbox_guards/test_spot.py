"""Unit coverage for ``resolve_spot`` and ``resolve_spot_async``.

Drives the QUOTE-calc primary path via mockito stubs; the
sandbox-tier exercises the live path against the vendor.
"""

from __future__ import annotations

import logging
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


def _calc_response(last_price: object) -> Any:
    return SimpleNamespace(order_data=SimpleNamespace(last_price=last_price))


def _client_refusing_quote_with_last_price(last_price: object) -> Any:
    """A client whose realtime quote is refused but whose basic calc answers.

    This is the closed-venue shape observed on 2026-08-15: GETTEX
    ``calculate_realtime`` rejected with ``Kursabfrage fehlgeschlagen``
    while ``calculate`` answered normally.
    """
    orders = mock()
    when(orders).calculate_realtime(...).thenRaise(SmartbrokerApiError("refused"))
    when(orders).calculate(...).thenReturn(_calc_response(last_price))
    return SimpleNamespace(orders=orders)


class TestLastPriceFallback:
    def test_is_not_taken_unless_opted_in(self) -> None:
        """The default stays strict: a refused quote is still an error.

        On a trading day the refusal means something is wrong, and a
        silent downgrade to stale data would hide it.
        """
        client = _client_refusing_quote_with_last_price("46.14")
        with pytest.raises(SpotResolutionError):
            resolve_spot(
                client,
                isin="DE0007100000",
                exchange="GETTEX",
                units=Decimal("1"),
                portfolio_id="p1",
            )
        verify(client.orders, times=0).calculate(...)

    def test_returns_the_last_price_when_opted_in(self) -> None:
        client = _client_refusing_quote_with_last_price("46.14")
        spot = resolve_spot(
            client,
            isin="DE0007100000",
            exchange="GETTEX",
            units=Decimal("1"),
            portfolio_id="p1",
            allow_last_price=True,
        )
        assert spot == Decimal("46.14")

    def test_taking_the_fallback_is_announced(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A substituted price says so, so a run can be checked for it.

        Whether a tier priced against live quotes or against stale ones
        is otherwise indistinguishable from a green suite.
        """
        client = _client_refusing_quote_with_last_price("46.14")
        with caplog.at_level(logging.INFO, logger="sandbox.spot"):
            resolve_spot(
                client,
                isin="DE0007100000",
                exchange="GETTEX",
                units=Decimal("1"),
                portfolio_id="p1",
                allow_last_price=True,
            )

        assert "GETTEX" in caplog.text
        assert "last price" in caplog.text.lower()

    def test_the_primary_path_announces_nothing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Silence is what a live-quoted run looks like."""
        with caplog.at_level(logging.INFO, logger="sandbox.spot"):
            resolve_spot(
                _client_with_quote(46.14),
                isin="DE0007100000",
                exchange="GETTEX",
                units=Decimal("1"),
                portfolio_id="p1",
                allow_last_price=True,
            )

        assert caplog.text == ""

    def test_populates_the_cache_like_the_primary_path(self) -> None:
        client = _client_refusing_quote_with_last_price("46.14")
        cache: dict[tuple[str, str], Decimal] = {}
        resolve_spot(
            client,
            isin="DE0007100000",
            exchange="GETTEX",
            units=Decimal("1"),
            portfolio_id="p1",
            cache=cache,
            allow_last_price=True,
        )
        assert cache[("DE0007100000", "GETTEX")] == Decimal("46.14")

    def test_raises_when_the_basic_calculation_reports_no_price(self) -> None:
        client = _client_refusing_quote_with_last_price(None)
        with pytest.raises(SpotResolutionError, match="no price"):
            resolve_spot(
                client,
                isin="DE0007100000",
                exchange="GETTEX",
                units=Decimal("1"),
                portfolio_id="p1",
                allow_last_price=True,
            )

    def test_raises_when_the_basic_calculation_is_also_refused(self) -> None:
        orders = mock()
        when(orders).calculate_realtime(...).thenRaise(SmartbrokerApiError("refused"))
        when(orders).calculate(...).thenRaise(SmartbrokerApiError("also refused"))
        with pytest.raises(SpotResolutionError, match="fallback failed"):
            resolve_spot(
                SimpleNamespace(orders=orders),
                isin="DE0007100000",
                exchange="GETTEX",
                units=Decimal("1"),
                portfolio_id="p1",
                allow_last_price=True,
            )

    def test_crypto_keeps_its_own_fallback_precedence(self) -> None:
        """A crypto ISIN still routes to marketstate, not to last price."""
        orders = mock()
        when(orders).calculate_realtime(...).thenRaise(SmartbrokerApiError("refused"))
        marketstate = mock()
        when(marketstate).get_crypto_prices(...).thenReturn(
            SimpleNamespace(
                bid=SimpleNamespace(value=30000.0),
                ask=SimpleNamespace(value=30100.0),
            ),
        )
        client = SimpleNamespace(orders=orders, marketstate=marketstate)

        resolve_spot(
            client,
            isin="XC000A2YY6Q6",
            exchange="HYPHE",
            units=Decimal("0.01"),
            portfolio_id="p1",
            allow_last_price=True,
        )
        verify(client.orders, times=0).calculate(...)


class TestLastPriceFallbackAsync:
    @pytest.mark.asyncio
    async def test_async_returns_the_last_price_when_opted_in(self) -> None:
        async def _quote(*_args: object, **_kwargs: object) -> Any:
            raise SmartbrokerApiError("refused")

        async def _calc(*_args: object, **_kwargs: object) -> Any:
            return _calc_response("46.14")

        client = SimpleNamespace(
            orders=SimpleNamespace(calculate_realtime=_quote, calculate=_calc),
        )
        spot = await resolve_spot_async(
            client,
            isin="DE0007100000",
            exchange="GETTEX",
            units=Decimal("1"),
            portfolio_id="p1",
            allow_last_price=True,
        )
        assert spot == Decimal("46.14")

    @pytest.mark.asyncio
    async def test_async_still_raises_when_not_opted_in(self) -> None:
        async def _quote(*_args: object, **_kwargs: object) -> Any:
            raise SmartbrokerApiError("refused")

        client = SimpleNamespace(
            orders=SimpleNamespace(calculate_realtime=_quote),
        )
        with pytest.raises(SpotResolutionError):
            await resolve_spot_async(
                client,
                isin="DE0007100000",
                exchange="GETTEX",
                units=Decimal("1"),
                portfolio_id="p1",
            )
