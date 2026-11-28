"""Tests for ``sbplus orders search``: token parsing, pushdown and client filters.

A key the list endpoint understands is pushed down and shows up as a query
parameter on the recorded GET; every other key is applied to the fetched
orders and shows up as which of the served orders the JSON output keeps. A
malformed query is a usage error that reaches the broker not at all.
"""

import json
from typing import Any

import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
    Route,
)
from tests._wire_shapes import (
    order_json,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_ALL_ORDERS = f"{B2B}/portfolios/P1/orders/all"
_PAGING_ONLY = {"orderDirection", "pageOffset", "pageSize"}

_DOCUMENTED_KEYS = (
    "id",
    "number",
    "isin",
    "asset_name",
    "exchange",
    "status",
    "direction",
    "model",
    "units",
    "creation_date_time",
)
_OPERATORS = ("=", "~", ">=", "<=")
_TEXT = frozenset({"=", "~"})
_RANGE = frozenset({"=", ">=", "<="})
_EQUALITY = frozenset({"="})
_ALLOWED_OPERATORS = {
    "id": _RANGE,
    "number": _TEXT,
    "isin": _TEXT,
    "asset_name": _TEXT,
    "exchange": _TEXT,
    "status": _EQUALITY,
    "direction": _EQUALITY,
    "model": _EQUALITY,
    "units": _RANGE,
    "creation_date_time": _RANGE,
}
_SAMPLE_VALUES = {
    "id": "1",
    "number": "ORD0001",
    "isin": "US67066G1040",
    "asset_name": "NVIDIA",
    "exchange": "NAD",
    "status": "OPEN",
    "direction": "BUY",
    "model": "MARKET",
    "units": "10",
    "creation_date_time": "2024-06-15",
}


def _order_json(order_id: int, **overrides: object) -> dict[str, object]:
    return order_json(
        **{
            "id": order_id,
            "number": f"ORD{order_id:04d}",
            "isin": "US67066G1040",
            "assetName": "NVIDIA Corp",
            "exchange": "NAD",
            "creationDateTime": "2024-06-15T10:00:00Z",
            **overrides,
        }
    )


def _search(
    sbplus: Sbplus,
    serve: FakeBroker,
    *tokens: str,
    orders: tuple[dict[str, object], ...] = (),
    fmt: str = "json",
) -> tuple[Route, CliResult]:
    route = serve.paged("GET", _ALL_ORDERS, list(orders))
    result = sbplus("-o", fmt, "orders", "search", "--portfolio", "P1", *tokens)
    return route, result


def _query(sbplus: Sbplus, serve: FakeBroker, *tokens: str) -> Any:
    route, result = _search(sbplus, serve, *tokens)
    assert result.exit_code == 0, result.output
    assert route.hits == 1
    return route.requests[0].url.params


def _kept(
    sbplus: Sbplus, serve: FakeBroker, token: str, *orders: dict[str, object]
) -> list[str]:
    route, result = _search(sbplus, serve, token, orders=orders)
    assert result.exit_code == 0, result.output
    assert set(route.requests[0].url.params.keys()) == _PAGING_ONLY
    return [order["number"] for order in json.loads(result.stdout)]


def _usage_error(sbplus: Sbplus, serve: FakeBroker, *tokens: str) -> str:
    _, result = _search(sbplus, serve, *tokens)
    assert result.exit_code == 2, result.output
    assert serve.requests == []
    return result.output


def test_search_help_lists_the_command(sbplus: Sbplus) -> None:
    result = sbplus("orders", "--help")

    assert result.exit_code == 0
    assert "search" in result.output


def test_search_walks_every_scope_page_by_page(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    params = _query(sbplus, serve, "isin=US67066G1040")

    assert params["pageOffset"] == "1"
    assert params["pageSize"] == "100"


class TestPushdown:
    def test_isin_equality_pushes_down_to_server_filters(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        assert _query(sbplus, serve, "isin=US67066G1040")["isin"] == "US67066G1040"

    def test_status_equality_pushes_down_as_order_state(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = _query(sbplus, serve, "status=OPEN")
        assert params.get_list("orderStates") == ["OPEN"]

    def test_status_matches_case_insensitively(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = _query(sbplus, serve, "status=open")
        assert params.get_list("orderStates") == ["OPEN"]

    def test_server_keys_combine_in_one_request(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = _query(sbplus, serve, "isin=US67066G1040", "status=OPEN")
        assert params["isin"] == "US67066G1040"
        assert params.get_list("orderStates") == ["OPEN"]

    def test_direction_equality_pushes_down(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        assert _query(sbplus, serve, "direction=sell")["orderDirection"] == "SELL"

    def test_number_and_exchange_push_down(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = _query(sbplus, serve, "number=ORD0042", "exchange=NAD")
        assert params["number"] == "ORD0042"
        assert params["exchange"] == "NAD"

    def test_creation_date_range_pushes_down_as_from_and_to(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = _query(
            sbplus,
            serve,
            "creation_date_time>=2024-01-01",
            "creation_date_time<=2024-12-31",
        )
        assert params["from"] == "2024-01-01"
        assert params["to"] == "2024-12-31"

    def test_creation_date_equality_pins_from_and_to_to_same_day(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        params = _query(sbplus, serve, "creation_date_time=2024-06-15")
        assert params["from"] == "2024-06-15"
        assert params["to"] == "2024-06-15"

    def test_substring_value_containing_equals_is_kept_whole(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        assert _query(sbplus, serve, "isin~A=B")["isin"] == "A=B"

    @pytest.mark.parametrize(
        ("token", "expected"),
        [
            ("number=ABC", {"number": "ABC"}),
            ("creation_date_time>=2024-01-01", {"from": "2024-01-01"}),
            ("isin~DE000", {"isin": "DE000"}),
        ],
    )
    def test_existing_tokens_keep_their_key_operator_and_value(
        self, sbplus: Sbplus, serve: FakeBroker, token: str, expected: dict[str, str]
    ) -> None:
        params = _query(sbplus, serve, token)
        sent = {key: params[key] for key in params.keys() if key not in _PAGING_ONLY}
        assert sent == expected

    @pytest.mark.parametrize(
        ("key", "param"),
        [
            ("number", "number"),
            ("isin", "isin"),
            ("exchange", "exchange"),
            ("status", "orderStates"),
            ("creation_date_time", "from"),
        ],
    )
    def test_pushdown_keys_reach_the_server(
        self, sbplus: Sbplus, serve: FakeBroker, key: str, param: str
    ) -> None:
        assert param in _query(sbplus, serve, f"{key}={_SAMPLE_VALUES[key]}")

    @pytest.mark.parametrize("key", ["id", "asset_name", "model", "units"])
    def test_client_only_keys_are_not_pushed_down(
        self, sbplus: Sbplus, serve: FakeBroker, key: str
    ) -> None:
        params = _query(sbplus, serve, f"{key}={_SAMPLE_VALUES[key]}")
        assert set(params.keys()) == _PAGING_ONLY
        assert params["orderDirection"] == "ALL"


class TestClientSidePredicates:
    def test_id_is_a_client_side_predicate_not_a_server_filter(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        kept = _kept(
            sbplus, serve, "id=2", _order_json(1), _order_json(2), _order_json(3)
        )
        assert kept == ["ORD0002"]

    def test_units_range_is_a_client_side_predicate(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        kept = _kept(
            sbplus,
            serve,
            "units>=10",
            _order_json(1, units=10.0),
            _order_json(2, units=25.0),
            _order_json(3, units=5.0),
        )
        assert kept == ["ORD0001", "ORD0002"]

    def test_asset_name_substring_is_case_insensitive_client_predicate(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        kept = _kept(
            sbplus,
            serve,
            "asset_name~nvidia",
            _order_json(1, assetName="NVIDIA Corp"),
            _order_json(2, assetName="Apple Inc"),
        )
        assert kept == ["ORD0001"]

    def test_model_enum_predicate_matches_case_insensitively(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        kept = _kept(
            sbplus,
            serve,
            "model=market",
            _order_json(1, model="MARKET"),
            _order_json(2, model="LIMIT"),
        )
        assert kept == ["ORD0001"]

    def test_substring_predicate_matches_a_value_containing_equals(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        kept = _kept(
            sbplus,
            serve,
            "asset_name~A=B",
            _order_json(1, assetName="xA=Bx"),
            _order_json(2, assetName="xAB x"),
        )
        assert kept == ["ORD0001"]

    def test_search_tokens_combine_with_and(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        orders = (
            _order_json(1, units=5.0, assetName="NVIDIA Corp"),
            _order_json(2, units=20.0, assetName="NVIDIA Corp"),
            _order_json(3, units=20.0, assetName="Apple Inc"),
        )
        _, result = _search(
            sbplus, serve, "units>=10", "asset_name~nvidia", orders=orders
        )

        assert result.exit_code == 0, result.output
        assert [order["number"] for order in json.loads(result.stdout)] == ["ORD0002"]

    def test_search_renders_matching_orders_in_table(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        _, result = _search(
            sbplus, serve, "isin=US67066G1040", orders=(_order_json(42),), fmt="table"
        )

        assert result.exit_code == 0, result.output
        assert "ORD0042" in result.stdout


class TestKeyRegistry:
    @pytest.mark.parametrize("key", _DOCUMENTED_KEYS)
    @pytest.mark.parametrize("operator", _OPERATORS)
    def test_each_documented_key_accepts_exactly_its_operators(
        self, sbplus: Sbplus, serve: FakeBroker, key: str, operator: str
    ) -> None:
        _, result = _search(sbplus, serve, f"{key}{operator}{_SAMPLE_VALUES[key]}")

        if operator in _ALLOWED_OPERATORS[key]:
            assert result.exit_code == 0, result.output
        else:
            assert result.exit_code == 2, result.output
            assert (
                f"Operator '{operator}' is not allowed for key '{key}'" in result.output
            )
            assert serve.requests == []

    def test_unknown_key_raises_usage_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        assert "Unknown search key: 'bogus'" in _usage_error(sbplus, serve, "bogus=1")


class TestUsageErrors:
    def test_malformed_token_without_operator_raises_usage_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _usage_error(sbplus, serve, "justakey")
        assert "Malformed search token 'justakey'" in output

    def test_repeated_key_raises_usage_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _usage_error(sbplus, serve, "isin=A", "isin=B")
        assert "Search key 'isin' appears more than once" in output

    def test_repeated_range_bound_with_same_operator_raises_usage_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _usage_error(
            sbplus,
            serve,
            "creation_date_time>=2024-01-01",
            "creation_date_time>=2024-02-01",
        )
        assert "appears more than once" in output

    def test_invalid_enum_value_raises_usage_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _usage_error(sbplus, serve, "status=NOPE")
        assert "Value 'NOPE' for key 'status' must be one of" in output

    def test_invalid_date_value_raises_usage_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _usage_error(sbplus, serve, "creation_date_time>=15-06-2024")
        assert "is not an ISO date" in output

    def test_non_numeric_value_for_numeric_key_raises_usage_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _usage_error(sbplus, serve, "units>=abc")
        assert "Value 'abc' for key 'units' is not numeric" in output
