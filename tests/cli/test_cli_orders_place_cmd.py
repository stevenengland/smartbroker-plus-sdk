"""Tests for the ``orders place`` CLI command and its order payload file.

Every test drives ``sbplus`` through its public entry point against the fake
broker, and asserts what an operator observes: the output, the exit code and
the requests that reached the vendor.
"""

import io
import json
from pathlib import Path

import pytest

from smartbroker_plus_sdk import CalculatedOrder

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
from tests.cli._orders_cmd_support import (
    ORDERS,
    calc_response_json,
    numbered_order_json,
    validation_problem,
)

_PLACE = f"{ORDERS}/create/basic"


@pytest.fixture()
def calc_file(tmp_path: Path) -> Path:
    """A saved calculate response, as ``orders calculate -o json`` leaves it."""
    path = tmp_path / "calc.json"
    path.write_text(json.dumps(calc_response_json()), encoding="utf-8")
    return path


class TestPlaceOrder:
    def _place_route(self, serve: FakeBroker) -> Route:
        return serve.on("POST", _PLACE, json=numbered_order_json(42))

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
            input=json.dumps(calc_response_json()),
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
            input=json.dumps(calc_response_json()),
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
            json=validation_problem("ORDER_REJECTED: order rejected by vendor"),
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
        # A backslash, which every Windows path holds, must not come back
        # doubled, as an OSError's repr of the file name would show it.
        directory = tmp_path / r"orders\[/bold]"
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
        calculated = CalculatedOrder.model_validate(calc_response_json()["orderData"])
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
