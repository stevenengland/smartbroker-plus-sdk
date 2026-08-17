"""Tests for the orders CLI command."""

import json
from typing import Any, Optional

import smartbroker_plus_sdk._cli._orders_cmd as orders_cmd_mod
from mockito import unstub, verify, when
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError
from smartbroker_plus_sdk._cli._order_views import ORDER_VIEW
from smartbroker_plus_sdk._cli._output import render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._cli._two_factor_resolver import TWO_FACTOR_MISSING_POINTER
from smartbroker_plus_sdk import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    OrderStateScope,
    ValidityType,
)
from smartbroker_plus_sdk._models._common import StatusDetail
from smartbroker_plus_sdk import CalculationResponse, Order, OrderRequest, Orders
from smartbroker_plus_sdk import OrderListFilters
from tests._order_fixtures import (  # private-import-allow: test-suite-internal helper
    BOOKING_NUMBER,
    make_depot_booking,
)
from tests.cli._help_assertions import (  # private-import-allow: test-suite-internal helper
    assert_help_documents,
    assert_help_omits,
)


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


class _FakeOrdersGet:
    def __init__(self, result: Orders) -> None:
        self._result = result
        self.last_portfolio_id: Optional[str] = None
        self.last_order_number: Optional[str] = None
        self.call_count = 0

    def get(
        self,
        portfolio_id: str,
        order_number: str,
        *,
        account_number: Optional[str] = None,
    ) -> Orders:
        self.last_portfolio_id = portfolio_id
        self.last_order_number = order_number
        self.call_count += 1
        return self._result


class _FakeOrdersGetByInternalId:
    def __init__(self, result: Order) -> None:
        self._result = result
        self.last_portfolio_id: Optional[str] = None
        self.last_internal_id: Optional[int] = None
        self.call_count = 0

    def get_by_internal_id(self, portfolio_id: str, internal_id: int) -> Order:
        self.last_portfolio_id = portfolio_id
        self.last_internal_id = internal_id
        self.call_count += 1
        return self._result


class _FakeOrdersList:
    def __init__(self, pages: list[Orders]) -> None:
        self._pages = iter(pages)
        self.last_scope: Optional[OrderStateScope] = None
        self.last_filters: Optional[OrderListFilters] = None
        self.last_account_number: Optional[str] = None
        self.last_include_partial_executions: bool = False

    def list(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: str | None = None,
        include_partial_executions: bool = False,
    ) -> Orders:
        self.last_scope = scope
        self.last_filters = filters
        self.last_account_number = account_number
        self.last_include_partial_executions = include_partial_executions
        return next(self._pages)


def _make_calc_response(
    direction: OrderDirection = OrderDirection.BUY,
) -> CalculationResponse:
    return CalculationResponse.model_validate(
        {
            "orderData": {
                "orderType": "MARKET",
                "buyingPower": "10000.00",
                "isin": "US67066G1040",
                "securityIdentifier": "US67066G1040",
                "depotNumber": "12345",
                "accountNumberForPayment": "67890",
                "exchange": "NAD",
                "transactionDirection": direction.value,
                "exanteRequestid": "req-001",
                "validity": "GOOD_FOR_THE_DAY",
                "quotation": "UNIT",
                "custodyCountry": "DE",
                "tradeCurrency": "EUR",
                "numbers": 10.0,
            },
            "fees": [],
        }
    )


class _FakeOrdersCalculate:
    def __init__(self, response: CalculationResponse) -> None:
        self._response = response
        self.last_request: OrderRequest | None = None

    def calculate(
        self, portfolio_id: str, request: OrderRequest
    ) -> CalculationResponse:
        self.last_request = request
        return self._response


class _FakeOrdersPlace:
    def __init__(self, result: Order) -> None:
        self._result = result
        self.last_portfolio_id: Optional[str] = None
        self.last_order_data: Optional[object] = None
        self.call_count = 0

    def place(self, portfolio_id: str, order_data: object) -> Order:
        self.last_portfolio_id = portfolio_id
        self.last_order_data = order_data
        self.call_count += 1
        return self._result


def _make_raw_calc_response() -> dict[str, object]:
    return {
        "orderData": {
            "orderType": "MARKET",
            "buyingPower": "10000.00",
            "isin": "US0378331005",
            "securityIdentifier": "US0378331005",
            "depotNumber": "12345",
            "accountNumberForPayment": "67890",
            "exchange": "EDG",
            "transactionDirection": "BUY",
            "exanteRequestid": "req-001",
            "validity": "GOOD_FOR_THE_DAY",
            "quotation": "UNIT",
            "custodyCountry": "DE",
            "tradeCurrency": "EUR",
            "numbers": 1.0,
            "totalFee": "0.99",
            "settleAmount": "52.32",
        },
        "fees": [],
    }


class _FakeOrdersCancel:
    def __init__(self) -> None:
        self.last_portfolio_id: Optional[str] = None
        self.last_order_number: Optional[str] = None
        self.call_count = 0

    def cancel(self, portfolio_id: str, order_number: str) -> None:
        self.last_portfolio_id = portfolio_id
        self.last_order_number = order_number
        self.call_count += 1


