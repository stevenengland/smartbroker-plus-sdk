"""How ``sbplus orders calculate`` renders the priced order in every format."""

import json
from pathlib import Path

import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._recorded_requests import (
    json_of,
)
from tests._wire_shapes import (
    calculated_order_json,
)
from tests.cli._box_glyphs import (
    cells,
    header_cells,
)
from tests.cli._harness import (
    Sbplus,
)

_ORDERS = f"{B2B}/portfolios/P1/orders"
_STANDARD_HEADERS = ("ISIN", "Direction", "Units", "Model", "Last Price")
_WIDE_HEADERS = (
    "Total Fee",
    "Total Tax",
    "Settle Amount",
    "Buying Power",
    "Account Balance",
)


def _order_data_json() -> dict[str, object]:
    return calculated_order_json(
        securityIdentifier="US67066G1040",
        depotNumber="12345",
        accountNumberForPayment="67890",
        exanteRequestid="req-001",
        totalFee="0.99",
        totalTax="0.00",
        settleAmount="52.32",
        accountBalance="5000.00",
        lastPrice="51.33",
    )


def _calc_response_json() -> dict[str, object]:
    return {"orderData": _order_data_json(), "fees": []}


@pytest.fixture()
def serve(serve: FakeBroker) -> FakeBroker:
    """A logged-in credential and a calculate endpoint answering the fixture."""
    serve.on("POST", f"{_ORDERS}/calculate/basic", json=_calc_response_json())
    return serve


def _calculate(sbplus: Sbplus, fmt: str) -> str:
    result = sbplus(
        "-o",
        fmt,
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
    )
    assert result.exit_code == 0, result.output
    return result.stdout


class TestCalculateRendersDefaultTable:
    def test_default_output_emits_standard_headers(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _calculate(sbplus, "table")

        assert header_cells(output) == list(_STANDARD_HEADERS)
        assert "51.33" in output


class TestCalculateJson:
    def test_json_output_is_the_whole_priced_order(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _calculate(sbplus, "json")

        rendered = json.loads(output)
        assert rendered["fees"] == []
        for key, value in _order_data_json().items():
            assert rendered["orderData"][key] == value, key
        assert output == f"{json.dumps(rendered, indent=2)}\n"

    def test_json_output_is_what_place_consumes(
        self, sbplus: Sbplus, serve: FakeBroker, tmp_path: Path
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(_calculate(sbplus, "json"), encoding="utf-8")
        place = serve.on(
            "POST",
            f"{_ORDERS}/create/basic",
            json={
                "id": 42,
                "number": "ORD0042",
                "isin": "US67066G1040",
                "assetName": "NVIDIA Corp",
                "assetQuotation": "UNIT",
                "instrumentType": "SHARE",
                "direction": "BUY",
                "exchange": "NAD",
                "units": 1.0,
                "model": "MARKET",
                "status": "OPEN",
                "validityType": "GOOD_FOR_THE_DAY",
                "isCancellable": True,
                "isModifiable": True,
                "creationDateTime": "2026-05-17T10:00:00Z",
                "tradeCurrency": "EUR",
            },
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

        assert result.exit_code == 0, result.output
        sent = json_of(place.requests[0])["orderData"]
        assert sent["exanteRequestid"] == "req-001"
        assert sent["lastPrice"] == "51.33"


class TestCalculateDetailSections:
    def test_detail_emits_three_section_headers_in_order(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _calculate(sbplus, "detail")

        identity_idx = output.find("─── Identity ───")
        params_idx = output.find("─── Order params ───")
        fees_idx = output.find("─── Fees & costs ───")
        assert identity_idx != -1, "Identity section missing"
        assert params_idx != -1, "Order params section missing"
        assert fees_idx != -1, "Fees & costs section missing"
        assert identity_idx < params_idx < fees_idx, "sections out of order"

    def test_detail_emits_indented_field_lines(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _calculate(sbplus, "detail")

        assert "  ISIN: US67066G1040" in output
        assert "  Request ID: req-001" in output
        assert "  Limit: -" in output
        assert "  Account Balance: 5000.00" in output


class TestCalculateWideHeaders:
    def test_wide_emits_standard_then_wide_no_dup(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _calculate(sbplus, "wide")

        assert header_cells(output) == [*_STANDARD_HEADERS, *_WIDE_HEADERS]

    def test_wide_renders_every_column_from_the_response(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = _calculate(sbplus, "wide")

        row = next(line for line in output.splitlines() if "US67066G1040" in line)
        assert [cell for cell in cells(row) if cell] == [
            "US67066G1040",
            "BUY",
            "1.0",
            "MARKET",
            "51.33",
            "0.99",
            "0.00",
            "52.32",
            "10000.00",
            "5000.00",
        ]
