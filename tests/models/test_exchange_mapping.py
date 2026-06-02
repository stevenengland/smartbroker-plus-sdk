"""Unit tests for ExchangeMapping and ExchangeMappingList models."""

from smartbroker_plus_sdk import ExchangeMapping, ExchangeMappingList
from tests._exchange_mapping_fixtures import (  # private-import-allow: test-suite-internal helper
    entry_json,
    list_json,
)


class TestExchangeMapping:
    def test_parses_camel_case_fields(self) -> None:
        entry = ExchangeMapping.model_validate(entry_json())

        assert entry.coperitus_naming == "NAD"
        assert entry.ariva_naming == "NASDAQ"
        assert entry.name == "NASDAQ (US)"

    def test_populate_by_name_accepts_snake_case(self) -> None:
        entry = ExchangeMapping.model_validate(
            {
                "coperitus_naming": "NAD",
                "ariva_naming": "NASDAQ",
                "name": "NASDAQ (US)",
            }
        )

        assert entry.coperitus_naming == "NAD"


class TestExchangeMappingList:
    def test_parses_entries_from_wire_key(self) -> None:
        result = ExchangeMappingList.model_validate(list_json())

        assert len(result.entries) == 1
        assert isinstance(result.entries[0], ExchangeMapping)
        assert result.entries[0].coperitus_naming == "NAD"

    def test_entries_alias_from_exchange_mapping_entries(self) -> None:
        result = ExchangeMappingList.model_validate(
            list_json(entry_json(), entry_json())
        )

        assert len(result.entries) == 2

    def test_empty_entries_list(self) -> None:
        result = ExchangeMappingList.model_validate({"exchangeMappingEntries": []})

        assert result.entries == []