class _FakeOrdersSearch:
    def __init__(self, orders: list[Order]) -> None:
        self._orders = orders
        self.last_scope: Optional[OrderStateScope] = None
        self.last_filters: Optional[OrderListFilters] = None

    def iter_all(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: str | None = None,
        page_size: int = 100,
    ) -> Any:
        self.last_scope = scope
        self.last_filters = filters
        return iter(self._orders)


class _FakeClient:
    def __init__(
        self,
        orders: (
            _FakeOrdersGet
            | _FakeOrdersGetByInternalId
            | _FakeOrdersList
            | _FakeOrdersCalculate
            | _FakeOrdersPlace
            | _FakeOrdersCancel
            | _FakeOrdersSearch
        ),
    ) -> None:
        self.orders = orders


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
    assert_help_documents(result.output, "ORDER_NUMBER")
    assert_help_omits(result.output, "ORDER_ID")
    assert "--portfolio" in result.output


class TestShowOrder:
    def test_get_retrieves_order_via_dedicated_endpoint(self, runner: Any) -> None:
        target = _make_order(42)
        fake_orders = _FakeOrdersGet(result=_make_page([target], total=1))
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(app, ["orders", "get", "ORD0042", "--portfolio", "P1"])

        assert result.exit_code == 0, result.output
        assert fake_orders.call_count == 1
        assert fake_orders.last_portfolio_id == "P1"
        assert fake_orders.last_order_number == "ORD0042"

    def test_not_found_reports_message_naming_order_number(self, runner: Any) -> None:
        fake_orders = _FakeOrdersGet(result=_make_page([], total=0))
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(app, ["orders", "get", "999", "--portfolio", "P1"])

        assert result.exit_code == 3
        assert "No order with number 999 found." in (result.output + result.stderr)

    def test_not_found_on_transport_404_reports_message(self, runner: Any) -> None:
        from smartbroker_plus_sdk import NotFoundError

        fake_orders = _FakeOrdersGet(result=_make_page([], total=0))
        when(fake_orders).get(...).thenRaise(NotFoundError("order not found"))
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(app, ["orders", "get", "999", "--portfolio", "P1"])

        assert result.exit_code == 3
        assert "No order with number 999 found." in (result.output + result.stderr)


def test_orders_get_by_id_help(runner: Any) -> None:
    result = runner.invoke(app, ["orders", "get-by-id", "--help"])
    assert result.exit_code == 0
    assert_help_documents(result.output, "INTERNAL_ID")
    assert "--portfolio" in result.output


class TestShowOrderByInternalId:
    def test_the_internal_id_reaches_the_resource_as_an_int(self, runner: Any) -> None:
        fake_orders = _FakeOrdersGetByInternalId(result=_make_order(8243697))
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        result = runner.invoke(
            app, ["orders", "get-by-id", "8243697", "--portfolio", "P1"]
        )

        assert result.exit_code == 0, result.output
        assert fake_orders.call_count == 1
        assert fake_orders.last_portfolio_id == "P1"
        assert fake_orders.last_internal_id == 8243697

    def test_a_non_numeric_internal_id_is_rejected_by_the_parser(
        self, runner: Any
    ) -> None:
        fake_orders = _FakeOrdersGetByInternalId(result=_make_order(1))
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        result = runner.invoke(
            app, ["orders", "get-by-id", "not-a-number", "--portfolio", "P1"]
        )

        assert result.exit_code != 0
        assert fake_orders.call_count == 0

    def test_not_found_reports_message_naming_the_internal_id(
        self, runner: Any
    ) -> None:
        from smartbroker_plus_sdk import NotFoundError

        fake_orders = _FakeOrdersGetByInternalId(result=_make_order(1))
        when(fake_orders).get_by_internal_id(...).thenRaise(
            NotFoundError("order not found")
        )
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        result = runner.invoke(app, ["orders", "get-by-id", "999", "--portfolio", "P1"])

        assert result.exit_code == 3
        assert "No order with internal id 999 found." in (result.output + result.stderr)


class TestListOrders:
    def test_list_renders_without_error(self, runner: Any) -> None:
        page = _make_page([_make_order(1)], total=1)
        fake_client = _FakeClient(_FakeOrdersList([page]))
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(app, ["orders", "list", "--portfolio", "P1"])

        assert result.exit_code == 0

    def test_list_state_open_flag(self, runner: Any) -> None:
        page = _make_page([_make_order(1)], total=1)
        fake_client = _FakeClient(_FakeOrdersList([page]))
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app, ["orders", "list", "--portfolio", "P1", "--state", "open"]
        )

        assert result.exit_code == 0

    def test_list_state_executed_flag(self, runner: Any) -> None:
        page = _make_page([_make_order(1)], total=1)
        fake_client = _FakeClient(_FakeOrdersList([page]))
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app, ["orders", "list", "--portfolio", "P1", "--state", "executed"]
        )

        assert result.exit_code == 0

    def test_list_state_all_flag(self, runner: Any) -> None:
        page = _make_page([_make_order(1)], total=1)
        fake_client = _FakeClient(_FakeOrdersList([page]))
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app, ["orders", "list", "--portfolio", "P1", "--state", "all"]
        )

        assert result.exit_code == 0

    def test_list_rejects_old_boolean_flag(self, runner: Any) -> None:
        result = runner.invoke(app, ["orders", "list", "--portfolio", "P1", "--open"])

        assert result.exit_code != 0

    def test_list_renders_all_formats(self, runner: Any) -> None:
        for fmt in ("wide", "json", "detail", "table"):
            page = _make_page([_make_order(1)], total=1)
            fake_client = _FakeClient(_FakeOrdersList([page]))
            when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

            result = runner.invoke(
                app,
                ["--output", fmt, "orders", "list", "--portfolio", "P1"],
            )

            assert result.exit_code == 0


