"""Tests for the ``orders cancel`` CLI command.

Every test drives ``sbplus`` through its public entry point against the fake
broker, and asserts what an operator observes: the output, the exit code and
the requests that reached the vendor.
"""

import json

import pytest

from tests._fake_broker import (
    FakeBroker,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._help_assertions import (
    assert_help_documents,
)
from tests.cli._orders_cmd_support import (
    ORDERS,
)


class TestCancelOrder:
    def test_cancel_forwards_order_number_to_resource(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        # "7881447" is the order *number*; the distinct integer id (7875347)
        # is the value the vendor DELETE endpoint rejects (issue old#362).
        route = serve.on("DELETE", f"{ORDERS}/7881447", status=204)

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
        serve.on("DELETE", f"{ORDERS}/7881447", status=204)

        result = sbplus("-o", fmt, "orders", "cancel", "7881447", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert expected in result.stdout
        assert "7881447" in result.stdout

    def test_cancel_json_is_an_object_keyed_by_number(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("DELETE", f"{ORDERS}/7881447", status=204)

        result = sbplus(
            "-o", "json", "orders", "cancel", "7881447", "--portfolio", "P1"
        )

        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout) == {"number": "7881447"}
