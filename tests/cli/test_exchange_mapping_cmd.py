"""Tests for the exchange-mapping CLI command."""

import logging

import pytest

from tests._exchange_mapping_fixtures import (
    entry_json,
    list_json,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests.cli._harness import (
    Sbplus,
)

_EXCHANGE_MAPPING = "/trading/api/v1/exchangeMappingList"
_RETRY_LOGGER = "smartbroker_plus_sdk._transport._http_transport"
_RETRY_EXHAUSTED_EXIT = 7


def test_exchange_mapping_list_displays_entries(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    route = serve.on(
        "GET",
        _EXCHANGE_MAPPING,
        json=list_json(entry_json(coperitus="NAD", ariva="NAD_ARIVA", name="NASDAQ")),
    )

    result = sbplus("-o", "table", "exchange-mapping", "list")

    assert result.exit_code == 0, result.output
    assert route.hits == 1
    assert "NAD" in result.stdout
    assert "NAD_ARIVA" in result.stdout
    assert "NASDAQ" in result.stdout


def test_exchange_mapping_list_api_error_exits_nonzero(
    sbplus: Sbplus, serve: FakeBroker, caplog: pytest.LogCaptureFixture
) -> None:
    serve.on("GET", _EXCHANGE_MAPPING, status=503, json={"title": "unavailable"})

    with caplog.at_level(logging.WARNING, logger=_RETRY_LOGGER):
        result = sbplus("exchange-mapping", "list")

    assert result.exit_code == _RETRY_EXHAUSTED_EXIT
    assert result.stdout == ""
