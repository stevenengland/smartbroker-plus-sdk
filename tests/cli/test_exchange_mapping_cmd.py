"""Tests for the exchange-mapping CLI command."""

from typing import Any

import smartbroker_plus_sdk._cli._exchange_mapping_cmd as em_cmd_mod
from mockito import when
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk import ServerError
from smartbroker_plus_sdk import ExchangeMappingList
from tests._exchange_mapping_fixtures import (  # private-import-allow: test-suite-internal helper
    make_entry,
    make_list,
)


class _FakeExchangeMappingResource:
    def __init__(self, result: ExchangeMappingList) -> None:
        self._result = result

    def list(self) -> ExchangeMappingList:
        return self._result


class _FakeClient:
    def __init__(self, result: ExchangeMappingList) -> None:
        self.exchange_mapping = _FakeExchangeMappingResource(result)


class _ErrorExchangeMappingResource:
    def list(self) -> ExchangeMappingList:
        raise ServerError("vendor unavailable")


class _ErrorClient:
    def __init__(self) -> None:
        self.exchange_mapping = _ErrorExchangeMappingResource()


def test_exchange_mapping_list_displays_entries(runner: Any) -> None:
    entry = make_entry(coperitus="NAD", ariva="NAD_ARIVA", name="NASDAQ")
    mapping_list = make_list(entry)
    when(em_cmd_mod).make_client(...).thenReturn(_FakeClient(mapping_list))

    result = runner.invoke(app, ["exchange-mapping", "list"])

    assert result.exit_code == 0
    assert "NAD" in result.output
    assert "NAD_ARIVA" in result.output
    assert "NASDAQ" in result.output


def test_exchange_mapping_list_api_error_exits_nonzero(runner: Any) -> None:
    when(em_cmd_mod).make_client(...).thenReturn(_ErrorClient())

    result = runner.invoke(app, ["exchange-mapping", "list"])

    assert result.exit_code != 0
