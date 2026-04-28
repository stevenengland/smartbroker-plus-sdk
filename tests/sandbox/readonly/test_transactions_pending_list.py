"""Readonly sandbox: pending transactions list."""

from __future__ import annotations

from smartbroker_plus_sdk import SmartbrokerClient, Transaction


def test_transactions_pending_list(sandbox_client: SmartbrokerClient) -> None:
    result = sandbox_client.transactions.list_pending()

    assert isinstance(result, list)
    assert all(isinstance(item, Transaction) for item in result)
