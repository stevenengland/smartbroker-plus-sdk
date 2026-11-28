"""How ``sbplus orders place`` renders the order the broker accepted."""

import json
from pathlib import Path

import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
    Route,
)
from tests._seeding import (
    Seeder,
)
from tests._wire_shapes import (
    calculation_json,
    order_json,
)
from tests.cli._box_glyphs import (
    header_cells,
)
from tests.cli._harness import (
    Sbplus,
)

_ORDERS = f"{B2B}/portfolios/P1/orders"
_STANDARD_HEADERS = (
    "ID",
    "Number",
    "ISIN",
    "Name",
    "Direction",
    "Units",
    "Model",
    "Status",
)


def _order_json() -> dict[str, object]:
    return order_json(id=42, number="ORD0042")


def _raw_calc_payload() -> dict[str, object]:
    return calculation_json(
        isin="US0378331005",
        securityIdentifier="US0378331005",
        depotNumber="12345",
        accountNumberForPayment="67890",
        exchange="EDG",
        exanteRequestid="req-001",
        totalFee="0.99",
        settleAmount="52.32",
    )


@pytest.fixture()
def place(seed: Seeder, broker: FakeBroker) -> Route:
    """A logged-in credential and a create endpoint accepting the order."""
    seed.credential()
    return broker.on("POST", f"{_ORDERS}/create/basic", json=_order_json())


def _place(sbplus: Sbplus, tmp_path: Path, fmt: str) -> str:
    calc_file = tmp_path / "calc.json"
    calc_file.write_text(json.dumps(_raw_calc_payload()), encoding="utf-8")
    result = sbplus(
        "-o",
        fmt,
        "orders",
        "place",
        "--portfolio",
        "P1",
        "--order-data-file",
        str(calc_file),
        "--yes",
    )
    assert result.exit_code == 0, result.output
    return result.stdout


class TestPlaceRendersDefaultTable:
    def test_default_output_emits_order_view_standard_headers(
        self, sbplus: Sbplus, place: Route, tmp_path: Path
    ) -> None:
        output = _place(sbplus, tmp_path, "table")

        assert place.hits == 1
        assert header_cells(output) == list(_STANDARD_HEADERS)
        assert "ORD0042" in output


class TestPlaceJson:
    def test_json_output_is_the_accepted_order(
        self, sbplus: Sbplus, place: Route, tmp_path: Path
    ) -> None:
        output = _place(sbplus, tmp_path, "json")

        rendered = json.loads(output)
        for key, value in _order_json().items():
            assert rendered[key] == value, key
        assert output == f"{json.dumps(rendered, indent=2)}\n"