class TestListOrdersServerFilters:
    def _run(self, runner: Any, args: list[str]) -> _FakeOrdersList:
        fake_list = _FakeOrdersList([_make_page([_make_order(1)], total=1)])
        fake_client = _FakeClient(fake_list)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(app, ["orders", "list", "--portfolio", "P1"] + args)

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_list.last_filters is not None
        return fake_list

    def test_account_and_partial_executions_reach_v2(self, runner: Any) -> None:
        fake_list = _FakeOrdersList([_make_page([_make_order(1)], total=1)])
        fake_client = _FakeClient(fake_list)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "list",
                "--portfolio",
                "P1",
                "--account",
                "ACC-9",
                "--with-partial-executions",
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_list.last_account_number == "ACC-9"
        assert fake_list.last_include_partial_executions is True

    def test_direction_flag_maps_to_filters(self, runner: Any) -> None:
        from smartbroker_plus_sdk import OrderDirectionFilter

        fake_list = self._run(runner, ["--direction", "buy"])
        assert fake_list.last_filters is not None
        assert fake_list.last_filters.order_direction == OrderDirectionFilter.BUY

    def test_direction_omitted_defaults_to_all(self, runner: Any) -> None:
        from smartbroker_plus_sdk import OrderDirectionFilter

        fake_list = self._run(runner, [])
        assert fake_list.last_filters is not None
        assert fake_list.last_filters.order_direction == OrderDirectionFilter.ALL

    def test_order_states_repeatable_maps_to_filters(self, runner: Any) -> None:
        fake_list = self._run(
            runner, ["--order-states", "open", "--order-states", "executed"]
        )
        assert fake_list.last_filters is not None
        assert fake_list.last_filters.order_states == [
            OrderState.OPEN,
            OrderState.EXECUTED,
        ]

    def test_number_flag_maps_to_filters(self, runner: Any) -> None:
        fake_list = self._run(runner, ["--number", "ORD0042"])
        assert fake_list.last_filters is not None
        assert fake_list.last_filters.number == "ORD0042"

    def test_from_and_to_dates_map_to_filters(self, runner: Any) -> None:
        from datetime import date

        fake_list = self._run(runner, ["--from", "2024-01-01", "--to", "2024-12-31"])
        assert fake_list.last_filters is not None
        assert fake_list.last_filters.from_date == date(2024, 1, 1)
        assert fake_list.last_filters.to_date == date(2024, 12, 31)

    def test_invalid_from_date_rejected(self, runner: Any) -> None:
        fake_list = _FakeOrdersList([_make_page([], total=0)])
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_list))

        result = runner.invoke(
            app,
            ["orders", "list", "--portfolio", "P1", "--from", "01-01-2024"],
        )

        assert result.exit_code == 2

    def test_sort_direction_flag_maps_to_filters(self, runner: Any) -> None:
        from smartbroker_plus_sdk import SortDirection

        fake_list = self._run(runner, ["--sort-direction", "desc"])
        assert fake_list.last_filters is not None
        assert fake_list.last_filters.sort_direction == SortDirection.DESC

    def test_sort_columns_repeatable_maps_to_filters(self, runner: Any) -> None:
        fake_list = self._run(
            runner,
            ["--sort-columns", "creationDateTime", "--sort-columns", "isin"],
        )
        assert fake_list.last_filters is not None
        assert fake_list.last_filters.sort_columns == ["creationDateTime", "isin"]

    def test_state_and_order_states_combine(self, runner: Any) -> None:
        fake_list = self._run(
            runner, ["--state", "executed", "--order-states", "executed"]
        )
        assert fake_list.last_scope == OrderStateScope.EXECUTED
        assert fake_list.last_filters is not None
        assert fake_list.last_filters.order_states == [OrderState.EXECUTED]

    def test_filters_omitted_stay_none(self, runner: Any) -> None:
        fake_list = self._run(runner, [])
        assert fake_list.last_filters is not None
        assert fake_list.last_filters.order_states is None
        assert fake_list.last_filters.number is None
        assert fake_list.last_filters.from_date is None
        assert fake_list.last_filters.to_date is None
        assert fake_list.last_filters.sort_direction is None
        assert fake_list.last_filters.sort_columns is None


