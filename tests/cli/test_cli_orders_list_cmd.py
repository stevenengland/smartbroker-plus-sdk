"""Tests for the ``orders list`` CLI command: filters and rendering.

Every test drives ``sbplus`` through its public entry point against the fake
broker, and asserts what an operator observes: the output, the exit code and
the requests that reached the vendor.
"""

import json
from typing import Any

import pytest

from tests._fake_broker import (
    FakeBroker,
)
from tests._order_fixtures import (
    BOOKING_NUMBER,
    depot_booking_json,
)
from tests.cli._box_glyphs import (
    cells,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._orders_cmd_support import (
    ORDERS,
    numbered_order_json,
    orders_page,
    sent_params,
)


def test_orders_list_help(sbplus: Sbplus) -> None:
    result = sbplus("orders", "list", "--help")
    assert result.exit_code == 0
    assert "--portfolio" in result.output


def _wide_order_json() -> dict[str, object]:
    return numbered_order_json(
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


class TestListOrders:
    def test_list_renders_the_open_orders(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on(
            "GET", f"{ORDERS}/open", json=orders_page(numbered_order_json(1))
        )

        result = sbplus("orders", "list", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert route.hits == 1
        assert [order["number"] for order in json.loads(result.stdout)] == ["ORD0001"]

    @pytest.mark.parametrize("state", ["open", "executed", "all"])
    def test_state_selects_the_path_scope(
        self, sbplus: Sbplus, serve: FakeBroker, state: str
    ) -> None:
        route = serve.on(
            "GET", f"{ORDERS}/{state}", json=orders_page(numbered_order_json(1))
        )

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
        serve.on("GET", f"{ORDERS}/open", json=orders_page(numbered_order_json(1)))

        result = sbplus("--output", fmt, "orders", "list", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert "ORD0001" in result.stdout

    def test_default_output_is_json_when_stdout_is_not_a_terminal(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", f"{ORDERS}/open", json=orders_page(numbered_order_json(1)))

        result = sbplus("orders", "list", "--portfolio", "P1")

        assert json.loads(result.stdout)[0]["number"] == "ORD0001"

    def test_default_output_is_a_table_on_a_terminal(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", f"{ORDERS}/open", json=orders_page(numbered_order_json(1)))

        result = sbplus("orders", "list", "--portfolio", "P1", stdout_tty=True)

        assert result.exit_code == 0, result.output
        assert _cell_under(result.stdout, "Number", "ORD0001") == "ORD0001"

    def test_the_table_title_counts_the_whole_collection(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        page = {**orders_page(numbered_order_json(1)), "total": 42}
        serve.on("GET", f"{ORDERS}/open", json=page)

        result = sbplus("orders", "list", "--portfolio", "P1", stdout_tty=True)

        assert result.exit_code == 0, result.output
        assert result.stdout.splitlines()[0].strip() == "Orders (42 total)"


class TestListOrdersServerFilters:
    def _params(self, sbplus: Sbplus, serve: FakeBroker, *args: str) -> Any:
        route = serve.on(
            "GET", f"{ORDERS}/{{scope}}", json=orders_page(numbered_order_json(1))
        )
        result = sbplus("orders", "list", "--portfolio", "P1", *args)
        assert result.exit_code == 0, result.output
        return sent_params(route)

    def test_account_and_partial_executions_reach_v2(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on(
            "GET",
            "/b2b/api/v2/portfolios/P1/account/ACC-9/orders/open",
            json=orders_page(numbered_order_json(1)),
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
        route = serve.on(
            "GET", f"{ORDERS}/executed", json=orders_page(numbered_order_json(1))
        )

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
        assert sent_params(route).get_list("orderStates") == ["EXECUTED"]

    def test_filters_omitted_are_not_sent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = self._params(sbplus, serve)
        assert set(params.keys()) == {"orderDirection", "pageOffset", "pageSize"}


class TestListRendering:
    def _list(self, sbplus: Sbplus, serve: FakeBroker, fmt: str, order: Any) -> str:
        serve.on("GET", f"{ORDERS}/open", json=orders_page(order))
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
        serve.on("GET", f"{ORDERS}/open", json=orders_page(depot_booking_json()))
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
        serve.on("GET", f"{ORDERS}/open", json=orders_page(_wide_order_json()))

        result = sbplus("-o", "wide", "orders", "list", "--portfolio", "P1")

        assert _cell_under(result.stdout, "Exchange", "ORD0099") == "XETRA"
