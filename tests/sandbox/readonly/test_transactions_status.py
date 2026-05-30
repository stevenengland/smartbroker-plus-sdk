"""Readonly sandbox: transaction status chained off the pending list.

A quiescent account carries no pending TAN transactions, so the status
endpoint would otherwise never be exercised live (the happy path used to
skip). To drive it deterministically, the test mints a 2FA token when
the pending list is empty — that materialises a pending TAN transaction
(and sends one push to the enrolled device) — then reads its status. No
depot state is touched; the minted token is left to expire.
"""

from __future__ import annotations

from smartbroker_plus_sdk import SmartbrokerClient, TransactionStatus


def test_transactions_status(sandbox_client: SmartbrokerClient) -> None:
    pending = sandbox_client.transactions.list_pending()
    if not pending:
        sandbox_client.two_factor.create_token(sandbox_client.get_valid_access_token())
        pending = sandbox_client.transactions.list_pending()

    assert pending, "expected a pending TAN transaction to drive get_status"

    result = sandbox_client.transactions.get_status(pending[0].id)

    assert isinstance(result, TransactionStatus)
    assert result.status is not None
