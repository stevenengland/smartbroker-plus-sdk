"""Tests for the orders CLI command: list, get, get-by-id, calculate, place, cancel.

Every test drives ``sbplus`` through its public entry point against the fake
broker, and asserts what an operator observes: the output, the exit code and
the requests that reached the vendor.
"""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from smartbroker_plus_sdk import CalculatedOrder

from tests._fake_broker import (
    B2B,
    FakeBroker,
    Route,
)
from tests._order_fixtures import (
    BOOKING_NUMBER,
    depot_booking_json,
)
from tests._recorded_requests import (
    json_of,
)
from tests._wire_shapes import (
    calculation_json,
    order_json,
)
from tests.cli._box_glyphs import (
    cells,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)
from tests.cli._help_assertions import (
    assert_help_documents,
    assert_help_omits,
)

_ORDERS = f"{B2B}/portfolios/P1/orders"
_CALCULATE = f"{_ORDERS}/calculate/basic"
_PLACE = f"{_ORDERS}/create/basic"


def _order_json(order_id: int, **overrides: object) -> dict[str, object]:
    return order_json(id=order_id, number=f"ORD{order_id:04d}", **overrides)


def _wide_order_json() -> dict[str, object]:
    return _order_json(
        99,
        assetShortCode="TSTSH",
        units=5.0,
        model="LIMIT",
        statusDetail="CANCELLATION_REQUESTED",
        validityDateTime="2024-12-31T23:59:00Z",
        executionPrice=42.5,
        executionDateTime="2024-01-02T09:30:00Z",
        fee=3.99,
    )


def _page(*items: dict[str, object]) -> dict[str, object]:
    return {"items": list(items), "total": len(items), "size": len(items)}


def _calc_response_json(direction: str = "BUY") -> dict[str, object]:
    return calculation_json(
        isin="US0378331005",
        securityIdentifier="US0378331005",
        depotNumber="12345",
        accountNumberForPayment="67890",
        exchange="EDG",
        transactionDirection=direction,
        exanteRequestid="req-001",
        totalFee="0.99",
        settleAmount="52.32",
    )


def _validation_problem(detail: str) -> dict[str, object]:
    return {"title": "Bad Request", "status": 400, "detail": detail}


@pytest.fixture()
def calc_file(tmp_path: Path) -> Path:
    """A saved calculate response, as ``orders calculate -o json`` leaves it."""
    path = tmp_path / "calc.json"
    path.write_text(json.dumps(_calc_response_json()), encoding="utf-8")
    return path


def _params(route: Route) -> Any:
    assert route.hits == 1, f"expected one request, got {route.hits}"
    return route.requests[0].url.params


def _cell_under(output: str, header: str, row_marker: str) -> str:
    """Return the cell of *header*'s column on the row carrying *row_marker*.

    Rich separates the cells with a vertical rule whose glyph depends on the
    console, so the column is located by index rather than by searching the
    whole rendering for a substring.
    """
    lines = output.splitlines()
    header_line = next((line for line in lines if header in line), None)
    assert header_line is not None, f"no header row carrying {header!r}"
    header_cells = cells(header_line)
    assert header in header_cells, f"{header!r} is not a column of its own"
    row_line = next((line for line in lines if row_marker in line), None)
    assert row_line is not None, f"no row carrying {row_marker!r}"
    return cells(row_line)[header_cells.index(header)]


def test_orders_help(sbplus: Sbplus) -> None:
    result = sbplus("orders", "--help")
    assert result.exit_code == 0
    assert "list" in result.output
    assert "get" in result.output


def test_orders_list_help(sbplus: Sbplus) -> None:
    result = sbplus("orders", "list", "--help")
    assert result.exit_code == 0
    assert "--portfolio" in result.output


def test_orders_get_help(sbplus: Sbplus) -> None:
    result = sbplus("orders", "get", "--help")
    assert result.exit_code == 0
    assert_help_documents(result.output, "ORDER_NUMBER")
    assert_help_omits(result.output, "ORDER_ID")
    assert "--portfolio" in result.output


