"""Tests for the orders CLI command."""

from typing import Any

import pytest

import smartbroker_plus_api._cli._orders_cmd as orders_cmd_mod
from mockito import when
from smartbroker_plus_api._cli._app import app
from smartbroker_plus_api._models._common import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    ValidityType,
)
from smartbroker_plus_api._models._orders import Order, Orders
from smartbroker_plus_api._resources._orders_common import OrderListFilters


def _make_order(order_id: int) -> Order:
    return Order.model_validate(
        {
            "id": order_id,
            "number": f"ORD{order_id:04d}",
            "isin": "DE0001234567",
            "assetName": "Test Asset",
            "assetQuotation": AssetQuotation.UNIT,
            "instrumentType": InstrumentType.SHARE,
            "direction": OrderDirection.BUY,
            "exchange": "XETRA",
            "units": 10.0,
            "model": OrderModel.MARKET,
            "status": OrderState.OPEN,
            "validityType": ValidityType.GOOD_FOR_THE_DAY,
            "isCancellable": True,
            "isModifiable": True,
            "creationDateTime": "2024-01-01T10:00:00Z",
            "tradeCurrency": "EUR",
        }
    )


def _make_page(items: list[Order], total: int) -> Orders:
    return Orders.model_validate({"items": items, "total": total, "size": len(items)})


class _FakeOrdersV2:
    def __init__(self, pages: list[Orders]) -> None:
        self._pages = iter(pages)

    def _next_page(self) -> Orders:
        return next(self._pages)

    def get_open_orders(self, portfolio_id: str, filters: OrderListFilters) -> Orders:
        return self._next_page()

    def get_executed_orders(
        self, portfolio_id: str, filters: OrderListFilters
    ) -> Orders:
        return self._next_page()

    def get_open_and_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> Orders:
        return self._next_page()


class _FakeClient:
    def __init__(self, orders_v2: _FakeOrdersV2) -> None:
        self.orders_v2 = orders_v2


def test_orders_help(runner: Any) -> None:
    result = runner.invoke(app, ["orders", "--help"])
    assert result.exit_code == 0
    assert "list" in result.output
    assert "get" in result.output


def test_orders_list_help(runner: Any) -> None:
    result = runner.invoke(app, ["orders", "list", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output


def test_orders_get_help(runner: Any) -> None:
    result = runner.invoke(app, ["orders", "get", "--help"])
    assert result.exit_code == 0
    assert "ORDER_ID" in result.output
    assert "--portfolio" in result.output


class TestShowOrderPagination:
    def test_finds_order_on_first_page(
        self,
        runner: Any,
    ) -> None:
        target = _make_order(42)
        page = _make_page([target], total=1)
        fake_client = _FakeClient(_FakeOrdersV2([page]))
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(app, ["orders", "get", "42", "--portfolio", "P1"])

        assert result.exit_code == 0

    def test_finds_order_on_second_page(
        self,
        runner: Any,
    ) -> None:
        page1 = _make_page([_make_order(1), _make_order(2)], total=3)
        target = _make_order(99)
        page2 = _make_page([target], total=3)
        fake_client = _FakeClient(_FakeOrdersV2([page1, page2]))
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(app, ["orders", "get", "99", "--portfolio", "P1"])

        assert result.exit_code == 0

    def test_not_found_after_all_pages_returns_exit_3(
        self,
        runner: Any,
    ) -> None:
        page = _make_page([_make_order(1), _make_order(2)], total=2)
        fake_client = _FakeClient(_FakeOrdersV2([page]))
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(app, ["orders", "get", "999", "--portfolio", "P1"])

        assert result.exit_code == 3

    @pytest.mark.parametrize(
        "output_flag",
        ["--output", "-o"],
    )
    def test_list_renders_without_error(
        self,
        runner: Any,
        output_flag: str,
    ) -> None:
        page = _make_page([_make_order(1)], total=1)
        fake_client = _FakeClient(_FakeOrdersV2([page]))
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [output_flag, "table", "orders", "list", "--portfolio", "P1"],
        )

        assert result.exit_code == 0

    @pytest.mark.parametrize("fmt", ["wide", "json", "detail"])
    def test_list_renders_all_formats(
        self,
        runner: Any,
        fmt: str,
    ) -> None:
        page = _make_page([_make_order(1)], total=1)
        fake_client = _FakeClient(_FakeOrdersV2([page]))
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            ["--output", fmt, "orders", "list", "--portfolio", "P1"],
        )

        assert result.exit_code == 0

    def test_get_returns_exit_3_when_not_found(
        self,
        runner: Any,
    ) -> None:
        page = _make_page([], total=0)
        fake_client = _FakeClient(_FakeOrdersV2([page]))
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(app, ["orders", "get", "999", "--portfolio", "P1"])

        assert result.exit_code == 3
