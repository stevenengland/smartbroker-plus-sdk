"""Tests for the ``orders modification`` CLI sub-app, driven through ``sbplus``."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests._captured_responses import (
    captured_response,
    carries,
)
from tests._fake_broker import (
    B2B,
    FakeBroker,
    Route,
)
from tests._recorded_requests import (
    json_of,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._help_assertions import (
    assert_help_documents,
)

_ORDER = f"{B2B}/portfolios/{{portfolio}}/orders/{{order}}"
_PROPERTIES = f"{_ORDER}/modification-properties"
_HISTORY = f"{_ORDER}/modification-history"
_CALCULATE = f"{_ORDER}/calculate-modification"
_MODIFY = f"{_ORDER}/modify"
_CORPUS = "limit/sell"
_EXANTE_REQUEST_ID = "52DDF88E-878B-0702-E063-150C260AAC6C"
_CURRENT_LIMIT = 62.45
_NEW_LIMIT = 62.46


def _properties_body() -> Any:
    return captured_response(f"{_CORPUS}/GET_modification-properties.json")


def _order_data() -> dict[str, Any]:
    order: dict[str, Any] = _properties_body()["orderData"]
    return order


def _calc_request() -> dict[str, Any]:
    return {"order_data": _order_data(), "limit": _NEW_LIMIT}


def _modify_request(**modification_values: Any) -> dict[str, Any]:
    calculated = captured_response(f"{_CORPUS}/POST_calculate_modification.json")
    return {
        "order_data": _order_data(),
        "calculated": calculated["modificationValues"],
        "modification_values": modification_values or {"limit": _NEW_LIMIT},
    }


def _write(tmp_path: Path, payload: dict[str, Any]) -> str:
    path = tmp_path / "request.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def _path(route: Route) -> str:
    assert route.hits == 1, f"expected one request, got {route.hits}"
    return route.requests[0].url.path


def _serve_modify(broker: FakeBroker) -> Route:
    return broker.on(
        "POST", _MODIFY, json=captured_response(f"{_CORPUS}/POST_modify.json")
    )


def _modify(sbplus: Sbplus, *argv: str, **kwargs: Any) -> Any:
    return sbplus("orders", "modification", "modify", "7915715", *argv, **kwargs)


class TestHelp:
    def test_group_help_lists_all_subcommands(self, sbplus: Sbplus) -> None:
        result = sbplus("orders", "modification", "--help")
        assert result.exit_code == 0
        for subcmd in ("properties", "history", "calculate", "modify"):
            assert subcmd in result.output

    def test_properties_help_documents_order_id(self, sbplus: Sbplus) -> None:
        result = sbplus("orders", "modification", "properties", "--help")
        assert result.exit_code == 0
        assert "--portfolio" in result.output
        assert_help_documents(result.output, "ORDER_ID")
        assert "Order ID." in result.output

    def test_history_help_documents_order_number(self, sbplus: Sbplus) -> None:
        result = sbplus("orders", "modification", "history", "--help")
        assert result.exit_code == 0
        assert "--portfolio" in result.output
        assert_help_documents(result.output, "ORDER_NUMBER")
        assert "Order number." in result.output

    def test_calculate_help_lists_order_data_file_flag(self, sbplus: Sbplus) -> None:
        result = sbplus("orders", "modification", "calculate", "--help")
        assert result.exit_code == 0
        assert "--order-data-file" in result.output

    def test_modify_help_lists_flags(self, sbplus: Sbplus) -> None:
        result = sbplus("orders", "modification", "modify", "--help")
        assert result.exit_code == 0
        assert "--order-data-file" in result.output
        assert "--yes" in result.output
        assert "--2fa-token" not in result.output

    def test_properties_help_advertises_portfolio_env_var(self, sbplus: Sbplus) -> None:
        result = sbplus("orders", "modification", "properties", "--help")
        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output


class TestProperties:
    def test_fetches_the_order_in_the_portfolio(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _PROPERTIES, json=_properties_body())

        result = sbplus(
            "-o",
            "json",
            "orders",
            "modification",
            "properties",
            "1234567",
            "--portfolio",
            "P1",
        )

        assert result.exit_code == 0, result.output
        assert (
            _path(route)
            == f"{B2B}/portfolios/P1/orders/1234567/modification-properties"
        )
        assert carries(json.loads(result.stdout), _properties_body())

    def test_wide_table_shows_every_capability_column(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", _PROPERTIES, json=_properties_body())

        result = sbplus(
            "-o",
            "wide",
            "orders",
            "modification",
            "properties",
            "1234567",
            "--portfolio",
            "P1",
        )

        assert result.exit_code == 0, result.output
        for header in (
            "Order ID",
            "Modifiable",
            "Can Change Limit",
            "Can Change Stop Limit",
            "Can Change Model",
            "Can Change Trailing Stop",
            "Can Change Validity Datetime",
        ):
            assert header in result.stdout, f"Missing header: {header!r}"
        assert "7915715" in result.stdout

    def test_detail_lists_the_capabilities(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", _PROPERTIES, json=_properties_body())

        result = sbplus(
            "-o",
            "detail",
            "orders",
            "modification",
            "properties",
            "1234567",
            "--portfolio",
            "P1",
        )

        assert result.exit_code == 0, result.output
        assert "Order ID: 7915715" in result.stdout
        assert "CanChangeLimit: True" in result.stdout
        assert "CanChangeModel: False" in result.stdout
        assert "CanChangeValidity: True" in result.stdout

    def test_env_supplies_portfolio_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _PROPERTIES, json=_properties_body())

        result = sbplus(
            "orders",
            "modification",
            "properties",
            "1234567",
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert _path(route).startswith(f"{B2B}/portfolios/P-ENV/")

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _PROPERTIES, json=_properties_body())

        result = sbplus(
            "orders",
            "modification",
            "properties",
            "1234567",
            "--portfolio",
            "P-FLAG",
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert _path(route).startswith(f"{B2B}/portfolios/P-FLAG/")

    def test_rejects_legacy_positional_portfolio_argument(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", _PROPERTIES, json=_properties_body())

        result = sbplus("orders", "modification", "properties", "P1", "1234567")

        assert result.exit_code == 2
        assert serve.api_requests() == []


class TestHistory:
    def _serve(self, broker: FakeBroker) -> Route:
        return broker.on(
            "GET",
            _HISTORY,
            json=captured_response(f"{_CORPUS}/GET_modification-history.json"),
        )

    def test_fetches_the_order_number_in_the_portfolio(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = self._serve(serve)

        result = sbplus(
            "-o",
            "json",
            "orders",
            "modification",
            "history",
            "7941498",
            "--portfolio",
            "P1",
        )

        assert result.exit_code == 0, result.output
        assert (
            _path(route) == f"{B2B}/portfolios/P1/orders/7941498/modification-history"
        )
        entries = json.loads(result.stdout)
        assert len(entries) == 1, entries
        entry = entries[0]
        assert entry["id"] == 12515
        assert entry["requestNumber"] == "01"

    def test_wide_table_shows_every_history_column(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        self._serve(serve)

        result = sbplus(
            "-o",
            "wide",
            "orders",
            "modification",
            "history",
            "7941498",
            "--portfolio",
            "P1",
        )

        assert result.exit_code == 0, result.output
        for header in (
            "ID",
            "Status",
            "Created",
            "Modified",
            "Request Number",
            "Model",
            "Limit",
            "Stop Limit",
            "Validity Type",
        ):
            assert header in result.stdout, f"Missing header: {header!r}"
        assert "Modification History (1 total)" in result.stdout
        assert "12515" in result.stdout
        assert "63.48" in result.stdout

    def test_detail_lists_each_entry(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        self._serve(serve)

        result = sbplus(
            "-o",
            "detail",
            "orders",
            "modification",
            "history",
            "7941498",
            "--portfolio",
            "P1",
        )

        assert result.exit_code == 0, result.output
        assert result.stdout.splitlines() == [
            "ID: 12515",
            "Status: ACTIVE",
            "Created: 2026-05-29T08:03:57",
            "Modified: 2026-05-29T08:03:57",
        ]


class TestCalculateModification:
    def _serve(self, broker: FakeBroker) -> Route:
        return broker.on(
            "POST",
            _CALCULATE,
            json=captured_response(f"{_CORPUS}/POST_calculate_modification.json"),
        )

    def test_posts_the_requested_values_for_the_order(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = self._serve(serve)

        result = sbplus(
            "orders",
            "modification",
            "calculate",
            "1234567",
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _calc_request()),
        )

        assert result.exit_code == 0, result.output
        assert (
            _path(route) == f"{B2B}/portfolios/P1/orders/1234567/calculate-modification"
        )
        body = json_of(route.requests[0])
        assert body["limit"] == pytest.approx(_NEW_LIMIT)
        assert body["orderData"]["id"] == 7915715

    def test_stdin_input_behaves_like_file(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = self._serve(serve)

        result = sbplus(
            "orders",
            "modification",
            "calculate",
            "1234567",
            "--portfolio",
            "P1",
            "--order-data-file",
            "-",
            input=json.dumps(_calc_request()),
        )

        assert result.exit_code == 0, result.output
        assert json_of(route.requests[0])["limit"] == pytest.approx(_NEW_LIMIT)

    def test_malformed_input_rejected_before_the_wire(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        self._serve(serve)

        result = sbplus(
            "orders",
            "modification",
            "calculate",
            "1234567",
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, {"unknown": "shape"}),
        )

        assert result.exit_code != 0
        assert serve.api_requests() == []

    def test_table_shows_the_standard_columns(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        self._serve(serve)

        result = sbplus(
            "-o",
            "table",
            "orders",
            "modification",
            "calculate",
            "1234567",
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _calc_request()),
        )

        assert result.exit_code == 0, result.output
        for header in ("Model", "Limit", "Stop Limit", "Validity Type"):
            assert header in result.stdout, f"Missing header: {header!r}"
        assert "Request ID" not in result.stdout
        assert "62.46" in result.stdout

    def test_json_is_the_wire_shape(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        self._serve(serve)

        result = sbplus(
            "-o",
            "json",
            "orders",
            "modification",
            "calculate",
            "1234567",
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _calc_request()),
        )

        assert result.exit_code == 0, result.output
        rendered = json.loads(result.stdout)["modificationValues"]
        assert rendered["exanteRequestid"] == _EXANTE_REQUEST_ID
        assert rendered["limit"] == pytest.approx(_NEW_LIMIT)
        assert rendered["model"] == "LIMIT"
        assert rendered["validityType"] == "GOOD_FOR_THE_DAY"

    def test_detail_groups_the_calculated_values(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        self._serve(serve)

        result = sbplus(
            "-o",
            "detail",
            "orders",
            "modification",
            "calculate",
            "1234567",
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _calc_request()),
        )

        assert result.exit_code == 0, result.output
        assert [line.strip() for line in result.stdout.splitlines()] == [
            "─── Identity ───",
            f"Request ID: {_EXANTE_REQUEST_ID}",
            "─── Modification params ───",
            "Model: LIMIT",
            "Limit: 62.46",
            "Stop Limit: -",
            "Trailing Stop: -",
            "Trailing Stop Type: -",
            "─── Validity ───",
            "Type: GOOD_FOR_THE_DAY",
            "Date Time: 2026-05-28T00:00:00",
        ]


class TestModifyOrder:
    def test_yes_posts_the_modification_and_renders_the_order(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_modify(serve)

        result = _modify(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _modify_request()),
            "--yes",
        )

        assert result.exit_code == 0, result.output
        assert _path(route) == f"{B2B}/portfolios/P1/orders/7915715/modify"
        body = json_of(route.requests[0])
        assert body["modificationValues"] == {"limit": _NEW_LIMIT}
        assert body["exanteRequestid"] == _EXANTE_REQUEST_ID
        assert body["orderData"]["limit"] == pytest.approx(_CURRENT_LIMIT)

    def test_stdin_input_behaves_like_file(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = _serve_modify(serve)

        result = _modify(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            "-",
            "--yes",
            input=json.dumps(_modify_request()),
        )

        assert result.exit_code == 0, result.output
        assert route.hits == 1

    def test_n_answer_aborts_without_modifying(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_modify(serve)

        result = _modify(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _modify_request()),
            tty=True,
            input="n\n",
        )

        assert result.exit_code == 0, result.output
        assert "aborted by user" in result.stdout
        assert route.hits == 0

    def test_non_tty_prints_pointer_message(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_modify(serve)

        result = _modify(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _modify_request()),
        )

        assert result.exit_code == 0, result.output
        assert "pass --yes to modify in a non-interactive context" in result.stdout
        assert route.hits == 0

    def test_empty_diff_aborts_without_modifying(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_modify(serve)
        unchanged = _modify_request(limit=_CURRENT_LIMIT)

        result = _modify(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, unchanged),
        )

        assert result.exit_code == 0, result.output
        assert "no changes requested" in result.stdout
        assert route.hits == 0

    def test_malformed_input_rejected_before_the_wire(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_modify(serve)

        result = _modify(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, {"not_a_modify_request": True}),
            "--yes",
        )

        assert result.exit_code != 0
        assert serve.api_requests() == []

    def test_vendor_rejection_surfaces_as_validation_error(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = serve.on(
            "POST",
            _MODIFY,
            status=400,
            json={
                "title": "Bad Request",
                "status": 400,
                "detail": "order rejected by vendor",
            },
        )

        result = _modify(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _modify_request()),
            "--yes",
        )

        assert result.exit_code == 4
        assert "order rejected by vendor" in result.stderr
        assert route.hits == 1

    def test_table_shows_the_order_view_columns(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_modify(serve)

        result = _modify(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _modify_request()),
            "--yes",
            stdout_tty=True,
        )

        assert result.exit_code == 0, result.output
        for header in (
            "ID",
            "Number",
            "ISIN",
            "Name",
            "Direction",
            "Units",
            "Model",
            "Status",
        ):
            assert header in result.stdout, f"Missing header: {header!r}"
        assert "DE0007100000" in result.stdout

    def test_json_is_the_wire_shape(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_modify(serve)

        result = _modify(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _modify_request()),
            "--yes",
        )

        assert result.exit_code == 0, result.output
        wire = captured_response(f"{_CORPUS}/POST_modify.json")
        assert carries(json.loads(result.stdout), wire)


class TestModifyConfirmPromptPortfolioRendering:
    """The modify prompt surfaces the resolved portfolio (and env source)."""

    def test_env_sourced_portfolio_annotated_in_confirm_prompt(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_modify(serve)

        result = _modify(
            sbplus,
            "--order-data-file",
            _write(tmp_path, _modify_request()),
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert "Portfolio: P-ENV  [env: SMARTBROKER_PORTFOLIO]" in result.stdout
        assert route.hits == 0

    def test_flag_sourced_portfolio_renders_without_annotation(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_modify(serve)

        result = _modify(
            sbplus,
            "--portfolio",
            "P-FLAG",
            "--order-data-file",
            _write(tmp_path, _modify_request()),
        )

        assert result.exit_code == 0, result.output
        assert "Portfolio: P-FLAG" in result.stdout
        assert "[env: SMARTBROKER_PORTFOLIO]" not in result.stdout
        assert route.hits == 0