def _make_order_wide() -> Order:
    return Order.model_validate(
        {
            "id": 99,
            "number": "ORD0099",
            "isin": "DE0001234567",
            "assetName": "Test Asset",
            "assetShortCode": "TSTSH",
            "assetQuotation": AssetQuotation.UNIT,
            "instrumentType": InstrumentType.SHARE,
            "direction": OrderDirection.BUY,
            "exchange": "XETRA",
            "units": 5.0,
            "model": OrderModel.LIMIT,
            "status": OrderState.OPEN,
            "statusDetail": StatusDetail.CANCELLATION_REQUESTED,
            "validityType": ValidityType.GOOD_FOR_THE_DAY,
            "validityDateTime": "2024-12-31T23:59:00Z",
            "isCancellable": True,
            "isModifiable": True,
            "creationDateTime": "2024-01-01T10:00:00Z",
            "tradeCurrency": "EUR",
            "executionPrice": 42.5,
            "executionDateTime": "2024-01-02T09:30:00Z",
            "fee": 3.99,
        }
    )


def _render_orders(rows: list[Order], output_format: OutputFormat) -> str:
    import smartbroker_plus_sdk._cli._output as _output_mod
    from io import StringIO

    from rich.console import Console

    buf = StringIO()
    orig = _output_mod._console
    _output_mod._console = Console(
        file=buf, width=300, no_color=True, force_terminal=False, legacy_windows=False
    )
    try:
        cli_ctx = CliContext(output_format=output_format)
        render_list(cli_ctx, rows, total=len(rows), view=ORDER_VIEW)
        return buf.getvalue()
    finally:
        _output_mod._console = orig


def _cell_under(output: str, header: str, row_marker: str) -> str:
    """Return the cell of *header*'s column on the row carrying *row_marker*.

    The console pins everything Rich would otherwise sense from the
    environment: ``no_color`` and ``force_terminal`` keep the cells free of
    styling even under ``FORCE_COLOR``, and ``legacy_windows`` keeps the box
    characters the same on every operating system. Rich therefore separates
    the cells with a vertical rule — heavy on the header row, light on the
    body — and the column can be located by index rather than by searching
    the whole rendering for a substring.
    """

    def cells(line: str) -> list[str]:
        return [cell.strip() for cell in line.replace("┃", "│").split("│")]

    lines = output.splitlines()
    header_line = next((line for line in lines if header in line), None)
    assert header_line is not None, f"no header row carrying {header!r}"
    header_cells = cells(header_line)
    assert header in header_cells, f"{header!r} is not a column of its own"
    row_line = next((line for line in lines if row_marker in line), None)
    assert row_line is not None, f"no row carrying {row_marker!r}"
    return cells(row_line)[header_cells.index(header)]


def test_orders_list_wide_columns() -> None:
    output = _render_orders([_make_order_wide()], OutputFormat.WIDE)

    for header in (
        "Asset Short Code",
        "Execution Price",
        "Execution Datetime",
        "Fee",
        "Validity Datetime",
        "Status Detail",
    ):
        assert header in output, f"Missing wide column header: {header!r}"


def test_orders_list_standard_shows_number_after_id() -> None:
    output = _render_orders([_make_order_wide()], OutputFormat.TABLE)

    assert "Number" in output, "Missing Number column header"
    assert "ORD0099" in output, "Missing order number value"
    assert output.index("ID") < output.index("Number") < output.index("ISIN")


def test_orders_list_wide_shows_number_after_id() -> None:
    output = _render_orders([_make_order_wide()], OutputFormat.WIDE)

    assert "Number" in output, "Missing Number column header"
    assert "ORD0099" in output, "Missing order number value"
    assert output.index("ID") < output.index("Number") < output.index("ISIN")


class TestRenderingAnOrderWithoutAnExchange:
    """An absent exchange reaches the user as the empty marker, never None."""

    def test_wide_output_never_prints_none(self) -> None:
        output = _render_orders([make_depot_booking()], OutputFormat.WIDE)

        assert BOOKING_NUMBER in output, "Missing the booking's order number"
        assert "None" not in output

    def test_wide_output_marks_the_absent_exchange(self) -> None:
        output = _render_orders([make_depot_booking()], OutputFormat.WIDE)

        assert _cell_under(output, "Exchange", BOOKING_NUMBER) == "-"

    def test_detail_output_omits_the_exchange_entirely(self) -> None:
        """The detail view carries no ``Exchange`` line, by decision D4.

        Adding one would give every order's detail output a line it did not
        have before, which the slice's own criterion forbids. No absent
        exchange can therefore reach the user through this view, and this
        test is what pins that — not the wide-column guard beside it.
        """
        output = _render_orders([make_depot_booking()], OutputFormat.DETAIL)

        assert "Exchange" not in output
        assert "None" not in output

    def test_wide_output_keeps_a_present_exchange(self) -> None:
        output = _render_orders([_make_order_wide()], OutputFormat.WIDE)

        assert _cell_under(output, "Exchange", "ORD0099") == "XETRA"


# ---------------------------------------------------------------------------
# Calculate tests
# ---------------------------------------------------------------------------


