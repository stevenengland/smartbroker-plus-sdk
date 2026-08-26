"""Public-surface assertions for the smartbroker_plus_sdk.account sub-namespace."""

import importlib

import pytest

EXPECTED_SYMBOLS = frozenset(
    {
        "PortfolioType",
        "RestAccount",
        "SecurityAccount",
        "CryptoAccount",
        "Portfolio",
        "CustomerProfileAccountNumbers",
        "CostReport",
        "CostReportOrderData",
        "CostReportPosition",
        "CostReportPositionType",
        "AccountTransactionListFilters",
        "AccountTransactionV2ListFilters",
        "AccountTransactions",
        "RestAccountTransaction",
        "AccountTransactionsV2",
        "AccountTransactionV2",
        "AccountDetailsV2",
        "SecurityDetailsV2",
        "DeviseDetailsV2",
        "AdditionalInformationV2",
        "TransactionType",
        "TransactionState",
        "CancellationType",
        "TransactionSortField",
        "TransactionDateMode",
        "SortDirection",
        # Deliberate: this test is the sub-namespace's export surface, so the
        # two-factor names stay spelled out here even though the rest of the
        # suite no longer names them. They go when the exports go, not before.
        "TwoFactorAuthFailedError",
        "TwoFactorClient",
        "AsyncTwoFactorClient",
        "TwoFactorTokenSource",
        "AsyncTwoFactorTokenSource",
    }
)


def test_account_all_matches_expected() -> None:
    mod = importlib.import_module("smartbroker_plus_sdk.account")
    assert frozenset(mod.__all__) == EXPECTED_SYMBOLS


@pytest.mark.parametrize("symbol", sorted(EXPECTED_SYMBOLS))
def test_symbol_importable_from_account(symbol: str) -> None:
    mod = importlib.import_module("smartbroker_plus_sdk.account")
    assert hasattr(mod, symbol)


def test_non_advertised_symbol_not_importable_from_account() -> None:
    mod = importlib.import_module("smartbroker_plus_sdk.account")
    # Tradeability exists in the package but must not leak into the account sub-namespace.
    assert not hasattr(mod, "Tradeability")
