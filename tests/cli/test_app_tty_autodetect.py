"""Tests for CLI-wide TTY stdout autodetect (#311)."""

from __future__ import annotations

import json
from typing import Any

import click
import pytest

import smartbroker_plus_sdk._cli._app as app_mod
import smartbroker_plus_sdk._cli._orders_cmd as orders_cmd_mod
from mockito import mock, when
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._models._common import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    OrderStateScope,
    ValidityType,
)
from smartbroker_plus_sdk._models._orders import Order, Orders
from smartbroker_plus_sdk._resources._orders_requests import OrderListFilters


def _make_order() -> Order:
    return Order.model_validate(
        {
            "id": 1,
            "number": "ORD0001",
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


class _FakeOrdersList:
    def list(
        self,
        _portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: str | None = None,
        include_partial_executions: bool = False,
    ) -> Orders:
        return Orders.model_validate({"items": [_make_order()], "total": 1, "size": 1})


class _FakeClient:
    def __init__(self) -> None:
        self.orders = _FakeOrdersList()


_LIST_ARGS = ["orders", "list", "--portfolio", "P1"]


class TestTtyAutodetect:
    def test_non_tty_without_output_flag_emits_json(self, runner: Any) -> None:
        """AC1: CliRunner (non-TTY stdout), no -o → JSON."""
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient())

        result = runner.invoke(app, _LIST_ARGS)

        assert result.exit_code == 0
        json.loads(result.output)

    def test_tty_without_output_flag_emits_table(self, runner: Any) -> None:
        """AC2: TTY stdout, no -o → table (not JSON)."""
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient())
        when(app_mod)._is_tty().thenReturn(True)

        result = runner.invoke(app, _LIST_ARGS)

        assert result.exit_code == 0
        with pytest.raises(json.JSONDecodeError):
            json.loads(result.output)

    def test_explicit_short_flag_table_overrides_non_tty(self, runner: Any) -> None:
        """AC3: explicit -o table in non-TTY → table (autodetect does not override)."""
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient())

        result = runner.invoke(app, ["-o", "table", *_LIST_ARGS])

        assert result.exit_code == 0
        with pytest.raises(json.JSONDecodeError):
            json.loads(result.output)

    def test_long_form_equals_flag_treated_as_explicit(self, runner: Any) -> None:
        """AC4: --output=table (long form, = syntax) in non-TTY → table, same as -o table."""
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient())

        result = runner.invoke(app, ["--output=table", *_LIST_ARGS])

        assert result.exit_code == 0
        with pytest.raises(json.JSONDecodeError):
            json.loads(result.output)


class TestIsTty:
    """Direct tests for _is_tty() — the stdout-stream TTY probe."""

    def test_returns_true_when_stdout_stream_is_a_tty(self) -> None:
        """_is_tty() reports True when the click stdout stream is a TTY."""
        stream = mock()
        when(stream).isatty().thenReturn(True)
        when(click).get_text_stream("stdout").thenReturn(stream)

        assert app_mod._is_tty() is True

    def test_returns_false_when_stdout_stream_is_not_a_tty(self) -> None:
        """_is_tty() reports False when the click stdout stream is not a TTY."""
        stream = mock()
        when(stream).isatty().thenReturn(False)
        when(click).get_text_stream("stdout").thenReturn(stream)

        assert app_mod._is_tty() is False