class TestCalculateOrder:

    def test_invalid_direction_rejected(self, runner: Any) -> None:
        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
                "--exchange",
                "NAD",
                "--direction",
                "xyz",
                "--units",
                "1",
            ],
        )
        assert result.exit_code == 2

    def test_buy_returns_calculation(self, runner: Any) -> None:
        calc_response = _make_calc_response(OrderDirection.BUY)
        fake_orders = _FakeOrdersCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
                "--exchange",
                "NAD",
                "--direction",
                "buy",
                "--units",
                "1",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.direction == OrderDirection.BUY

    def test_sell_wires_sell_direction(self, runner: Any) -> None:
        calc_response = _make_calc_response(OrderDirection.SELL)
        fake_orders = _FakeOrdersCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
                "--exchange",
                "NAD",
                "--direction",
                "sell",
                "--units",
                "1",
                "--custody-country",
                "DE",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.direction == OrderDirection.SELL

    def test_direction_input_round_trips_to_wire_direction(self, runner: Any) -> None:
        direction_pairs = (
            ("buy", OrderDirection.BUY),
            ("sell", OrderDirection.SELL),
        )
        for input_val, expected in direction_pairs:
            calc_response = _make_calc_response(expected)
            fake_orders = _FakeOrdersCalculate(calc_response)
            fake_client = _FakeClient(fake_orders)
            when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

            result = runner.invoke(
                app,
                [
                    "orders",
                    "calculate",
                    "--portfolio",
                    "P1",
                    "--isin",
                    "US67066G1040",
                    "--exchange",
                    "NAD",
                    "--direction",
                    input_val,
                    "--units",
                    "1",
                    "--custody-country",
                    "DE",
                ],
            )

            assert result.exit_code == 0
            assert fake_orders.last_request is not None
            assert fake_orders.last_request.direction == expected
            unstub()

    def test_sell_with_custody_country(self, runner: Any) -> None:
        calc_response = _make_calc_response(OrderDirection.SELL)
        fake_orders = _FakeOrdersCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
                "--exchange",
                "NAD",
                "--direction",
                "sell",
                "--custody-country",
                "DE",
                "--units",
                "1",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.custody_country == "DE"

    def test_crypto_buy_with_account_number(self, runner: Any) -> None:
        calc_response = _make_calc_response(OrderDirection.BUY)
        fake_orders = _FakeOrdersCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "XC000A2YY6Q6",
                "--exchange",
                "NAD",
                "--direction",
                "buy",
                "--custody-country",
                "DE_CRYPTO",
                "--account-number",
                "CRYPTO-001",
                "--units",
                "1",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.custody_country == "DE_CRYPTO"
        assert fake_orders.last_request.account_number == "CRYPTO-001"

    def test_tsl_happy_path(self, runner: Any) -> None:
        calc_response = _make_calc_response(OrderDirection.BUY)
        fake_orders = _FakeOrdersCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
                "--exchange",
                "NAD",
                "--direction",
                "buy",
                "--units",
                "1",
                "--model",
                "trailing_stop_loss",
                "--trailing-stop",
                "10",
                "--trailing-stop-type",
                "absolute",
                "--stop-limit",
                "30",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.trailing_stop == 10
        assert fake_orders.last_request.trailing_stop_type is not None
        assert fake_orders.last_request.trailing_stop_type.value == "ABSOLUTE"
        assert fake_orders.last_request.stop_limit == 30

    def test_good_for_date_with_validity_datetime(self, runner: Any) -> None:
        calc_response = _make_calc_response(OrderDirection.BUY)
        fake_orders = _FakeOrdersCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
                "--exchange",
                "NAD",
                "--direction",
                "buy",
                "--units",
                "1",
                "--validity-type",
                "good_for_date",
                "--validity-date-time",
                "2026-12-31T17:00:00Z",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.validity_date_time == "2026-12-31T17:00:00Z"

    def test_undefined_validity_type_is_accepted(self, runner: Any) -> None:
        calc_response = _make_calc_response(OrderDirection.BUY)
        fake_orders = _FakeOrdersCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
                "--exchange",
                "NAD",
                "--direction",
                "buy",
                "--units",
                "1",
                "--validity-type",
                "undefined",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.validity_type == ValidityType.UNDEFINED

    def test_flags_omitted_sends_none(self, runner: Any) -> None:
        calc_response = _make_calc_response(OrderDirection.BUY)
        fake_orders = _FakeOrdersCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
                "--exchange",
                "NAD",
                "--direction",
                "buy",
                "--units",
                "1",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.custody_country is None
        assert fake_orders.last_request.account_number is None
        assert fake_orders.last_request.trailing_stop is None
        assert fake_orders.last_request.trailing_stop_type is None
        assert fake_orders.last_request.validity_date_time is None

    def test_vendor_4xx_surfaces_through_cli(self, runner: Any) -> None:
        from smartbroker_plus_sdk import ValidationError

        calc_response = _make_calc_response(OrderDirection.BUY)
        fake_orders = _FakeOrdersCalculate(calc_response)
        when(fake_orders).calculate(...).thenRaise(
            ValidationError("Invalid custody country")
        )
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
                "--exchange",
                "NAD",
                "--direction",
                "buy",
                "--custody-country",
                "INVALID",
                "--units",
                "1",
            ],
        )

        assert result.exit_code != 0

    def test_market_buy_with_explicit_model_flag(self, runner: Any) -> None:
        calc_response = _make_calc_response(OrderDirection.BUY)
        fake_orders = _FakeOrdersCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "DE0007100000",
                "--exchange",
                "GETTEX",
                "--direction",
                "buy",
                "--units",
                "1",
                "--model",
                "MARKET",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.model == OrderModel.MARKET
        assert fake_orders.last_request.direction == OrderDirection.BUY

    def test_limit_buy_dispatches(self, runner: Any) -> None:
        calc_response = _make_calc_response(OrderDirection.BUY)
        fake_orders = _FakeOrdersCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "DE0007100000",
                "--exchange",
                "GETTEX",
                "--direction",
                "buy",
                "--units",
                "1",
                "--model",
                "LIMIT",
                "--limit",
                "5.0",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.model == OrderModel.LIMIT
        assert fake_orders.last_request.limit is not None


