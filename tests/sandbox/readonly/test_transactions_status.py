"""Readonly sandbox: transaction status chained off the pending list."""

from __future__ import annotations

import pytest

from smartbroker_plus_sdk import SmartbrokerClient, TransactionStatus


def test_transactions_status(sandbox_client: SmartbrokerClient) -> None:
    pending = sandbox_client.transactions.list_pending()
    if not pending:
        pytest.skip("no pending transaction available")

    result = sandbox_client.transactions.get_status(pending[0].id)

    assert isinstance(result, TransactionStatus)
    assert result.status is not None
