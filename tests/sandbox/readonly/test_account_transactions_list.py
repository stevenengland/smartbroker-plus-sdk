"""Readonly sandbox: account transactions list."""

from __future__ import annotations

from smartbroker_plus_sdk import AccountTransactions, SmartbrokerClient


def test_account_transactions_list(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    result = sandbox_client.account_transactions.get_account_transactions(
        sandbox_portfolio_id, account_id=sandbox_cash_account_id
    )

    assert isinstance(result, AccountTransactions)
    assert result.account_transaction_list is not None