# ---------------------------------------------------------------------------
# Place tests
# ---------------------------------------------------------------------------


class TestPlaceOrder:
    def test_happy_path_places_order_renders_output(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_make_raw_calc_response()))

        fake_orders = _FakeOrdersPlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "tok-123"
        )
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
                "--yes",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.call_count == 1
        assert fake_orders.last_portfolio_id == "P1"
        assert "DE0001234567" in result.output

    def test_stdin_input_behaves_like_file(self, runner: Any) -> None:
        raw = json.dumps(_make_raw_calc_response())

        fake_orders = _FakeOrdersPlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "tok-123"
        )
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                "-",
                "--yes",
            ],
            input=raw,
        )

        assert result.exit_code == 0
        assert fake_orders.call_count == 1

    def test_2fa_token_override_passed_to_resolver(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_make_raw_calc_response()))

        fake_orders = _FakeOrdersPlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "explicit-id"
        )
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
                "--yes",
                "--2fa-token",
                "explicit-id",
            ],
        )

        assert result.exit_code == 0
        verify(orders_cmd_mod).resolve_two_factor_source(...)

    def test_confirm_n_aborts_without_placing(self, runner: Any, tmp_path: Any) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_make_raw_calc_response()))

        fake_orders = _FakeOrdersPlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "tok-123"
        )
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
            ],
            input="n\n",
        )

        assert result.exit_code == 0
        assert "aborted by user" in result.output
        assert fake_orders.call_count == 0

    def test_yes_flag_skips_prompt_and_places(self, runner: Any, tmp_path: Any) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_make_raw_calc_response()))

        fake_orders = _FakeOrdersPlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "tok-123"
        )
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
                "--yes",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.call_count == 1

    def test_missing_2fa_exits_with_pointer_message(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_make_raw_calc_response()))

        when(orders_cmd_mod).resolve_two_factor_source(...).thenRaise(
            NotConfiguredError(TWO_FACTOR_MISSING_POINTER)
        )

        result = runner.invoke(
            app,
            [
                "orders",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
            ],
        )

        assert result.exit_code == 2

    def test_malformed_input_missing_order_data_key(
        self, runner: Any, tmp_path: Any
    ) -> None:
        bad_file = tmp_path / "bad.json"
        bad_file.write_text(json.dumps({"someOtherKey": "value"}))

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "tok-123"
        )

        result = runner.invoke(
            app,
            [
                "orders",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(bad_file),
                "--yes",
            ],
        )

        assert result.exit_code != 0

    def test_pipe_without_yes_aborts_without_placing(self, runner: Any) -> None:
        raw = json.dumps(_make_raw_calc_response())

        fake_orders = _FakeOrdersPlace(_make_order(42))

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "tok-123"
        )

        result = runner.invoke(
            app,
            [
                "orders",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                "-",
            ],
            input=raw,
        )

        assert result.exit_code == 0
        assert "aborted by user" in result.output
        assert fake_orders.call_count == 0

    def test_vendor_4xx_surfaces_through_error_handler(
        self, runner: Any, tmp_path: Any
    ) -> None:
        from smartbroker_plus_sdk import ValidationError

        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_make_raw_calc_response()))

        fake_orders = _FakeOrdersPlace(_make_order(42))
        when(fake_orders).place(...).thenRaise(
            ValidationError("ORDER_REJECTED: order rejected by vendor")
        )
        fake_client = _FakeClient(fake_orders)

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "tok-123"
        )
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
                "--yes",
            ],
        )

        assert result.exit_code != 0


# ---------------------------------------------------------------------------
# Cancel tests
# ---------------------------------------------------------------------------


