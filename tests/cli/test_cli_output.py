"""The ``-o`` output formats, observed on commands that render each shape.

``exchange-mapping list`` renders a list of models through a view without a
detail renderer, ``positions list`` an empty page, ``orders cancel`` a record
that is not a model.
"""

from __future__ import annotations

import json

import pytest

from tests._exchange_mapping_fixtures import (
    entry_json,
    list_json,
)
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests.cli._harness import (
    Sbplus,
)

_EXCHANGE_MAPPINGS = "/trading/api/v1/exchangeMappingList"
_POSITIONS = f"{B2B}/portfolios/P1/positions"
_MAPPINGS = (
    entry_json(),
    entry_json(coperitus="GAT", ariva="GETTEX", name="gettex"),
)


@pytest.fixture()
def serve(serve: FakeBroker) -> FakeBroker:
    """A logged-in sandbox credential and two exchange mappings."""
    serve.on("GET", _EXCHANGE_MAPPINGS, json=list_json(*_MAPPINGS))
    return serve


@pytest.mark.parametrize("output_format", ["table", "wide", "detail", "json"])
def test_every_output_format_is_accepted(
    sbplus: Sbplus, serve: FakeBroker, output_format: str
) -> None:
    result = sbplus("-o", output_format, "exchange-mapping", "list")

    assert result.exit_code == 0, result.output
    assert "GETTEX" in result.stdout


def test_unknown_output_format_is_a_usage_error(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    result = sbplus("-o", "yaml", "exchange-mapping", "list")

    assert result.exit_code == 2
    assert serve.api_requests() == []


def test_table_titles_the_list_with_its_total(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    result = sbplus("-o", "table", "exchange-mapping", "list")

    assert result.exit_code == 0, result.output
    assert "Exchange Mappings (2 total)" in result.stdout
    for header in ("Coperitus Code", "Ariva Code", "Name"):
        assert header in result.stdout
    assert "NASDAQ (US)" in result.stdout
    assert "gettex" in result.stdout


def test_json_renders_a_list_as_its_wire_entries(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    result = sbplus("-o", "json", "exchange-mapping", "list")

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == list(_MAPPINGS)


def test_detail_without_a_renderer_lists_each_wire_field(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    result = sbplus("-o", "detail", "exchange-mapping", "list")

    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines() == [
        "coperitusNaming: NAD",
        "arivaNaming: NASDAQ",
        "name: NASDAQ (US)",
        "coperitusNaming: GAT",
        "arivaNaming: GETTEX",
        "name: gettex",
    ]


def test_empty_list_titles_the_table_without_a_total(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _POSITIONS, json={"items": [], "size": 0, "total": 0})

    table = sbplus("-o", "table", "positions", "list", "--portfolio", "P1")
    as_json = sbplus("-o", "json", "positions", "list", "--portfolio", "P1")

    assert table.exit_code == 0, table.output
    assert "Positions" in table.stdout
    assert "total" not in table.stdout
    assert json.loads(as_json.stdout) == []


def test_json_of_a_record_that_is_not_a_model_is_still_a_json_document(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("DELETE", f"{B2B}/portfolios/P1/orders/ORD1", status=204)

    result = sbplus("-o", "json", "orders", "cancel", "ORD1", "--portfolio", "P1")

    assert result.exit_code == 0, result.output
    assert "ORD1" in json.dumps(json.loads(result.stdout))


def test_success_and_error_lines_go_to_stderr(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", f"{B2B}/health", json={"status": "UP"})
    serve.on("GET", _POSITIONS, status=404, json={"title": "Not Found"})

    healthy = sbplus("health", "check")
    missing = sbplus("positions", "list", "--portfolio", "P1")

    assert healthy.exit_code == 0, healthy.output
    assert healthy.stdout == ""
    assert healthy.stderr.startswith("✓ ")
    assert missing.exit_code == 3
    assert missing.stdout == ""
    assert "Not Found" in missing.stderr
