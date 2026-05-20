"""Readonly sandbox: exchange mapping list."""

from __future__ import annotations

from smartbroker_plus_sdk import ExchangeMapping, ExchangeMappingList, SmartbrokerClient


def test_exchange_mapping_list_parses(sandbox_client: SmartbrokerClient) -> None:
    result = sandbox_client.exchange_mapping.list()

    assert isinstance(result, ExchangeMappingList)
    assert len(result.entries) > 0
    assert all(isinstance(e, ExchangeMapping) for e in result.entries)
