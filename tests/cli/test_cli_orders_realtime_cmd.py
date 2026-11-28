"""Tests for the ``orders realtime`` CLI sub-app, driven through ``sbplus``."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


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
    CliResult,
    Sbplus,
)

_CALCULATE = f"{B2B}/portfolios/{{portfolio}}/orders/calculate/realtime"
_PLACE = f"{B2B}/portfolios/{{portfolio}}/orders/create/realtime"
_ACCOUNT = "67890"
_PROBLEM = {"title": "Bad Request", "status": 400, "detail": "rejected by vendor"}


def _calc_response() -> dict[str, Any]:
    body: dict[str, Any] = captured_response("quote/buy/POST_calculate.json")
    body["orderData"]["accountNumberForPayment"] = _ACCOUNT
    return body


def _write(tmp_path: Path, payload: dict[str, Any]) -> str:
    path = tmp_path / "calc.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def _only_request(route: Route) -> Any:
    assert route.hits == 1, f"expected one request, got {route.hits}"
    return route.requests[0]


def _serve_calculate(broker: FakeBroker) -> Route:
    return broker.on("POST", _CALCULATE, json=_calc_response())


def _serve_place(broker: FakeBroker) -> Route:
    return broker.on(
        "POST", _PLACE, json=captured_response("quote/buy/POST_place.json")
    )


def _calculate(sbplus: Sbplus, *argv: str, **kwargs: Any) -> CliResult:
    return sbplus("orders", "realtime", "calculate", *argv, **kwargs)


def _place(sbplus: Sbplus, *argv: str, **kwargs: Any) -> CliResult:
    return sbplus("orders", "realtime", "place", *argv, **kwargs)


_BUY = (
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
)


class TestCalculateRealtimeOrder:
    def test_sell_with_model_quote_wires_all_fields(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = _serve_calculate(serve)

        result = _calculate(
            sbplus,
            "--portfolio",
            "P",
            "--isin",
            "US0378331005",
            "--exchange",
            "EDG",
            "--direction",
            "sell",
            "--units",
            "1",
            "--custody-country",
            "DE",
            "--model",
            "quote",
        )

        assert result.exit_code == 0, result.output
        request = _only_request(route)
        assert request.url.path == f"{B2B}/portfolios/P/orders/calculate/realtime"
        assert json_of(request) == {
            "direction": "SELL",
            "isin": "US0378331005",
            "exchange": "EDG",
            "units": 1.0,
            "custodyCountry": "DE",
            "model": "QUOTE",
        }

    def test_buy_omits_optional_fields(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        route = _serve_calculate(serve)

        result = _calculate(sbplus, *_BUY)

        assert result.exit_code == 0, result.output
        body = json_of(_only_request(route))
        assert body["direction"] == "BUY"
        assert "custodyCountry" not in body
        assert "model" not in body

    def test_invalid_direction_rejected(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = _calculate(
            sbplus,
            "--portfolio",
            "P",
            "--isin",
            "US0378331005",
            "--exchange",
            "EDG",
            "--direction",
            "xyz",
            "--units",
            "1",
        )

        assert result.exit_code == 2
        assert serve.api_requests() == []

    def test_missing_units_rejected(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        result = _calculate(
            sbplus,
            "--portfolio",
            "P",
            "--isin",
            "US0378331005",
            "--exchange",
            "EDG",
            "--direction",
            "buy",
        )

        assert result.exit_code == 2
        assert serve.api_requests() == []

    def test_vendor_rejection_surfaces_as_validation_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("POST", _CALCULATE, status=400, json=_PROBLEM)

        result = _calculate(sbplus, *_BUY, "--custody-country", "INVALID")

        assert result.exit_code == 4
        assert "rejected by vendor" in result.stderr
        assert route.hits == 1

    def test_table_shows_the_standard_columns(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        _serve_calculate(serve)

        result = sbplus("-o", "table", "orders", "realtime", "calculate", *_BUY)

        assert result.exit_code == 0, result.output
        for header in ("ISIN", "Direction", "Units", "Realtime Price", "Buying Power"):
            assert header in result.stdout, f"Missing header: {header!r}"
        assert "Total Fee" not in result.stdout
        assert "50.32" in result.stdout

    def test_json_is_the_wire_shape(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        _serve_calculate(serve)

        result = sbplus("-o", "json", "orders", "realtime", "calculate", *_BUY)

        assert result.exit_code == 0, result.output
        assert carries(json.loads(result.stdout), _calc_response())

    def test_detail_groups_identity_params_and_costs(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        _serve_calculate(serve)

        result = sbplus("-o", "detail", "orders", "realtime", "calculate", *_BUY)

        assert result.exit_code == 0, result.output
        lines = [line.strip() for line in result.stdout.splitlines()]
        assert lines[0] == "─── Identity ───"
        assert "Transaction Number: 3WLWY638QSY0IHHF" in lines
        assert "Direction: BUY" in lines
        assert "Realtime Price: 50.32" in lines
        assert "Quotation: UNIT" in lines
        assert "Settle Amount: 51.32" in lines
        assert "Account Balance: 149937.94" in lines


class TestRealtimeExchangeEnvSupport:
    def _argv(self, *exchange: str) -> list[str]:
        return [
            "--portfolio",
            "P",
            "--isin",
            "US0378331005",
            *exchange,
            "--direction",
            "buy",
            "--units",
            "1",
        ]

    def test_env_supplies_exchange_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = _serve_calculate(serve)

        result = _calculate(sbplus, *self._argv(), env={"SMARTBROKER_EXCHANGE": "EDG"})

        assert result.exit_code == 0, result.output
        assert json_of(_only_request(route))["exchange"] == "EDG"

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = _serve_calculate(serve)

        result = _calculate(
            sbplus,
            *self._argv("--exchange", "NAD"),
            env={"SMARTBROKER_EXCHANGE": "EDG"},
        )

        assert result.exit_code == 0, result.output
        assert json_of(_only_request(route))["exchange"] == "NAD"


class TestRealtimePortfolioEnvSupport:
    def _argv(self, *portfolio: str) -> list[str]:
        return [
            *portfolio,
            "--isin",
            "US0378331005",
            "--exchange",
            "EDG",
            "--direction",
            "buy",
            "--units",
            "1",
        ]

    def test_env_supplies_portfolio_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = _serve_calculate(serve)

        result = _calculate(
            sbplus, *self._argv(), env={"SMARTBROKER_PORTFOLIO": "P-ENV"}
        )

        assert result.exit_code == 0, result.output
        assert _only_request(route).url.path.startswith(f"{B2B}/portfolios/P-ENV/")

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = _serve_calculate(serve)

        result = _calculate(
            sbplus,
            *self._argv("--portfolio", "P-FLAG"),
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert _only_request(route).url.path.startswith(f"{B2B}/portfolios/P-FLAG/")

    def test_help_advertises_portfolio_env_var(self, sbplus: Sbplus) -> None:
        result = sbplus("orders", "realtime", "calculate", "--help")

        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output


class TestOrdersRealtimePlace:
    def test_yes_places_the_calculated_order(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_place(serve)
        calc = _calc_response()

        result = _place(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, calc),
            "--yes",
        )

        assert result.exit_code == 0, result.output
        request = _only_request(route)
        assert request.url.path == f"{B2B}/portfolios/P1/orders/create/realtime"
        assert json_of(request) == {"orderData": calc["orderData"]}

    def test_customer_id_sent_when_supplied(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_place(serve)

        result = _place(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _calc_response()),
            "--yes",
            "--customer-id",
            "CUST-42",
        )

        assert result.exit_code == 0, result.output
        assert json_of(_only_request(route))["customerId"] == "CUST-42"

    def test_stdin_input_behaves_like_file(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = _serve_place(serve)

        result = _place(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            "-",
            "--yes",
            input=json.dumps(_calc_response()),
        )

        assert result.exit_code == 0, result.output
        assert route.hits == 1

    def test_confirm_n_aborts_without_placing(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_place(serve)

        result = _place(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _calc_response()),
            tty=True,
            input="n\n",
        )

        assert result.exit_code == 0, result.output
        assert "aborted by user" in result.stdout
        assert route.hits == 0

    def test_malformed_input_missing_order_data_key(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_place(serve)

        result = _place(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, {"someOtherKey": "value"}),
            "--yes",
        )

        assert result.exit_code == 2
        assert "Payload missing 'orderData' key" in result.stderr
        assert serve.api_requests() == []

    def test_vendor_rejection_surfaces_as_validation_error(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = serve.on("POST", _PLACE, status=400, json=_PROBLEM)

        result = _place(
            sbplus,
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _calc_response()),
            "--yes",
        )

        assert result.exit_code == 4
        assert "rejected by vendor" in result.stderr
        assert route.hits == 1

    def test_table_shows_the_order_view_columns(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_place(serve)

        result = sbplus(
            "-o",
            "table",
            "orders",
            "realtime",
            "place",
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _calc_response()),
            "--yes",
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
        assert "7918960" in result.stdout

    def test_json_is_the_wire_shape(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        _serve_place(serve)

        result = sbplus(
            "-o",
            "json",
            "orders",
            "realtime",
            "place",
            "--portfolio",
            "P1",
            "--order-data-file",
            _write(tmp_path, _calc_response()),
            "--yes",
        )

        assert result.exit_code == 0, result.output
        wire = captured_response("quote/buy/POST_place.json")
        assert carries(json.loads(result.stdout), wire)


class TestRealtimePlaceConfirmPromptPortfolioRendering:
    """The realtime place prompt surfaces the resolved portfolio (and env source)."""

    def test_env_sourced_portfolio_annotated_in_confirm_prompt(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_place(serve)

        result = _place(
            sbplus,
            "--order-data-file",
            _write(tmp_path, _calc_response()),
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert "Portfolio: P-ENV  [env: SMARTBROKER_PORTFOLIO]" in result.stdout
        assert "aborted by user" in result.stdout
        assert route.hits == 0

    def test_flag_sourced_portfolio_renders_without_annotation(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        route = _serve_place(serve)

        result = _place(
            sbplus,
            "--portfolio",
            "P-FLAG",
            "--order-data-file",
            _write(tmp_path, _calc_response()),
        )

        assert result.exit_code == 0, result.output
        assert "Portfolio: P-FLAG" in result.stdout
        assert "[env: SMARTBROKER_PORTFOLIO]" not in result.stdout
        assert f"Account: {_ACCOUNT}" in result.stdout
        assert route.hits == 0