class TestCancelOrder:
    def test_cancel_forwards_order_number_to_resource(self, runner: Any) -> None:
        fake_orders = _FakeOrdersCancel()
        fake_client = _FakeClient(fake_orders)

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "tok-123"
        )
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        # "7881447" is the order *number*; the distinct integer id (7875347)
        # is the value the vendor DELETE endpoint rejects (issue #362).
        result = runner.invoke(
            app,
            ["orders", "cancel", "7881447", "--portfolio", "P1"],
        )

        assert result.exit_code == 0, result.output
        assert fake_orders.call_count == 1
        assert fake_orders.last_portfolio_id == "P1"
        assert fake_orders.last_order_number == "7881447"
        assert "7881447" in result.output

    def test_cancel_order_requires_portfolio(self, runner: Any) -> None:
        result = runner.invoke(app, ["orders", "cancel", "7881447"])
        assert result.exit_code != 0
        combined = (result.output + result.stderr).lower()
        assert "--portfolio" in combined or "portfolio" in combined

    def test_cancel_order_help_names_the_order_number(self, runner: Any) -> None:
        result = runner.invoke(app, ["orders", "cancel", "--help"])
        assert result.exit_code == 0
        assert_help_documents(result.output, "ORDER_NUMBER")
        assert_help_documents(result.output, "Order number")

    def test_cancel_detail_and_table_label_the_order_number(self, runner: Any) -> None:
        for fmt, expected in (("detail", "Cancelled order"), ("table", "Order number")):
            fake_orders = _FakeOrdersCancel()
            fake_client = _FakeClient(fake_orders)

            when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
                lambda _: "tok-123"
            )
            when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

            result = runner.invoke(
                app,
                ["-o", fmt, "orders", "cancel", "7881447", "--portfolio", "P1"],
            )

            assert result.exit_code == 0, result.output
            assert expected in result.output
            assert "7881447" in result.output
            unstub()


def _search_order(order_id: int, **overrides: Any) -> Order:
    data: dict[str, Any] = {
        "id": order_id,
        "number": f"ORD{order_id:04d}",
        "isin": "US67066G1040",
        "assetName": "NVIDIA Corp",
        "assetQuotation": AssetQuotation.UNIT,
        "instrumentType": InstrumentType.SHARE,
        "direction": OrderDirection.BUY,
        "exchange": "NAD",
        "units": 10.0,
        "model": OrderModel.MARKET,
        "status": OrderState.OPEN,
        "validityType": ValidityType.GOOD_FOR_THE_DAY,
        "isCancellable": True,
        "isModifiable": True,
        "creationDateTime": "2024-06-15T10:00:00Z",
        "tradeCurrency": "EUR",
    }
    data.update(overrides)
    return Order.model_validate(data)


