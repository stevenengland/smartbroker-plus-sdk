"""Tests for the ``orders`` CLI help and its ``get`` and ``get-by-id`` commands.

Every test drives ``sbplus`` through its public entry point against the fake
broker, and asserts what an operator observes: the output, the exit code and
the requests that reached the vendor.
"""

import json

from tests._fake_broker import (
    FakeBroker,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._help_assertions import (
    assert_help_documents,
    assert_help_omits,
)
from tests.cli._orders_cmd_support import (
    ORDERS,
    numbered_order_json,
    orders_page,
)


def test_orders_help(sbplus: Sbplus) -> None:
    result = sbplus("orders", "--help")
    assert result.exit_code == 0
    assert "list" in result.output
    assert "get" in result.output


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
        route = serve.on(
            "GET", f"{ORDERS}/ORD0042", json=orders_page(numbered_order_json(42))
        )

        result = sbplus("orders", "get", "ORD0042", "--portfolio", "P1")

        assert result.exit_code == 0, result.output
        assert route.hits == 1
        assert json.loads(result.stdout)["number"] == "ORD0042"

    def test_not_found_reports_message_naming_order_number(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", f"{ORDERS}/999", json=orders_page())

        result = sbplus("orders", "get", "999", "--portfolio", "P1")

        assert result.exit_code == 3
        assert "No order with number 999 found." in result.output

    def test_not_found_on_transport_404_reports_message(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", f"{ORDERS}/999", status=404, json={"detail": "not found"})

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
        route = serve.on(
            "GET", f"{ORDERS}/byid/8243697", json=numbered_order_json(8243697)
        )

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
        serve.on("GET", f"{ORDERS}/byid/999", status=404, json={"detail": "gone"})

        result = sbplus("orders", "get-by-id", "999", "--portfolio", "P1")

        assert result.exit_code == 3
        assert "No order with internal id 999 found." in result.output