class TestShowOrder:
    def test_get_retrieves_order_via_dedicated_endpoint(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", f"{_ORDERS}/ORD0042", json=_page(_order_json(42)))

        result = sbplus("orders", "get", "ORD0042", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert route.hits == 1
        assert json.loads(result.stdout)["number"] == "ORD0042"

    def test_not_found_reports_message_naming_order_number(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", f"{_ORDERS}/999", json=_page())

        result = sbplus("orders", "get", "999", "--portfolio", "P1")

        assert result.exit_code == 3
        assert "No order with number 999 found." in result.output

    def test_not_found_on_transport_404_reports_message(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", f"{_ORDERS}/999", status=404, json={"detail": "not found"})

        result = sbplus("orders", "get", "999", "--portfolio", "P1")

        assert result.exit_code == 3
        assert "No order with number 999 found." in result.output


def test_orders_get_by_id_help(sbplus: Sbplus) -> None:
    result = sbplus("orders", "get-by-id", "--help")
    assert result.exit_code == 0
    assert_help_documents(result.output, "INTERNAL_ID")
    assert "--portfolio" in result.output


class TestShowOrderByInternalId:
    def test_the_internal_id_reaches_the_byid_endpoint(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", f"{_ORDERS}/byid/8243697", json=_order_json(8243697))

        result = sbplus("orders", "get-by-id", "8243697", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert route.hits == 1
        assert json.loads(result.stdout)["id"] == 8243697

    def test_a_non_numeric_internal_id_is_rejected_by_the_parser(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus("orders", "get-by-id", "not-a-number", "--portfolio", "P1")

        assert result.exit_code == 2
        assert serve.requests == []

    def test_not_found_reports_message_naming_the_internal_id(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", f"{_ORDERS}/byid/999", status=404, json={"detail": "gone"})

        result = sbplus("orders", "get-by-id", "999", "--portfolio", "P1")

        assert result.exit_code == 3
        assert "No order with internal id 999 found." in result.output


class TestListOrders:
    def test_list_renders_the_open_orders(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", f"{_ORDERS}/open", json=_page(_order_json(1)))

        result = sbplus("orders", "list", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert route.hits == 1
        assert [order["number"] for order in json.loads(result.stdout)] == ["ORD0001"]

    @pytest.mark.parametrize("state", ["open", "executed", "all"])
    def test_state_selects_the_path_scope(
        self, sbplus: Sbplus, serve: FakeBroker, state: str
    ) -> None:
        route = serve.on("GET", f"{_ORDERS}/{state}", json=_page(_order_json(1)))

        result = sbplus("orders", "list", "--portfolio", "P1", "--state", state)

        assert result.exit_code == 0, result.output
        assert route.hits == 1

    def test_list_rejects_old_boolean_flag(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus("orders", "list", "--portfolio", "P1", "--open")

        assert result.exit_code == 2
        assert serve.requests == []

    @pytest.mark.parametrize("fmt", ["wide", "json", "detail", "table"])
    def test_list_renders_every_format(
        self, sbplus: Sbplus, serve: FakeBroker, fmt: str
    ) -> None:
        serve.on("GET", f"{_ORDERS}/open", json=_page(_order_json(1)))

        result = sbplus("--output", fmt, "orders", "list", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert "ORD0001" in result.stdout

    def test_default_output_is_json_when_stdout_is_not_a_terminal(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", f"{_ORDERS}/open", json=_page(_order_json(1)))

        result = sbplus("orders", "list", "--portfolio", "P1")

        assert json.loads(result.stdout)[0]["number"] == "ORD0001"

    def test_default_output_is_a_table_on_a_terminal(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", f"{_ORDERS}/open", json=_page(_order_json(1)))

        result = sbplus("orders", "list", "--portfolio", "P1", stdout_tty=True)

        assert result.exit_code == 0, result.output
        assert _cell_under(result.stdout, "Number", "ORD0001") == "ORD0001"

    def test_the_table_title_counts_the_whole_collection(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        page = {**_page(_order_json(1)), "total": 42}
        serve.on("GET", f"{_ORDERS}/open", json=page)

        result = sbplus("orders", "list", "--portfolio", "P1", stdout_tty=True)

        assert result.exit_code == 0, result.output
        assert result.stdout.splitlines()[0].strip() == "Orders (42 total)"


class TestListOrdersServerFilters:
    def _params(self, sbplus: Sbplus, serve: FakeBroker, *args: str) -> Any:
        route = serve.on("GET", f"{_ORDERS}/{{scope}}", json=_page(_order_json(1)))
        result = sbplus("orders", "list", "--portfolio", "P1", *args)
        assert result.exit_code == 0, result.output
        return _params(route)

    def test_account_and_partial_executions_reach_v2(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on(
            "GET",
            "/b2b/api/v2/portfolios/P1/account/ACC-9/orders/open",
            json=_page(_order_json(1)),
        )

        result = sbplus(
            "orders",
            "list",
            "--portfolio",
            "P1",
            "--account",
            "ACC-9",
            "--with-partial-executions",
        )

        assert result.exit_code == 0, result.output
        assert route.hits == 1

    def test_direction_flag_maps_to_query(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = self._params(sbplus, serve, "--direction", "buy")
        assert params["orderDirection"] == "BUY"

    def test_direction_omitted_defaults_to_all(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = self._params(sbplus, serve)
        assert params["orderDirection"] == "ALL"

    def test_order_states_repeatable_maps_to_query(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = self._params(
            sbplus, serve, "--order-states", "open", "--order-states", "executed"
        )
        assert params.get_list("orderStates") == ["OPEN", "EXECUTED"]

    def test_isin_and_exchange_flags_map_to_query(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = self._params(
            sbplus, serve, "--isin", "DE0007100000", "--exchange", "GAT"
        )
        assert params["isin"] == "DE0007100000"
        assert params["exchange"] == "GAT"

    def test_number_flag_maps_to_query(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        params = self._params(sbplus, serve, "--number", "ORD0042")
        assert params["number"] == "ORD0042"

    def test_from_and_to_dates_map_to_query(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = self._params(
            sbplus, serve, "--from", "2024-01-01", "--to", "2024-12-31"
        )
        assert params["from"] == "2024-01-01"
        assert params["to"] == "2024-12-31"

    def test_invalid_from_date_rejected(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus("orders", "list", "--portfolio", "P1", "--from", "01-01-2024")

        assert result.exit_code == 2
        assert serve.requests == []

    def test_sort_direction_flag_maps_to_query(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = self._params(sbplus, serve, "--sort-direction", "desc")
        assert params["sortDirection"] == "DESC"

    def test_sort_columns_repeatable_maps_to_query(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = self._params(
            sbplus,
            serve,
            "--sort-columns",
            "creationDateTime",
            "--sort-columns",
            "isin",
        )
        assert params.get_list("sortColumns") == ["creationDateTime", "isin"]

    def test_state_and_order_states_combine(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", f"{_ORDERS}/executed", json=_page(_order_json(1)))

        result = sbplus(
            "orders",
            "list",
            "--portfolio",
            "P1",
            "--state",
            "executed",
            "--order-states",
            "executed",
        )

        assert result.exit_code == 0, result.output
        assert _params(route).get_list("orderStates") == ["EXECUTED"]

    def test_filters_omitted_are_not_sent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = self._params(sbplus, serve)
        assert set(params.keys()) == {"orderDirection", "pageOffset", "pageSize"}


class TestListRendering:
    def _list(self, sbplus: Sbplus, serve: FakeBroker, fmt: str, order: Any) -> str:
        serve.on("GET", f"{_ORDERS}/open", json=_page(order))
        result = sbplus("-o", fmt, "orders", "list", "--portfolio", "P1")
        assert result.exit_code == 0, result.output
        return result.stdout

    def test_orders_list_wide_columns(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        output = self._list(sbplus, serve, "wide", _wide_order_json())

        for header in (
            "Asset Short Code",
            "Execution Price",
            "Execution Datetime",
            "Fee",
            "Validity Datetime",
            "Status Detail",
        ):
            assert header in output, f"Missing wide column header: {header!r}"

    @pytest.mark.parametrize("fmt", ["table", "wide"])
    def test_number_column_follows_id(
        self, sbplus: Sbplus, serve: FakeBroker, fmt: str
    ) -> None:
        output = self._list(sbplus, serve, fmt, _wide_order_json())

        assert _cell_under(output, "Number", "ORD0099") == "ORD0099"
        assert output.index("ID") < output.index("Number") < output.index("ISIN")


class TestRenderingAnOrderWithoutAnExchange:
    """An absent exchange reaches the user as the empty marker, never None."""

    def _list(self, sbplus: Sbplus, serve: FakeBroker, fmt: str) -> str:
        serve.on("GET", f"{_ORDERS}/open", json=_page(depot_booking_json()))
        result = sbplus("-o", fmt, "orders", "list", "--portfolio", "P1")
        assert result.exit_code == 0, result.output
        return result.stdout

    def test_wide_output_never_prints_none(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = self._list(sbplus, serve, "wide")

        assert BOOKING_NUMBER in output, "Missing the booking's order number"
        assert "None" not in output

    def test_wide_output_marks_the_absent_exchange(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = self._list(sbplus, serve, "wide")

        assert _cell_under(output, "Exchange", BOOKING_NUMBER) == "-"

    def test_detail_output_omits_the_exchange_entirely(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        """The detail view carries no ``Exchange`` line, by decision D4.

        Adding one would give every order's detail output a line it did not
        have before. No absent exchange can therefore reach the user through
        this view, and this test is what pins that.
        """
        output = self._list(sbplus, serve, "detail")

        assert BOOKING_NUMBER in output
        assert "Exchange" not in output
        assert "None" not in output

    def test_wide_output_keeps_a_present_exchange(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", f"{_ORDERS}/open", json=_page(_wide_order_json()))

        result = sbplus("-o", "wide", "orders", "list", "--portfolio", "P1")

        assert _cell_under(result.stdout, "Exchange", "ORD0099") == "XETRA"


class TestCalculateOrder:
    def _calculate(
        self, sbplus: Sbplus, serve: FakeBroker, *args: str, direction: str = "buy"
    ) -> dict[str, object]:
        route = serve.on(
            "POST", _CALCULATE, json=_calc_response_json(direction.upper())
        )
        result = sbplus(
            "orders",
            "calculate",
            "--portfolio",
            "P1",
            "--isin",
            "US67066G1040",
            "--exchange",
            "NAD",
            "--direction",
            direction,
            "--units",
            "1",
            *args,
        )
        assert result.exit_code == 0, result.output
        assert route.hits == 1
        body: dict[str, object] = json_of(route.requests[0])
        return body

    def test_invalid_direction_rejected(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus(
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
        )

        assert result.exit_code == 2
        assert serve.requests == []

    @pytest.mark.parametrize(("given", "wire"), [("buy", "BUY"), ("sell", "SELL")])
    def test_direction_input_round_trips_to_wire_direction(
        self, sbplus: Sbplus, serve: FakeBroker, given: str, wire: str
    ) -> None:
        body = self._calculate(
            sbplus, serve, "--custody-country", "DE", direction=given
        )

        assert body["direction"] == wire

    def test_sell_with_custody_country(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        body = self._calculate(
            sbplus, serve, "--custody-country", "DE", direction="sell"
        )

        assert body["custodyCountry"] == "DE"

    def test_crypto_buy_with_account_number(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        body = self._calculate(
            sbplus,
            serve,
            "--custody-country",
            "DE_CRYPTO",
            "--account-number",
            "CRYPTO-001",
        )

        assert body["custodyCountry"] == "DE_CRYPTO"
        assert body["accountNumber"] == "CRYPTO-001"

    def test_tsl_happy_path(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        body = self._calculate(
            sbplus,
            serve,
            "--model",
            "trailing_stop_loss",
            "--trailing-stop",
            "10",
            "--trailing-stop-type",
            "absolute",
            "--stop-limit",
            "30",
        )

        assert body["model"] == "TRAILING_STOP_LOSS"
        assert body["trailingStop"] == 10
        assert body["trailingStopType"] == "ABSOLUTE"
        assert body["stopLimit"] == 30

    def test_good_for_date_with_validity_datetime(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        body = self._calculate(
            sbplus,
            serve,
            "--validity-type",
            "good_for_date",
            "--validity-date-time",
            "2026-12-31T17:00:00Z",
        )

        assert body["validityType"] == "GOOD_FOR_DATE"
        assert body["validityDateTime"] == "2026-12-31T17:00:00Z"

    def test_undefined_validity_type_is_accepted(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        body = self._calculate(sbplus, serve, "--validity-type", "undefined")

        assert body["validityType"] == "UNDEFINED"

    def test_flags_omitted_are_not_sent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        body = self._calculate(sbplus, serve)

        assert body == {
            "direction": "BUY",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "model": "MARKET",
            "units": 1.0,
            "validityType": "GOOD_FOR_THE_DAY",
        }

    def test_vendor_4xx_surfaces_through_cli(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on(
            "POST",
            _CALCULATE,
            status=400,
            json=_validation_problem("Invalid custody country"),
        )

        result = sbplus(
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
        )

        assert result.exit_code == 4
        assert "Validation Error" in result.output

    def test_market_buy_with_explicit_model_flag(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        body = self._calculate(sbplus, serve, "--model", "MARKET")

        assert body["model"] == "MARKET"
        assert body["direction"] == "BUY"

    def test_limit_buy_dispatches(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        body = self._calculate(sbplus, serve, "--model", "LIMIT", "--limit", "5.0")

        assert body["model"] == "LIMIT"
        assert body["limit"] == pytest.approx(5.0)


class TestPlaceOrder:
    def _place_route(self, serve: FakeBroker) -> Route:
        return serve.on("POST", _PLACE, json=_order_json(42))

    def test_happy_path_places_order_renders_output(
        self, sbplus: Sbplus, serve: FakeBroker, calc_file: Path
    ) -> None:
        route = self._place_route(serve)

        result = sbplus(
            "-o",
            "table",
            "orders",
            "place",
            "--portfolio",
            "P1",
            "--order-data-file",
            str(calc_file),
            "--yes",
        )

        assert result.exit_code == 0, result.output
        assert route.hits == 1
        sent = json_of(route.requests[0])["orderData"]
        assert sent["isin"] == "US0378331005"
        assert sent["exanteRequestid"] == "req-001"
        assert "DE0001234567" in result.stdout

    def test_stdin_input_behaves_like_file(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = self._place_route(serve)

        result = sbplus(
            "orders",
            "place",
            "--portfolio",
            "P1",
            "--order-data-file",
            "-",
            "--yes",
            input=json.dumps(_calc_response_json()),
        )

        assert result.exit_code == 0, result.output
        assert route.hits == 1
        assert json_of(route.requests[0])["orderData"]["isin"] == "US0378331005"

    def test_confirm_n_aborts_without_placing(
        self, sbplus: Sbplus, serve: FakeBroker, calc_file: Path
    ) -> None:
        route = self._place_route(serve)

        result = sbplus(
            "orders",
            "place",
            "--portfolio",
            "P1",
            "--order-data-file",
            str(calc_file),
            input="n\n",
            tty=True,
        )

        assert result.exit_code == 0, result.output
        assert "Proceed?" in result.output
        assert "aborted by user" in result.output
        assert route.hits == 0

    def test_confirm_y_places(
        self, sbplus: Sbplus, serve: FakeBroker, calc_file: Path
    ) -> None:
        route = self._place_route(serve)

        result = sbplus(
            "orders",
            "place",
            "--portfolio",
            "P1",
            "--order-data-file",
            str(calc_file),
            input="y\n",
            tty=True,
        )

        assert result.exit_code == 0, result.output
        assert "About to place: BUY 1.0 ISIN US0378331005" in result.output
        assert route.hits == 1

    def test_yes_flag_skips_prompt_and_places(
        self, sbplus: Sbplus, serve: FakeBroker, calc_file: Path
    ) -> None:
        route = self._place_route(serve)

        result = sbplus(
            "orders",
            "place",
            "--portfolio",
            "P1",
            "--order-data-file",
            str(calc_file),
            "--yes",
            tty=True,
        )

        assert result.exit_code == 0, result.output
        assert "Proceed?" not in result.output
        assert route.hits == 1

    def test_malformed_input_missing_order_data_key(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        bad_file = tmp_path / "bad.json"
        bad_file.write_text(json.dumps({"someOtherKey": "value"}), encoding="utf-8")

        result = sbplus(
            "orders",
            "place",
            "--portfolio",
            "P1",
            "--order-data-file",
            str(bad_file),
            "--yes",
        )

        assert result.exit_code == 2
        assert "Payload missing 'orderData' key" in result.output
        assert serve.api_requests() == []

    def test_pipe_without_yes_aborts_without_placing(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = self._place_route(serve)

        result = sbplus(
            "orders",
            "place",
            "--portfolio",
            "P1",
            "--order-data-file",
            "-",
            input=json.dumps(_calc_response_json()),
        )

        assert result.exit_code == 0, result.output
        assert "aborted by user" in result.output
        assert route.hits == 0

    def test_vendor_4xx_surfaces_through_error_handler(
        self, sbplus: Sbplus, serve: FakeBroker, calc_file: Path
    ) -> None:
        serve.on(
            "POST",
            _PLACE,
            status=400,
            json=_validation_problem("ORDER_REJECTED: order rejected by vendor"),
        )

        result = sbplus(
            "orders",
            "place",
            "--portfolio",
            "P1",
            "--order-data-file",
            str(calc_file),
            "--yes",
        )

        assert result.exit_code == 4
        assert "Validation Error" in result.output


_PAYLOAD_COMMANDS = [
    pytest.param(("orders", "place", "--yes"), id="place"),
    pytest.param(("orders", "realtime", "place", "--yes"), id="realtime-place"),
    pytest.param(
        ("orders", "modification", "calculate", "ORD1"), id="modification-calculate"
    ),
    pytest.param(
        ("orders", "modification", "modify", "ORD1", "--yes"), id="modification-modify"
    ),
]


@pytest.mark.parametrize("command", _PAYLOAD_COMMANDS)
class TestOrderPayloadFile:
    """What ``--order-data-file`` refuses before anything reaches the broker.

    A bad payload is a usage error, so every refusal exits 2.
    """

    def _load(self, sbplus: Sbplus, command: tuple[str, ...], path: Path) -> CliResult:
        return sbplus(*command, "--portfolio", "P1", "--order-data-file", str(path))

    def test_missing_file_is_reported(
        self,
        sbplus: Sbplus,
        serve: FakeBroker,
        tmp_path: Path,
        command: tuple[str, ...],
    ) -> None:
        missing = tmp_path / "missing.json"

        result = self._load(sbplus, command, missing)

        assert result.exit_code == 2
        assert f"File not found: {missing}" in result.output
        assert serve.api_requests() == []

    @pytest.mark.parametrize(
        "name", ["missing[bold]order[/bold].json", "missing[/bold].json"]
    )
    def test_missing_path_is_reported_literally(
        self,
        sbplus: Sbplus,
        serve: FakeBroker,
        tmp_path: Path,
        command: tuple[str, ...],
        name: str,
    ) -> None:
        missing = tmp_path / name

        result = self._load(sbplus, command, missing)

        assert result.exit_code == 2
        assert f"File not found: {missing}" in result.output
        assert serve.api_requests() == []

    def test_unreadable_path_is_reported_literally(
        self,
        sbplus: Sbplus,
        serve: FakeBroker,
        tmp_path: Path,
        command: tuple[str, ...],
    ) -> None:
        directory = tmp_path / "orders[/bold]"
        directory.mkdir(parents=True)

        result = self._load(sbplus, command, directory)

        assert result.exit_code == 2
        assert str(directory) in result.output
        assert serve.api_requests() == []

    def test_unreadable_file_is_reported(
        self,
        sbplus: Sbplus,
        serve: FakeBroker,
        tmp_path: Path,
        command: tuple[str, ...],
    ) -> None:
        result = self._load(sbplus, command, tmp_path)

        assert result.exit_code == 2
        assert "Cannot read:" in result.output
        assert serve.api_requests() == []

    def test_undecodable_file_is_reported(
        self,
        sbplus: Sbplus,
        serve: FakeBroker,
        tmp_path: Path,
        command: tuple[str, ...],
    ) -> None:
        undecodable = tmp_path / "latin.json"
        undecodable.write_bytes(b"\xff")

        result = self._load(sbplus, command, undecodable)

        assert result.exit_code == 2
        assert "Cannot read:" in result.output
        assert serve.api_requests() == []

    def test_undecodable_stdin_is_reported(
        self,
        sbplus: Sbplus,
        serve: FakeBroker,
        command: tuple[str, ...],
    ) -> None:
        result = sbplus(
            *command,
            "--portfolio",
            "P1",
            "--order-data-file",
            "-",
            input=io.BytesIO(b"\xff"),
        )

        assert result.exit_code == 2
        assert "Cannot read:" in result.output
        assert serve.api_requests() == []

    def test_invalid_json_is_reported(
        self,
        sbplus: Sbplus,
        serve: FakeBroker,
        tmp_path: Path,
        command: tuple[str, ...],
    ) -> None:
        bad = tmp_path / "bad.json"
        bad.write_text("not json!", encoding="utf-8")

        result = self._load(sbplus, command, bad)

        assert result.exit_code == 2
        assert "Invalid JSON" in result.output
        assert serve.api_requests() == []

    def test_an_array_is_not_an_object(
        self,
        sbplus: Sbplus,
        serve: FakeBroker,
        tmp_path: Path,
        command: tuple[str, ...],
    ) -> None:
        array = tmp_path / "array.json"
        array.write_text(json.dumps([1, 2, 3]), encoding="utf-8")

        result = self._load(sbplus, command, array)

        assert result.exit_code == 2
        assert "JSON payload must be an object" in result.output
        assert serve.api_requests() == []


class TestCancelOrder:
    def test_cancel_forwards_order_number_to_resource(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        # "7881447" is the order *number*; the distinct integer id (7875347)
        # is the value the vendor DELETE endpoint rejects (issue #362).
        route = serve.on("DELETE", f"{_ORDERS}/7881447", status=204)

        result = sbplus("orders", "cancel", "7881447", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert route.hits == 1
        assert "7881447" in result.stdout

    def test_cancel_order_requires_portfolio(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus("orders", "cancel", "7881447")

        assert result.exit_code == 2
        assert "--portfolio" in result.output
        assert serve.requests == []

    def test_cancel_order_help_names_the_order_number(self, sbplus: Sbplus) -> None:
        result = sbplus("orders", "cancel", "--help")
        assert result.exit_code == 0
        assert_help_documents(result.output, "ORDER_NUMBER")
        assert_help_documents(result.output, "Order number")

    @pytest.mark.parametrize(
        ("fmt", "expected"),
        [("detail", "Cancelled order"), ("table", "Order number")],
    )
    def test_cancel_detail_and_table_label_the_order_number(
        self, sbplus: Sbplus, serve: FakeBroker, fmt: str, expected: str
    ) -> None:
        serve.on("DELETE", f"{_ORDERS}/7881447", status=204)

        result = sbplus("-o", fmt, "orders", "cancel", "7881447", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert expected in result.stdout
        assert "7881447" in result.stdout

    def test_cancel_json_is_an_object_keyed_by_number(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("DELETE", f"{_ORDERS}/7881447", status=204)

        result = sbplus(
            "-o", "json", "orders", "cancel", "7881447", "--portfolio", "P1"
        )

        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout) == {"number": "7881447"}


class TestExchangeEnvSupport:
    def _calc_args(self, *exchange: str) -> list[str]:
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
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("POST", _CALCULATE, json=_calc_response_json())

        result = sbplus(*self._calc_args(), env={"SMARTBROKER_EXCHANGE": "NAD"})

        assert result.exit_code == 0, result.output
        assert json_of(route.requests[0])["exchange"] == "NAD"

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("POST", _CALCULATE, json=_calc_response_json())

        result = sbplus(
            *self._calc_args("--exchange", "EDG"),
            env={"SMARTBROKER_EXCHANGE": "NAD"},
        )

        assert result.exit_code == 0, result.output
        assert json_of(route.requests[0])["exchange"] == "EDG"


class TestPageSizeEnvSupport:
    def _page_size(
        self, sbplus: Sbplus, serve: FakeBroker, *args: str, env: dict[str, str]
    ) -> str:
        route = serve.on("GET", f"{_ORDERS}/open", json=_page(_order_json(1)))
        result = sbplus("orders", "list", "--portfolio", "P1", *args, env=env)
        assert result.exit_code == 0, result.output
        page_size: str = _params(route)["pageSize"]
        return page_size

    def test_env_supplies_page_size_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        env = {"SMARTBROKER_PAGE_SIZE": "7"}
        assert self._page_size(sbplus, serve, env=env) == "7"

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        env = {"SMARTBROKER_PAGE_SIZE": "7"}
        assert self._page_size(sbplus, serve, "--page-size", "13", env=env) == "13"

    def test_invalid_env_page_size_surfaces_bad_parameter_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus(
            "orders",
            "list",
            "--portfolio",
            "P1",
            env={"SMARTBROKER_PAGE_SIZE": "not-an-int"},
        )

        assert result.exit_code == 2
        assert "not-an-int" in result.output
        assert serve.requests == []


class TestRequiredOptionResolution:
    def test_missing_exchange_with_no_env_is_a_usage_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus(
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
        )

        assert result.exit_code == 2
        assert "--exchange" in result.output
        assert serve.requests == []

    def test_help_advertises_env_vars_for_affected_options(
        self, sbplus: Sbplus
    ) -> None:
        result = sbplus("orders", "list", "--help")

        assert result.exit_code == 0
        assert "SMARTBROKER_EXCHANGE" in result.output
        assert "SMARTBROKER_PAGE_SIZE" in result.output


class TestPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on(
            "GET", f"{B2B}/portfolios/P-ENV/orders/ORD0007", json=_page(_order_json(7))
        )

        result = sbplus(
            "orders", "get", "ORD0007", env={"SMARTBROKER_PORTFOLIO": "P-ENV"}
        )

        assert result.exit_code == 0, result.output
        assert route.hits == 1

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on(
            "GET", f"{B2B}/portfolios/P-FLAG/orders/ORD0007", json=_page(_order_json(7))
        )

        result = sbplus(
            "orders",
            "get",
            "ORD0007",
            "--portfolio",
            "P-FLAG",
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert route.hits == 1

    def test_help_advertises_portfolio_env_var(self, sbplus: Sbplus) -> None:
        result = sbplus("orders", "get", "--help")

        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output


class TestPlaceConfirmPromptPortfolioRendering:
    """Prompt surfaces the resolved portfolio (and env source) before placement."""

    def test_env_sourced_portfolio_annotated_in_confirm_prompt(
        self, sbplus: Sbplus, serve: FakeBroker, calc_file: Path
    ) -> None:
        route = serve.on("POST", f"{B2B}/portfolios/P-ENV/orders/create/basic")

        result = sbplus(
            "orders",
            "place",
            "--order-data-file",
            str(calc_file),
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert "Portfolio: P-ENV  [env: SMARTBROKER_PORTFOLIO]" in result.output
        assert "aborted by user" in result.output
        assert route.hits == 0

    def test_flag_sourced_portfolio_renders_without_annotation(
        self, sbplus: Sbplus, serve: FakeBroker, calc_file: Path
    ) -> None:
        result = sbplus(
            "orders",
            "place",
            "--portfolio",
            "P-FLAG",
            "--order-data-file",
            str(calc_file),
        )

        assert result.exit_code == 0, result.output
        assert "Portfolio: P-FLAG" in result.output
        assert "[env: SMARTBROKER_PORTFOLIO]" not in result.output
        assert "aborted by user" in result.output
        assert serve.api_requests() == []

    def test_account_renders_when_payload_carries_field(
        self, sbplus: Sbplus, serve: FakeBroker, calc_file: Path
    ) -> None:
        result = sbplus(
            "orders",
            "place",
            "--portfolio",
            "P-FLAG",
            "--order-data-file",
            str(calc_file),
        )

        assert result.exit_code == 0, result.output
        assert "Account: 67890" in result.output

    def test_account_renders_from_snake_case_order_data(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        calculated = CalculatedOrder.model_validate(_calc_response_json()["orderData"])
        path = tmp_path / "calc.json"
        path.write_text(
            json.dumps({"orderData": calculated.model_dump(mode="json")}),
            encoding="utf-8",
        )

        result = sbplus(
            "orders",
            "place",
            "--portfolio",
            "P-FLAG",
            "--order-data-file",
            str(path),
        )

        assert result.exit_code == 0, result.output
        assert "Account: 67890" in result.output