class TestSearchOrders:
    def _run(self, runner: Any, tokens: list[str], orders: list[Order]) -> Any:
        fake_search = _FakeOrdersSearch(orders)
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_search))
        result = runner.invoke(app, ["orders", "search", "--portfolio", "P1"] + tokens)
        return fake_search, result

    def test_search_pushes_server_keys_to_list_filters(self, runner: Any) -> None:
        fake_search, result = self._run(
            runner,
            ["isin=US67066G1040", "status=OPEN"],
            [_search_order(1)],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_search.last_filters is not None
        assert fake_search.last_filters.isin == "US67066G1040"
        assert fake_search.last_filters.order_states == [OrderState.OPEN]

    def test_search_renders_matching_orders_in_table(self, runner: Any) -> None:
        _, result = self._run(runner, ["isin=US67066G1040"], [_search_order(42)])

        assert result.exit_code == 0, result.output + result.stderr
        assert "ORD0042" in result.output

    def test_search_by_id_is_a_client_side_filter(self, runner: Any) -> None:
        fake_search, result = self._run(
            runner,
            ["id=2"],
            [_search_order(1), _search_order(2), _search_order(3)],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_search.last_filters is not None
        assert fake_search.last_filters.isin is None
        assert "ORD0002" in result.output
        assert "ORD0001" not in result.output
        assert "ORD0003" not in result.output

    def test_search_tokens_combine_with_and(self, runner: Any) -> None:
        orders = [
            _search_order(1, units=5.0, assetName="NVIDIA Corp"),
            _search_order(2, units=20.0, assetName="NVIDIA Corp"),
            _search_order(3, units=20.0, assetName="Apple Inc"),
        ]
        _, result = self._run(runner, ["units>=10", "asset_name~nvidia"], orders)

        assert result.exit_code == 0, result.output + result.stderr
        assert "ORD0002" in result.output
        assert "ORD0001" not in result.output
        assert "ORD0003" not in result.output

    def test_search_unknown_key_is_a_usage_error(self, runner: Any) -> None:
        _, result = self._run(runner, ["bogus=1"], [])

        assert result.exit_code == 2

    def test_search_disallowed_operator_is_a_usage_error(self, runner: Any) -> None:
        _, result = self._run(runner, ["units~10"], [])

        assert result.exit_code == 2

    def test_search_repeated_key_is_a_usage_error(self, runner: Any) -> None:
        _, result = self._run(runner, ["isin=A", "isin=B"], [])

        assert result.exit_code == 2

    def test_search_help_lists_the_command(self, runner: Any) -> None:
        result = runner.invoke(app, ["orders", "--help"])

        assert result.exit_code == 0
        assert "search" in result.output


class TestExchangeEnvSupport:

    def _calc_args(self, *, exchange: list[str]) -> list[str]:
        return [
            "orders",
            "calculate",
            "--portfolio",
            "P1",
            "--isin",
            "US67066G1040",
            *exchange,
            "--direction",
            "buy",
            "--units",
            "1",
        ]

    def test_env_supplies_exchange_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_EXCHANGE", "NAD")
        fake_orders = _FakeOrdersCalculate(_make_calc_response(OrderDirection.BUY))
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        result = runner.invoke(app, self._calc_args(exchange=[]))

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.exchange == "NAD"

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_EXCHANGE", "NAD")
        fake_orders = _FakeOrdersCalculate(_make_calc_response(OrderDirection.BUY))
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        result = runner.invoke(app, self._calc_args(exchange=["--exchange", "EDG"]))

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.exchange == "EDG"


class TestPageSizeEnvSupport:

    def _run(self, runner: Any, args: list[str]) -> _FakeOrdersList:
        fake_list = _FakeOrdersList([_make_page([_make_order(1)], total=1)])
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_list))
        result = runner.invoke(app, ["orders", "list", "--portfolio", "P1"] + args)
        assert result.exit_code == 0, result.output + result.stderr
        assert fake_list.last_filters is not None
        return fake_list

    def test_env_supplies_page_size_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PAGE_SIZE", "7")

        fake_list = self._run(runner, [])

        assert fake_list.last_filters is not None
        assert fake_list.last_filters.paging.page_size == 7

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_PAGE_SIZE", "7")

        fake_list = self._run(runner, ["--page-size", "13"])

        assert fake_list.last_filters is not None
        assert fake_list.last_filters.paging.page_size == 13

    def test_invalid_env_page_size_surfaces_bad_parameter_error(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PAGE_SIZE", "not-an-int")
        when(orders_cmd_mod).make_client(...).thenReturn(
            _FakeClient(_FakeOrdersList([_make_page([], total=0)]))
        )

        result = runner.invoke(app, ["orders", "list", "--portfolio", "P1"])

        assert result.exit_code == 2
        assert "not-an-int" in (result.output + result.stderr)


class TestRequiredOptionResolution:

    def test_missing_exchange_with_no_env_is_a_usage_error(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.delenv("SMARTBROKER_EXCHANGE", raising=False)

        result = runner.invoke(
            app,
            [
                "orders",
                "calculate",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
                "--direction",
                "buy",
                "--units",
                "1",
            ],
        )

        assert result.exit_code == 2
        assert "--exchange" in (result.output + result.stderr)

    def test_help_advertises_env_vars_for_affected_options(self, runner: Any) -> None:
        result = runner.invoke(app, ["orders", "list", "--help"])

        assert result.exit_code == 0
        assert "SMARTBROKER_EXCHANGE" in result.output
        assert "SMARTBROKER_PAGE_SIZE" in result.output


class TestPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        target = _make_order(7)
        fake_orders = _FakeOrdersGet(result=_make_page([target], total=1))
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        result = runner.invoke(app, ["orders", "get", "ORD0007"])

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_orders.last_portfolio_id == "P-ENV"

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        target = _make_order(7)
        fake_orders = _FakeOrdersGet(result=_make_page([target], total=1))
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        result = runner.invoke(
            app, ["orders", "get", "ORD0007", "--portfolio", "P-FLAG"]
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_orders.last_portfolio_id == "P-FLAG"

    def test_help_advertises_portfolio_env_var(self, runner: Any) -> None:
        result = runner.invoke(app, ["orders", "get", "--help"])

        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output


class TestPlaceConfirmPromptPortfolioRendering:
    """Prompt surfaces the resolved portfolio (and env source) before placement."""

    def test_env_sourced_portfolio_annotated_in_confirm_prompt(
        self, runner: Any, tmp_path: Any, monkeypatch: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_make_raw_calc_response()))
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")

        fake_orders = _FakeOrdersPlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "tok-123"
        )
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            ["orders", "place", "--order-data-file", str(calc_file)],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert "Portfolio: P-ENV  [env: SMARTBROKER_PORTFOLIO]" in result.output
        assert "aborted by user" in result.output
        assert fake_orders.call_count == 0

    def test_flag_sourced_portfolio_renders_without_annotation(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_make_raw_calc_response()))

        fake_orders = _FakeOrdersPlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "tok-123"
        )
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "place",
                "--portfolio",
                "P-FLAG",
                "--order-data-file",
                str(calc_file),
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert "Portfolio: P-FLAG" in result.output
        assert "[env: SMARTBROKER_PORTFOLIO]" not in result.output
        assert "aborted by user" in result.output

    def test_account_renders_when_payload_carries_field(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_make_raw_calc_response()))

        fake_orders = _FakeOrdersPlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        when(orders_cmd_mod).resolve_two_factor_source(...).thenReturn(
            lambda _: "tok-123"
        )
        when(orders_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "place",
                "--portfolio",
                "P-FLAG",
                "--order-data-file",
                str(calc_file),
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert "Account: 67890" in result.output
