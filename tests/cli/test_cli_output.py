"""The ``-o`` output formats, observed on commands that render each shape.

``exchange-mapping list`` renders a list of models through a view without a
detail renderer, ``positions list`` an empty page, ``orders cancel`` a record
that is not a model.

Runs whose stdout must be a real pipe or a terminal, or whose colour is
forced, go through ``fresh_sbplus``: in-process, stdout is an in-memory
buffer and the consoles were built with colour off.
"""

from __future__ import annotations

import json
import re
import sys

import pytest
import typer
from mockito import when

from tests._exchange_mapping_fixtures import (
    entry_json,
    list_json,
)
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._seeding import (
    Seeder,
)
from tests.cli._fresh_sbplus import (
    FreshSbplus,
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
_MUNICH = entry_json(coperitus="MUN", ariva="MUENCHEN", name="Börse München")
# A dumb or unknown TERM switches Rich's colour off even when it is forced, and
# an empty NO_COLOR counts as unset, so the child's default cannot hide it.
_COLOUR_CAPABLE = {"TERM": "xterm-256color", "NO_COLOR": ""}
_FOREGROUND_COLOUR = re.compile(r"\x1b\[(?:\d+;)*(?:3[0-7]|38;[25];[\d;]+)m")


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


def test_piped_json_is_indented_in_wire_order_with_text_unescaped(
    sbplus: Sbplus, seed: Seeder, broker: FakeBroker
) -> None:
    seed.credential()
    broker.on("GET", _EXCHANGE_MAPPINGS, json=list_json(_MUNICH))

    result = sbplus("-o", "json", "exchange-mapping", "list")

    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines() == [
        "[",
        "  {",
        '    "coperitusNaming": "MUN",',
        '    "arivaNaming": "MUENCHEN",',
        '    "name": "Börse München"',
        "  }",
        "]",
    ]
    assert result.stdout.endswith("\n")


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows reports a write to a pipe nobody reads as EINVAL, not a broken pipe",
)
def test_a_run_whose_reader_has_gone_ends_quietly(
    fresh_sbplus: FreshSbplus, seed: Seeder, broker: FakeBroker
) -> None:
    seed.credential(base_url=fresh_sbplus.base_url)
    route = broker.on("GET", _EXCHANGE_MAPPINGS, json=list_json(*_MAPPINGS))

    result = fresh_sbplus("-o", "json", "exchange-mapping", "list", stdout="gone")

    assert route.hits == 1
    assert result.returncode == 1
    assert result.stderr == ""


def test_json_without_a_stdout_stream_does_not_fail(
    sbplus: Sbplus, seed: Seeder, broker: FakeBroker
) -> None:
    """``sbplus … >&-`` starts Python with ``sys.stdout`` set to ``None``.

    Click hands back ``None`` for a missing stream and its echo then writes
    nothing; the in-process runner always gives the CLI a stdout, so the
    missing one is the stream Click reports.
    """
    seed.credential()
    broker.on("GET", _EXCHANGE_MAPPINGS, json=list_json(*_MAPPINGS))
    when(typer).get_text_stream("stdout").thenReturn(None)

    result = sbplus("-o", "json", "exchange-mapping", "list")

    assert result.exit_code == 0, result.output


@pytest.mark.skipif(sys.platform == "win32", reason="pseudo-terminals are POSIX-only")
def test_json_on_a_terminal_is_highlighted(
    fresh_sbplus: FreshSbplus, seed: Seeder, broker: FakeBroker
) -> None:
    seed.credential(base_url=fresh_sbplus.base_url)
    broker.on("GET", _EXCHANGE_MAPPINGS, json=list_json(*_MAPPINGS))

    result = fresh_sbplus(
        "-o",
        "json",
        "exchange-mapping",
        "list",
        env=_COLOUR_CAPABLE,
        stdout="terminal",
    )

    assert result.returncode == 0, result.stderr
    assert _FOREGROUND_COLOUR.search(result.stdout), result.stdout
    assert '"coperitusNaming"' in result.stdout


@pytest.mark.parametrize("forcing", ["FORCE_COLOR", "TTY_COMPATIBLE"])
def test_piped_json_carries_no_colour_when_colour_is_forced(
    fresh_sbplus: FreshSbplus, seed: Seeder, broker: FakeBroker, forcing: str
) -> None:
    """Rich takes either variable to mean a terminal, even on a pipe."""
    seed.credential(base_url=fresh_sbplus.base_url)
    broker.on("GET", _EXCHANGE_MAPPINGS, json=list_json(*_MAPPINGS))

    result = fresh_sbplus(
        "-o", "json", "exchange-mapping", "list", env={**_COLOUR_CAPABLE, forcing: "1"}
    )

    assert result.returncode == 0, result.stderr
    assert "\x1b" not in result.stdout
    assert json.loads(result.stdout) == list(_MAPPINGS)
